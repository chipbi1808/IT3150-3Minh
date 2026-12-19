import { test, expect, type APIRequestContext, type Page } from "@playwright/test";

// Four blank pages keep the scenario independent of private exam data.
function fourPagePdf() {
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R 4 0 R 5 0 R 6 0 R] /Count 4 >>",
    ...Array.from({ length: 4 }, () => "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 7 0 R >>"), "<< /Length 0 >>\nstream\n\nendstream"];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, i) => { offsets.push(Buffer.byteLength(text)); text += `${i + 1} 0 obj\n${object}\nendobj\n`; });
  const start = Buffer.byteLength(text);
  text += `xref\n0 8\n0000000000 65535 f \n${offsets.slice(1).map(o => `${o.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function setup(request: APIRequestContext) {
  const exam = await (await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() }, data: { title: "Lịch sử — demo gọn", subject: "Lịch sử", maxScore: 3, passingScore: 1.5 } })).json();
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, { headers: { "Idempotency-Key": crypto.randomUUID() }, multipart: { file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({ questions: [1, 2].map(number => ({ id: `q${number}`, number, prompt: `Câu lịch sử ${number}`, maxScore: 1.5, criteria: [{ id: `c${number}`, description: "Đúng biểu điểm", maxScore: 1.5 }] })) })) } } });
  const current = await (await request.get(`/api/v1/exams/${exam.id}`)).json();
  await request.put(`/api/v1/exams/${exam.id}/grading-mode`, { data: { revisionNumber: current.revisionNumber, gradingMode: "rubric_only" } });
  const sub = await (await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, { headers: { "Idempotency-Key": crypto.randomUUID() }, multipart: { studentId: "history-1", studentName: "Bài demo", file: { name: "history-1.pdf", mimeType: "application/pdf", buffer: fourPagePdf() } } })).json();
  return { exam, sub };
}

async function recognize(page: Page, examId: string, subId: string) {
  await page.goto(`/exams/${examId}/submissions/${subId}`);
  await expect(page.getByRole("button", { name: "Chạy OCR riêng", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Nhận dạng bài làm", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh", exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh", exact: true }).fill("Câu 1: So sánh phong trào cách mạng.\nCâu 2: Vai trò của Đảng.");
}

async function grade(page: Page, examId: string, subId: string) {
  await recognize(page, examId, subId);
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Phân đoạn bài làm theo rubric", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Duyệt văn bản", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();
  await expect(page).toHaveURL(/tab=grading/);
  await expect(page.getByRole("button", { name: "Lưu và chốt điểm", exact: true })).toBeEnabled();
}

test("four pages, two questions: recognize, auto-map, grade, finalize and restore mapping", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await grade(page, exam.id, sub.id);
  await expect(page.getByRole("button", { name: "Lưu review", exact: true })).not.toBeVisible();
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).click();
  await expect(page.getByText("Đã lưu và chốt điểm; bản chốt được lưu vào lịch sử.", { exact: true })).toBeVisible();
  const history = await (await request.get(`/api/v1/submissions/${sub.id}/grade-finalizations`)).json();
  expect(history.data).toHaveLength(1);
  let proposalPosts = 0;
  let gradingPosts = 0;
  page.on("request", req => { if (req.method() === "POST" && req.url().endsWith("/mapping-proposals")) proposalPosts++; if (req.method() === "POST" && req.url().endsWith("/review-and-grade")) gradingPosts++; });
  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await expect(page.getByText("Đã kiểm tra 2/2 câu", { exact: true })).toBeVisible();
  expect(proposalPosts).toBe(0);
  expect(gradingPosts).toBe(0);
});

test("failed finalization retries the saved review without creating another review", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await grade(page, exam.id, sub.id);
  let saves = 0;
  let finalizations = 0;
  page.on("request", req => { if (req.method() === "PUT" && req.url().endsWith("/reviews")) saves++; });
  await page.route("**/finalizations", async route => {
    if (route.request().method() === "POST" && ++finalizations === 1) await route.fulfill({ status: 503, json: { error: { code: "TEST_FINALIZE_FAILED" } } });
    else await route.continue();
  });
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).click();
  await expect(page.getByText(/Đã lưu review nhưng chưa xác nhận được việc chốt điểm/)).toBeVisible();
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).click();
  await expect(page.getByText("Đã lưu và chốt điểm; bản chốt được lưu vào lịch sử.", { exact: true })).toBeVisible();
  expect(saves).toBe(1);
  expect(finalizations).toBe(2);
});

test("an older stale workflow warning does not obscure the current grading run", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await grade(page, exam.id, sub.id);
  await page.route(`**/submissions/${sub.id}/grading-workflows`, async route => {
    const response = await route.fetch();
    const body = await response.json();
    body.latest = { ...body.latest, status: "stale", gradingRunId: "older-grading-run", errorCode: "GRADING_INPUT_STALE" };
    await route.fulfill({ response, json: body });
  });
  await page.reload();
  await expect(page.getByRole("button", { name: "Lưu và chốt điểm", exact: true })).toBeEnabled();
  await expect(page.getByText(/Lượt chấm đã cũ vì/)).toHaveCount(0);
});

test("disabled automation and mapping expose the manual fallback without blocked POSTs", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await page.route("**/workflow-config", async route => { const response = await route.fetch(); const data = await response.json(); data.flags.WORKFLOW_AUTOMATION_ENABLED = false; data.flags.WORKFLOW_MAPPING_PROPOSAL_ENABLED = false; await route.fulfill({ response, json: data }); });
  const blocked: string[] = [];
  page.on("request", req => { if (req.method() === "POST" && /processing-workflows|mapping-proposals|review-and-grade/.test(req.url())) blocked.push(req.url()); });
  await recognize(page, exam.id, sub.id);
  await expect(page.getByRole("button", { name: "Duyệt văn bản", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Duyệt và chấm", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Gợi ý.*gán câu/ })).toHaveCount(0);
  expect(blocked).toEqual([]);
});

test("edited text invalidates previous no-answer decisions", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await recognize(page, exam.id, sub.id);
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Đánh dấu câu bỏ trống", exact: true }).first().click();
  await expect(page.getByRole("button", { name: "Hủy đánh dấu bỏ trống", exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh", exact: true }).fill("Văn bản chưa rõ số câu");
  await expect(page.getByRole("button", { name: "Hủy đánh dấu bỏ trống", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Duyệt và chấm", exact: true })).toBeDisabled();
});

test("saving failure never calls finalize and double click saves once", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await grade(page, exam.id, sub.id);
  let saves = 0;
  let finalizations = 0;
  page.on("request", req => { if (req.method() === "POST" && req.url().endsWith("/finalizations")) finalizations++; });
  await page.route("**/reviews", async route => {
    if (route.request().method() !== "PUT") { await route.continue(); return; }
    saves++;
    await route.fulfill({ status: 409, json: { error: { code: "GRADE_REVIEW_REVISION_STALE" } } });
  });
  await page.getByRole("button", { name: "Lưu và chốt điểm", exact: true }).evaluate(button => { (button as HTMLButtonElement).click(); (button as HTMLButtonElement).click(); });
  await expect(page.getByText("GRADE_REVIEW_REVISION_STALE", { exact: true })).toBeVisible();
  expect(saves).toBe(1);
  expect(finalizations).toBe(0);
});

test("only the selected rubric input is sent and the selection survives reload", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByRole("button", { name: "Tạo rubric nháp", exact: true })).toHaveCount(1);
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): NỘI DUNG CŨ KHÔNG ĐƯỢC GỬI");
  await page.getByRole("tab", { name: "Chỉnh từng câu", exact: true }).click();
  await page.getByLabel("Đề câu 1", { exact: true }).fill("Đề đã chỉnh từng câu");
  await expect(page.getByText("Đã tự lưu", { exact: true })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByRole("tab", { name: "Chỉnh từng câu", exact: true })).toHaveAttribute("aria-selected", "true");
  const generated = page.waitForRequest(req => req.method() === "POST" && req.url().endsWith("/rubric-generation-runs"));
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  expect((await generated).postData()).not.toContain("NỘI DUNG CŨ KHÔNG ĐƯỢC GỬI");
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
});

test("unmatched answers keep original input and block rubric generation", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  let starts = 0;
  page.on("request", req => { if (req.method() === "POST" && /preparation-runs|rubric-generation-runs/.test(req.url())) starts++; });
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Đề lịch sử");
  await page.getByLabel("Toàn bộ đáp án (tùy chọn)", { exact: true }).fill("Đáp án không có số câu");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("Có đáp án chưa gắn với câu; hãy kiểm tra nội dung gốc.", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Toàn bộ đáp án (tùy chọn)", { exact: true })).toHaveValue("Đáp án không có số câu");
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toBeVisible();
  expect(starts).toBe(0);
});

test("simplified workspace fits desktop and mobile without duplicate mapping controls", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  await recognize(page, exam.id, sub.id);
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.screenshot({ path: "test-results/simplified-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("heading", { name: "Kiểm tra Gán câu và chấm bài", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/simplified-mobile.png", fullPage: true });
});

test("disabled document import and drafts never send writes to disabled endpoints", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.route("**/workflow-config", async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.flags.WORKFLOW_DOCUMENT_IMPORT_ENABLED = false;
    data.flags.WORKFLOW_DRAFTS_ENABLED = false;
    await route.fulfill({ response, json: data });
  });
  const blocked: string[] = [];
  page.on("request", req => { if ((req.method() === "PUT" && req.url().endsWith("/preparation-draft")) || (req.method() === "POST" && req.url().endsWith("/preparation-sources"))) blocked.push(req.url()); });
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByRole("tab", { name: /Tải tài liệu/ })).toBeDisabled();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nội dung giữ cục bộ");
  await expect(page.getByText("Tự lưu trên máy chủ đang tắt; nháp được giữ trong trình duyệt.", { exact: true })).toBeVisible();
  expect(blocked).toEqual([]);
});
