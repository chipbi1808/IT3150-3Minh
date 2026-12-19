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
  text += `xref\n0 5\n0000000000 65535 f \n${offsets.slice(1).map(offset => `${offset.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function setup(request: APIRequestContext) {
  const exam = await (await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Kiểm tra trạng thái demo", subject: "Lịch sử", maxScore: 3, passingScore: 1.5 },
  })).json();
  const rubric = { questions: [1, 2].map(number => ({
    id: `q${number}`, number, prompt: `Câu lịch sử ${number}`, maxScore: 1.5,
    criteria: [{ id: `c${number}`, description: "Đúng biểu điểm", maxScore: 1.5 }],
  })) };
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(rubric)) } },
  });
  const current = await (await request.get(`/api/v1/exams/${exam.id}`)).json();
  await request.put(`/api/v1/exams/${exam.id}/grading-mode`, { data: { revisionNumber: current.revisionNumber, gradingMode: "rubric_only" } });
  const sub = await (await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { studentId: "state-1", studentName: "Bài kiểm tra", file: { name: "state-1.pdf", mimeType: "application/pdf", buffer: pdfBuffer() } },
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

test("question editor controls stay locked while preparation succeeds or fails", async ({ page, request }) => {
  const { exam } = await setup(request);
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nêu ý chính");
  await openQuestionEditor(page);

  let release!: () => void;
  let notifyStarted!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const started = new Promise<void>(resolve => { notifyStarted = resolve; });
  await page.route("**/preparation-runs", async route => {
    const response = await route.fetch();
    notifyStarted();
    await gate;
    await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await started;
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toBeDisabled();
  await expect(page.getByLabel("Điểm câu 1", { exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Thêm câu", exact: true })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Bỏ câu 1", exact: true })).toBeDisabled();
  release();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toBeEnabled();

  await page.unroute("**/preparation-runs");
  await page.getByRole("tab", { name: "Dán văn bản", exact: true }).click();
  await page.getByLabel("Toàn bộ đề", { exact: true }).fill("Câu 1 (3 điểm): Nêu ý khác");
  await page.route("**/preparation-runs", route => route.fulfill({ status: 503, json: { error: { code: "TEST_PREPARATION_FAILED" } } }));
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toBeEnabled();
});

test("late saved mapping restores untouched questions and keeps a manual edit dirty", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  const text = await recognize(page, exam.id, sub.id);
  await text.fill("Câu 1: So sánh phong trào cách mạng.\nCâu 2: Vai trò của Đảng.");
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();
  await expect(page).toHaveURL(/tab=grading/);

  let release!: () => void;
  let notifyStarted!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const started = new Promise<void>(resolve => { notifyStarted = resolve; });
  await page.route("**/answer-sets**", async route => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    notifyStarted();
    await gate;
    await route.fulfill({ response });
  });
  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await started;
  await expect(page.getByRole("heading", { name: "Kiểm tra Gán câu và chấm bài", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Đánh dấu câu bỏ trống", exact: true }).first().click();
  await expect(page.getByText("Đã kiểm tra 1/2 câu", { exact: true })).toBeVisible();
  release();
  await expect(page.getByText("Đã kiểm tra 2/2 câu", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Hủy đánh dấu bỏ trống", exact: true })).toBeVisible();

  let dialogMessage = "";
  const dialogWait = page.waitForEvent("dialog").then(async dialog => {
    dialogMessage = dialog.message();
    await dialog.dismiss();
  });
  await page.getByRole("button", { name: "Thao tác thủ công", exact: true }).click();
  await dialogWait;
  expect(dialogMessage).toContain("Gán câu có thay đổi chưa lưu");
});

test("editing text and undoing reuses its proposal without applying the stale response or polling again", async ({ page, request }) => {
  const { exam, sub } = await setup(request);
  let release!: () => void;
  let notifyStarted!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const started = new Promise<void>(resolve => { notifyStarted = resolve; });
  let proposalPosts = 0;
  let proposalLists = 0;
  await page.route("**/mapping-proposals**", async route => {
    if (route.request().method() === "GET") {
      proposalLists += 1;
      return route.continue();
    }
    proposalPosts += 1;
    const response = await route.fetch();
    notifyStarted();
    await gate;
    await route.fulfill({ response });
  });

  const text = await recognize(page, exam.id, sub.id);
  await started;
  await text.fill("Văn bản tạm thời B");
  await text.fill("Bài đã khôi phục $x=2$.");
  release();

  await expect(page.getByText(/Đã gợi ý/)).toBeVisible();
  await expect.poll(() => proposalLists).toBeGreaterThan(1);
  await page.waitForTimeout(650);
  expect(proposalPosts).toBe(1);
  const listCountAfterUndo = proposalLists;
  await page.waitForTimeout(650);
  expect(proposalLists).toBe(listCountAfterUndo);
});
