import { test, expect, type APIRequestContext, type Page } from "@playwright/test";

function pdfBuffer() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 4 0 R >>",
    "<< /Length 0 >>\nstream\n\nendstream",
  ];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, index) => {
    offsets.push(Buffer.byteLength(text));
    text += `${index + 1} 0 obj\n${object}\nendobj\n`;
  });
  const start = Buffer.byteLength(text);
  text += `xref\n0 5\n0000000000 65535 f \n${offsets.slice(1).map((offset) => `${offset.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function setup(request: APIRequestContext) {
  const exam = await (await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Kiểm tra sửa 7 lỗi demo", subject: "Lịch sử", maxScore: 3, passingScore: 1.5 },
  })).json();
  const rubric = {
    questions: [1, 2].map((number) => ({
      id: `q${number}`,
      number,
      prompt: `Câu lịch sử ${number}`,
      maxScore: 1.5,
      criteria: [{ id: `c${number}`, description: "Đúng biểu điểm", maxScore: 1.5 }],
    })),
  };
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(rubric)) } },
  });
  const current = await (await request.get(`/api/v1/exams/${exam.id}`)).json();
  await request.put(`/api/v1/exams/${exam.id}/grading-mode`, {
    data: { revisionNumber: current.revisionNumber, gradingMode: "rubric_only" },
  });
  const sub = await (await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: {
      studentId: "fix-1",
      studentName: "Bài kiểm tra sửa lỗi",
      file: { name: "fix-1.pdf", mimeType: "application/pdf", buffer: pdfBuffer() },
    },
  })).json();
  return { exam, sub };
}

async function recognize(page: Page, examId: string, subId: string) {
  await page.goto(`/exams/${examId}/submissions/${subId}`);
  await page.getByRole("button", { name: "Nhận dạng bài làm", exact: true }).click();
  const text = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh", exact: true });
  await expect(text).toHaveValue("Bài đã khôi phục $x=2$.");
  return text;
}

async function openQuestionEditor(page: Page) {
  await page.locator("details summary").filter({ hasText: /^Chỉnh từng câu$/ }).click();
}

test("1. disabling proposals, changing text, and editing manually still warns before leaving", async ({ page, request }) => {
  let proposalRequests = 0;
  await page.route("**/api/v1/workflow-config", (route) =>
    route.fulfill({
      json: {
        flags: {
          WORKFLOW_BATCH_ENABLED: true,
          WORKFLOW_AUTOMATION_ENABLED: true,
          WORKFLOW_MAPPING_PROPOSAL_ENABLED: false,
          WORKFLOW_DOCUMENT_IMPORT_ENABLED: true,
          WORKFLOW_DRAFTS_ENABLED: true,
        },
      },
    }),
  );
  await page.route("**/mapping-proposals**", async (route) => {
    proposalRequests += 1;
    return route.continue();
  });
  const { exam, sub } = await setup(request);
  const text = await recognize(page, exam.id, sub.id);
  await text.fill("Văn bản mới đã đổi.");
  await page.getByRole("button", { name: "Đánh dấu câu bỏ trống", exact: true }).first().click();

  let dialogMessage = "";
  const dialogPromise = page.waitForEvent("dialog").then(async (dialog) => {
    dialogMessage = dialog.message();
    await dialog.dismiss();
  });
  await page.getByRole("button", { name: "Thao tác thủ công", exact: true }).click();
  await dialogPromise;
  expect(dialogMessage).toContain("Gán câu có thay đổi chưa lưu");
  expect(proposalRequests).toBe(0);
});

test("2. late error from stale A request after A -> B -> A does not leak into active context", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  let releaseStaleA!: () => void;
  let notifyStaleAStarted!: () => void;
  let releaseNewA!: () => void;
  let notifyNewAStarted!: () => void;
  const staleAGate = new Promise<void>((resolve) => { releaseStaleA = resolve; });
  const staleAStarted = new Promise<void>((resolve) => { notifyStaleAStarted = resolve; });
  const newAGate = new Promise<void>((resolve) => { releaseNewA = resolve; });
  const newAStarted = new Promise<void>((resolve) => { notifyNewAStarted = resolve; });
  let proposalCalls = 0;
  let listCalls = 0;

  await page.route("**/mapping-proposals**", async (route) => {
    if (route.request().method() === "GET") {
      listCalls += 1;
      return route.fulfill({ json: { data: [], pagination: { page: 1, pageSize: 50, totalItems: 0 } } });
    }
    proposalCalls += 1;
    if (proposalCalls === 1) {
      notifyStaleAStarted();
      await staleAGate;
      return route.fulfill({ status: 503, json: { error: { code: "STALE_A_ERROR", message: "Lỗi A cũ" } } });
    }
    notifyNewAStarted();
    await newAGate;
    return route.continue();
  });

  const text = await recognize(page, exam.id, sub.id);
  await staleAStarted;
  await text.fill("Văn bản B tạm thời");
  await text.fill("Bài đã khôi phục $x=2$.");
  releaseStaleA();

  // Check immediately after stale A rejects (during debounce window BEFORE new A starts)
  await page.waitForTimeout(150);
  expect(proposalCalls).toBe(1);
  await expect(page.getByText("STALE_A_ERROR")).toHaveCount(0);

  // Wait for new A to start (held at newAGate) and verify stale A error still never leaked
  await newAStarted;
  await expect(page.getByText("STALE_A_ERROR")).toHaveCount(0);

  releaseNewA();
  await expect(page.getByText(/Đã gợi ý/)).toBeVisible();
  await expect(page.getByText("STALE_A_ERROR")).toHaveCount(0);
  const stableLists = listCalls;
  await page.waitForTimeout(650);
  expect(listCalls).toBe(stableLists);
});

test("3. reloading needs_structure_review run in paste mode preserves edited saved draft questions", async ({ page, request }) => {
  const { exam } = await setup(request);
  const prepId = "prep-restore-1";
  const draftPayload = {
    questions: [{ id: "q1", number: 1, prompt: "Câu hỏi ĐÃ CHỈNH TAY", maxScore: 3, answer: "Đáp án sửa" }],
    draft: null,
    edited: false,
    runId: null,
    examText: "Câu 1: Đề gốc chưa có điểm",
    answerText: "",
    inputMode: "paste",
    preparationRunId: prepId,
  };
  await page.route(`**/exams/${exam.id}/preparation-draft`, (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({
        json: {
          schemaVersion: 1,
          examId: exam.id,
          revision: 1,
          data: draftPayload,
          updatedAt: new Date().toISOString(),
        },
      });
    }
    return route.fulfill({
      json: {
        schemaVersion: 1,
        examId: exam.id,
        revision: 2,
        data: draftPayload,
        updatedAt: new Date().toISOString(),
      },
    });
  });
  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId}`, (route) =>
    route.fulfill({
      json: {
        id: prepId,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1: Đề gốc chưa có điểm",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "ĐỀ GỐC BỊ GHI ĐÈ", maxScore: null, answer: "", answerSource: "", missingFields: ["maxScore"], provenance: null }],
        issues: [{ code: "MISSING_SCORE", questionNumber: 1, detail: "Câu 1 chưa có điểm rõ ràng" }],
        rubricGenerationRunId: null,
        status: "needs_structure_review",
        errorCode: null,
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    }),
  );

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByRole("tab", { name: "Dán văn bản", exact: true })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toHaveValue("Câu hỏi ĐÃ CHỈNH TAY");
  await expect(page.getByLabel("Điểm câu 1", { exact: true })).toHaveValue("3");
});

test("4. rubric draft editor stays locked while preparing a new rubric and unlocks afterward", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nêu ý chính");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();

  let release!: () => void;
  let notifyStarted!: () => void;
  const gate = new Promise<void>((resolve) => { release = resolve; });
  const started = new Promise<void>((resolve) => { notifyStarted = resolve; });
  await page.route("**/preparation-runs", async (route) => {
    const response = await route.fetch();
    notifyStarted();
    await gate;
    await route.fulfill({ response });
  });

  await page.getByRole("tab", { name: "Dán văn bản", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nêu ý khác");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await started;

  const rubricEditorInputs = page.locator("textarea, input, button").filter({ hasText: /^$/ });
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeDisabled();
  await expect(page.locator('fieldset[disabled] textarea[aria-label*="Đáp án"]')).toHaveCount(1);
  expect(await rubricEditorInputs.count()).toBeGreaterThan(0);

  release();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeEnabled();
});

test("5. preparation run idempotency key lifecycle: reuse on unconfirmed POST, GET-only after runId, new key after terminal", async ({ page, request }) => {
  const { exam } = await setup(request);
  const keys: string[] = [];
  let postCall = 0;
  let getCall = 0;

  await page.route(`**/exams/${exam.id}/preparation-runs`, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    postCall += 1;
    keys.push(route.request().headers()["idempotency-key"] ?? "");
    if (postCall === 1) {
      return route.fulfill({ status: 502, json: { error: { code: "BAD_GATEWAY", message: "Mất kết nối tạm thời" } } });
    }
    return route.fulfill({ status: 202, json: { preparationRunId: `prep-${postCall}` } });
  });

  await page.route(`**/exams/${exam.id}/preparation-runs/prep-*`, async (route) => {
    getCall += 1;
    if (getCall === 1) {
      return route.fulfill({ status: 500, json: { error: { code: "GET_TEMP_ERROR", message: "GET lỗi tạm" } } });
    }
    const id = route.request().url().split("/").pop()!;
    return route.fulfill({
      json: {
        id,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Nội dung",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Nội dung", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: null,
        status: "failed",
        errorCode: "LLM_FAIL",
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    });
  });

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nội dung");

  // Attempt 1: POST fails (unknown outcome)
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("region", { name: "Tạo rubric từ đề bằng LLM" }).getByRole("alert")).toBeVisible();
  expect(keys.length).toBe(1);

  // Attempt 2: Retry unconfirmed POST -> MUST reuse same key; POST returns prep-2, then GET fails
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("region", { name: "Tạo rubric từ đề bằng LLM" }).getByRole("alert")).toBeVisible();
  expect(keys.length).toBe(2);
  expect(keys[1]).toBe(keys[0]);

  // Attempt 3: Retry after receiving runId -> MUST only GET, NO new POST
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("Phân tích đề hoặc tạo rubric thất bại.")).toBeVisible();
  await expect(page.getByText("LLM_FAIL")).toBeVisible();
  expect(postCall).toBe(2);

  // Attempt 4: Run reached terminal state `failed` -> MUST send a NEW idempotency key
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("Phân tích đề hoặc tạo rubric thất bại.")).toBeVisible();
  expect(postCall).toBe(3);
  expect(keys[2]).not.toBe(keys[1]);
});

test("6. finalize success followed by history reload error makes retry GET-only without duplicate saves/finalizations", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  const text = await recognize(page, exam.id, sub.id);
  await text.fill("Câu 1: Trả lời câu 1.\nCâu 2: Trả lời câu 2.");
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();
  await expect(page).toHaveURL(/tab=grading/);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();

  let saveCount = 0;
  let finalizeCount = 0;
  let failHistory = false;
  await page.route(`**/submissions/${sub.id}/grading-runs/*/reviews**`, async (route) => {
    if (route.request().method() === "PUT") {
      saveCount += 1;
      return route.continue();
    }
    if (route.request().method() === "GET" && failHistory) {
      return route.fulfill({ status: 500, json: { error: { code: "HISTORY_FAIL", message: "Lỗi tải lịch sử" } } });
    }
    return route.continue();
  });
  await page.route(`**/submissions/${sub.id}/grading-runs/*/finalizations`, async (route) => {
    finalizeCount += 1;
    const response = await route.fetch();
    return route.fulfill({ response });
  });

  // Resolve any issues if present so finalize button is enabled
  const checkboxes = page.locator('section[aria-labelledby="grade-review-title"] input[type="checkbox"]');
  const checkboxCount = await checkboxes.count();
  for (let i = 0; i < checkboxCount; i += 1) {
    await checkboxes.nth(i).check();
    await page.locator('section[aria-labelledby="grade-review-title"] textarea').nth(i).fill("Đã kiểm tra");
  }

  // First click: save + finalize succeed, GET history fails
  failHistory = true;
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).click();
  await expect(page.getByText(/Đã chốt điểm; chưa tải được lịch sử mới/)).toBeVisible();
  expect(saveCount).toBe(1);
  expect(finalizeCount).toBe(1);

  // Second click with unchanged draft: recovery must ONLY GET history
  failHistory = false;
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).click();
  await expect(page.getByText(/Đã chốt điểm; bản chốt được lưu vào lịch sử/)).toBeVisible();
  expect(saveCount).toBe(1);
  expect(finalizeCount).toBe(1);
});

test("7. openQuestionEditor helper smoke check with non-colon paste heading", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (1.5 điểm) Ý một\nCâu 2 [1,5 pts] Ý hai");
  await openQuestionEditor(page);
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("Chưa tìm thấy câu theo mẫu")).toHaveCount(0);
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toHaveValue("Ý một");
  await expect(page.getByLabel("Điểm câu 1", { exact: true })).toHaveValue("1.5");
});

test("8. hiding panel while running and reopening after complete restores generated rubric", async ({ page, request }) => {
  const { exam } = await setup(request);
  const prepId = "prep-complete-restore";
  const rubricRunId = "rub-complete-restore";
  let prepStatus: "running" | "complete" = "running";

  await page.route(`**/exams/${exam.id}/preparation-runs`, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    return route.fulfill({ status: 202, json: { preparationRunId: prepId } });
  });
  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId}`, (route) =>
    route.fulfill({
      json: {
        id: prepId,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Nêu ý chính",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Nêu ý chính", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: prepStatus === "complete" ? rubricRunId : null,
        status: prepStatus,
        errorCode: null,
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    }),
  );
  await page.route(`**/exams/${exam.id}/rubric-generation-runs/${rubricRunId}`, (route) =>
    route.fulfill({
      json: {
        id: rubricRunId,
        examId: exam.id,
        questions: [{ id: "q1", number: 1, prompt: "Nêu ý chính", maxScore: 3, answer: "" }],
        status: "complete",
        result: {
          questions: [{
            id: "q1",
            number: 1,
            prompt: "Nêu ý chính",
            maxScore: 3,
            answer: "Đáp án khôi phục sau khi mở lại panel",
            criteria: [{ id: "c1", description: "Đúng ý chính", maxScore: 3 }],
          }],
        },
        job: { status: "complete", errorCode: null },
        model: "fake-model",
        attemptNumber: 1,
      },
    }),
  );

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nêu ý chính");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("button", { name: "Đang phân tích và tạo rubric…" })).toBeVisible();

  await page.getByRole("button", { name: "Ẩn", exact: true }).click();
  prepStatus = "complete";
  await page.getByRole("button", { name: "Hiện", exact: true }).click();

  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
  await expect(page.getByLabel("Đáp án chuẩn câu 1", { exact: true })).toHaveValue("Đáp án khôi phục sau khi mở lại panel");
});

test("9. restoring preparation run locks editor while GET is pending and allows retry after GET error", async ({ page, request }) => {
  const { exam } = await setup(request);
  const prepId = "prep-retry-restore";
  let getCalls = 0;
  let releaseSecond!: () => void;
  let notifySecondStarted!: () => void;
  const secondGate = new Promise<void>((resolve) => { releaseSecond = resolve; });
  const secondStarted = new Promise<void>((resolve) => { notifySecondStarted = resolve; });

  await page.route(`**/exams/${exam.id}/preparation-draft`, (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({
        json: {
          schemaVersion: 1,
          examId: exam.id,
          revision: 1,
          data: {
            questions: [],
            draft: null,
            edited: false,
            runId: null,
            examText: "Câu 1 (3 điểm): Đề thử khôi phục",
            answerText: "",
            inputMode: "paste",
            preparationRunId: prepId,
          },
          updatedAt: new Date().toISOString(),
        },
      });
    }
    return route.fulfill({
      json: {
        schemaVersion: 1,
        examId: exam.id,
        revision: 2,
        data: {},
        updatedAt: new Date().toISOString(),
      },
    });
  });

  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId}`, async (route) => {
    getCalls += 1;
    if (getCalls === 1) {
      return route.fulfill({ status: 500, json: { error: { code: "RESTORE_FAIL", message: "Lỗi tải lượt phân tích" } } });
    }
    notifySecondStarted();
    await secondGate;
    return route.fulfill({
      json: {
        id: prepId,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Đề thử khôi phục",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Đề đã khôi phục", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: null,
        status: "needs_structure_review",
        errorCode: null,
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    });
  });

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByRole("button", { name: "Thử lại tải lượt phân tích", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Thử lại tải lượt phân tích", exact: true }).click();
  await secondStarted;
  await expect(page.getByLabel("Toàn bộ đề", { exact: true })).toBeDisabled();

  releaseSecond();
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toHaveValue("Đề đã khôi phục");
  await expect(page.getByLabel("Toàn bộ đề", { exact: true })).toBeEnabled();
});

test("10. rubric GET failure after complete preparation retries only GET rubric without creating a new preparation run", async ({ page, request }) => {
  const { exam } = await setup(request);
  const prepId = "prep-rubric-get-retry";
  const rubricRunId = "rub-get-retry";
  let prepPosts = 0;
  let rubricGets = 0;

  await page.route(`**/exams/${exam.id}/preparation-runs`, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    prepPosts += 1;
    return route.fulfill({ status: 202, json: { preparationRunId: prepId } });
  });
  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId}`, (route) =>
    route.fulfill({
      json: {
        id: prepId,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Nội dung",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Nội dung", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: rubricRunId,
        status: "complete",
        errorCode: null,
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    }),
  );
  await page.route(`**/exams/${exam.id}/rubric-generation-runs/${rubricRunId}`, (route) => {
    rubricGets += 1;
    if (rubricGets === 1) {
      return route.fulfill({ status: 500, json: { error: { code: "RUBRIC_GET_ERROR", message: "Lỗi tải rubric" } } });
    }
    return route.fulfill({
      json: {
        id: rubricRunId,
        examId: exam.id,
        questions: [{ id: "q1", number: 1, prompt: "Nội dung", maxScore: 3, answer: "" }],
        status: "complete",
        result: {
          questions: [{
            id: "q1",
            number: 1,
            prompt: "Nội dung",
            maxScore: 3,
            answer: "Đáp án sau retry GET",
            criteria: [{ id: "c1", description: "Đúng ý", maxScore: 3 }],
          }],
        },
        job: { status: "complete", errorCode: null },
        model: "fake-model",
        attemptNumber: 1,
      },
    });
  });

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nội dung");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("region", { name: "Tạo rubric từ đề bằng LLM" }).getByRole("alert")).toBeVisible();
  expect(prepPosts).toBe(1);
  expect(rubricGets).toBe(1);

  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
  expect(prepPosts).toBe(1);
  expect(rubricGets).toBe(2);
});

test("11. standalone Save review retries only GET history when PUT succeeded but history reload failed", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  const text = await recognize(page, exam.id, sub.id);
  await text.fill("Câu 1: Trả lời câu 1.\nCâu 2: Trả lời câu 2.");
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();
  await expect(page).toHaveURL(/tab=grading/);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();

  let putCount = 0;
  let failHistory = false;
  await page.route(`**/submissions/${sub.id}/grading-runs/*/reviews**`, async (route) => {
    if (route.request().method() === "PUT") {
      putCount += 1;
      return route.continue();
    }
    if (route.request().method() === "GET" && failHistory) {
      return route.fulfill({ status: 500, json: { error: { code: "SAVE_HISTORY_FAIL", message: "Lỗi tải lịch sử" } } });
    }
    return route.continue();
  });

  await page.getByLabel("Điểm câu 1, c1", { exact: true }).fill("1");
  await page.locator('section[aria-labelledby="grade-review-title"] textarea').first().fill("Điều chỉnh điểm");
  await page.locator('section[aria-labelledby="grade-review-title"] details summary').filter({ hasText: /^Thao tác khác$/ }).click();

  failHistory = true;
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(page.getByText(/Đã lưu review; chưa tải được lịch sử mới/)).toBeVisible();
  expect(putCount).toBe(1);

  failHistory = false;
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(page.getByText(/Đã lưu một phiên bản duyệt điểm mới/)).toBeVisible();
  expect(putCount).toBe(1);
});

test("12. polling complete keeps editor locked during rubric GET, shows GET error, and changed input starts a new run", async ({ page, request }) => {
  const { exam } = await setup(request);
  const prepId1 = "prep-poll-1";
  const prepId2 = "prep-poll-2";
  const rubricId1 = "rub-poll-1";
  let prepPosts = 0;
  let prepGets = 0;
  let rubricGets = 0;
  let releaseRubric!: () => void;
  let notifyRubricStarted!: () => void;
  const rubricGate = new Promise<void>((resolve) => { releaseRubric = resolve; });
  const rubricStarted = new Promise<void>((resolve) => { notifyRubricStarted = resolve; });

  await page.route(`**/exams/${exam.id}/preparation-runs`, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    prepPosts += 1;
    return route.fulfill({ status: 202, json: { preparationRunId: prepPosts === 1 ? prepId1 : prepId2 } });
  });
  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId1}`, (route) => {
    prepGets += 1;
    const status = prepGets === 1 ? "running" : "complete";
    return route.fulfill({
      json: {
        id: prepId1,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Đề ban đầu",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Đề ban đầu", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: status === "complete" ? rubricId1 : null,
        status,
        errorCode: null,
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    });
  });
  await page.route(`**/exams/${exam.id}/preparation-runs/${prepId2}`, (route) =>
    route.fulfill({
      json: {
        id: prepId2,
        examId: exam.id,
        sourceIds: [],
        examText: "Câu 1 (3 điểm): Đề đã thay đổi",
        answerText: "",
        autoGenerateRubric: true,
        useReferences: false,
        questions: [{ id: "q1", number: 1, prompt: "Đề đã thay đổi", maxScore: 3, answer: "", answerSource: "", missingFields: [], provenance: null }],
        issues: [],
        rubricGenerationRunId: null,
        status: "failed",
        errorCode: "NEW_RUN_STARTED",
        stale: false,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
      },
    }),
  );
  await page.route(`**/exams/${exam.id}/rubric-generation-runs/${rubricId1}`, async (route) => {
    rubricGets += 1;
    notifyRubricStarted();
    await rubricGate;
    return route.fulfill({ status: 500, json: { error: { code: "RUBRIC_POLL_GET_FAIL", message: "GET rubric lỗi" } } });
  });

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Đề ban đầu");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();

  await rubricStarted;
  // Editor must stay locked while GET rubric is still in flight
  await expect(page.getByLabel("Toàn bộ đề", { exact: true })).toBeDisabled();

  releaseRubric();
  // Error must NOT be swallowed by effect cleanup
  await expect(page.getByRole("region", { name: "Tạo rubric từ đề bằng LLM" }).getByRole("alert")).toBeVisible();
  await expect(page.getByRole("button", { name: "Thử lại tải rubric", exact: true })).toBeVisible();
  await expect(page.getByLabel("Toàn bộ đề", { exact: true })).toBeEnabled();

  // Changing input and clicking generate must start a NEW run (not apply old rubric)
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Đề đã thay đổi");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("NEW_RUN_STARTED")).toBeVisible();
  expect(prepPosts).toBe(2);
  expect(rubricGets).toBe(1);
});

test("13. Save review recovery remains enabled when a prior review already exists", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  const text = await recognize(page, exam.id, sub.id);
  await text.fill("Câu 1: Trả lời câu 1.\nCâu 2: Trả lời câu 2.");
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();
  await expect(page).toHaveURL(/tab=grading/);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();

  let putCount = 0;
  let failHistory = false;
  await page.route(`**/submissions/${sub.id}/grading-runs/*/reviews**`, async (route) => {
    if (route.request().method() === "PUT") {
      putCount += 1;
      return route.continue();
    }
    if (route.request().method() === "GET" && failHistory) {
      return route.fulfill({ status: 500, json: { error: { code: "SECOND_SAVE_HISTORY_FAIL", message: "Lỗi tải lịch sử lần 2" } } });
    }
    return route.continue();
  });

  await page.locator('section[aria-labelledby="grade-review-title"] details summary').filter({ hasText: /^Thao tác khác$/ }).click();

  // First save succeeds completely so a current review already exists
  await page.getByLabel("Điểm câu 1, c1", { exact: true }).fill("1");
  await page.locator('section[aria-labelledby="grade-review-title"] textarea').first().fill("Lưu lần 1");
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(page.getByText(/Đã lưu một phiên bản duyệt điểm mới/)).toBeVisible();
  expect(putCount).toBe(1);

  // Second save: PUT succeeds, GET history fails
  await page.getByLabel("Điểm câu 1, c1", { exact: true }).fill("1.25");
  await page.locator('section[aria-labelledby="grade-review-title"] textarea').first().fill("Lưu lần 2");
  failHistory = true;
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(page.getByText(/Đã lưu review; chưa tải được lịch sử mới/)).toBeVisible();
  expect(putCount).toBe(2);

  // Recovery button MUST stay enabled even though a prior review exists and dirty=false
  const saveButton = page.getByRole("button", { name: "Lưu review", exact: true });
  await expect(saveButton).toBeEnabled();
  failHistory = false;
  await saveButton.click();
  await expect(page.getByText(/Đã lưu một phiên bản duyệt điểm mới/)).toBeVisible();
  expect(putCount).toBe(2);
});
