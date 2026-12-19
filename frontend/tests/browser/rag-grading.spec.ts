import { showManual, showReviewActions } from "./ui";
import { test, expect, type APIRequestContext, type Page } from "@playwright/test";

const answer = "Overfitting là khi sai số train thấp nhưng sai số test cao. Regularization giảm overfitting.";
const rubric = { questions: [
  { id: "q1", number: 1, prompt: "Overfitting là gì?", maxScore: 6, criteria: [{ id: "c1", description: "Định nghĩa overfitting", maxScore: 6 }] },
  { id: "q2", number: 2, prompt: "PCA giảm chiều như thế nào?", maxScore: 4, criteria: [{ id: "c2", description: "Giải thích PCA", maxScore: 4 }] },
] };

function pdf() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 4 0 R >>", "<< /Length 0 >>\nstream\n\nendstream",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 6 0 R >>", "<< /Length 0 >>\nstream\n\nendstream",
  ];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, index) => { offsets.push(Buffer.byteLength(text)); text += `${index + 1} 0 obj\n${object}\nendobj\n`; });
  const start = Buffer.byteLength(text);
  text += `xref\n0 7\n0000000000 65535 f \n${offsets.slice(1).map((offset) => `${offset.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function uploadMaterial(request: APIRequestContext, examId: string, kind: string, name: string, content: string) {
  const response = await request.post(`/api/v1/exams/${examId}/materials?kind=${kind}`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name, mimeType: kind === "rubric" ? "application/json" : "text/markdown", buffer: Buffer.from(content) } },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

async function setup(page: Page, request: APIRequestContext, suffix = "") {
  const created = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() }, data: { title: "RAG browser demo", subject: "Học máy", maxScore: 10, passingScore: 5 },
  });
  const exam = await created.json();
  const source = await uploadMaterial(request, exam.id, "reference", "overfitting.md", `# Overfitting\n\n${answer}\n\n# PCA\n\nPCA giảm chiều bằng phép chiếu thành phần chính.`);
  await uploadMaterial(request, exam.id, "rubric", "official.json", JSON.stringify(rubric));
  const built = await request.post(`/api/v1/exams/${exam.id}/knowledge-snapshots`, { headers: { "Idempotency-Key": crypto.randomUUID() } });
  expect(built.status()).toBe(202);
  const snapshotId = (await built.json()).snapshotId;
  await expect.poll(async () => (await (await request.get(`/api/v1/exams/${exam.id}/knowledge-snapshots/${snapshotId}`)).json()).status).toBe("ready");
  const uploaded = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() }, multipart: { file: { name: "10001.pdf", mimeType: "application/pdf", buffer: pdf() } },
  });
  expect(uploaded.status()).toBe(201);
  const sub = await uploaded.json();
  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await showManual(page);
  await page.getByRole("button", { name: "Chạy OCR riêng", exact: true }).click();
  await page.getByRole("button", { name: "Hiệu chỉnh văn bản", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bài đã khôi phục $x=2$.");
  await page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" }).fill(`${answer} ${suffix}`.trim());
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  const mappingText = page.getByRole("textbox", { name: "Văn bản đã duyệt để gán câu" });
  await mappingText.focus();
  await mappingText.press("ControlOrMeta+a");
  await expect(page.getByText(/Đoạn sẽ gán:/)).toBeVisible();
  await page.getByRole("button", { name: "Thêm đoạn đã chọn", exact: true }).click();
  await page.getByRole("button", { name: "Xác nhận không có bài làm", exact: true }).nth(1).click();
  await page.getByRole("button", { name: "Lưu mapping revision", exact: true }).click();
  await expect(page.getByText("Đã lưu AnswerSet revision; các câu sẽ dùng snapshot và rubric đã khóa.", { exact: true })).toBeVisible();
  const mappingHistory = await (await request.get(`/api/v1/submissions/${sub.id}/answer-sets`)).json();
  expect(mappingHistory.data[0].questions[0].spans[0].text).toBe(`${answer} ${suffix}`.trim());
  await page.getByRole("link", { name: "Chấm bài", exact: true }).click();
  await page.getByRole("button", { name: "Chạy grading", exact: true }).click();
  return { exam, sub, source };
}

test("multi-page PDF to grading, exact citation, unchanged review, override, finalization and reload", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const { sub, source } = await setup(page, request);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  await expect(page.getByLabel("Điểm câu 1, c1", { exact: true })).toHaveValue("3.0");
  await expect(page.getByLabel("Điểm câu 2, c2", { exact: true })).toHaveValue("0");
  await page.getByRole("button", { name: "Mở dẫn chứng", exact: true }).first().click();
  await expect(page.getByText("overfitting.md", { exact: true })).toBeVisible();
  const citation = page.getByRole("link", { name: "Mở đúng tài liệu nguồn", exact: true });
  expect((await request.get((await citation.getAttribute("href"))!)).status()).toBe(200);
  await expect(page.getByText(`SHA-256: ${source.sha256}`, { exact: true })).toBeVisible();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt điểm", exact: true })).toBeEnabled();
  await page.getByLabel("Điểm câu 1, c1", { exact: true }).fill("4.125");
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Lưu review", exact: true })).toBeDisabled();
  await page.getByLabel("Lý do sửa hoặc chấm thủ công").first().fill("Đã đối chiếu ảnh gốc và rubric.");
  await expect(page.getByText("4.125", { exact: true })).toBeVisible();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Chốt điểm", exact: true }).click();
  await expect(page.getByText("Đã chốt điểm; bản chốt được lưu vào lịch sử.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Điểm câu 1, c1", { exact: true })).toHaveValue("4.125");
  const current = await (await request.get(`/api/v1/submissions/${sub.id}`)).json();
  expect(current.aiScore).toBe("3");
  expect(current.finalScore).toBe("4.125");
  await page.getByText("Chi tiết", { exact: true }).click();
  await page.getByText("Lịch sử chốt điểm (1)", { exact: true }).click();
  await expect(page.getByText("4.125 / 10", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/grading-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/grading-mobile.png", fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test("review drafts survive rejected navigation and concurrent review cannot overwrite", async ({ page, request, context }) => {
  await setup(page, request);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt điểm", exact: true })).toBeEnabled();
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(other.getByLabel("Điểm câu 1, c1", { exact: true })).toBeVisible();
  await page.getByLabel("Điểm câu 1, c1", { exact: true }).fill("4");
  await page.getByLabel("Lý do sửa hoặc chấm thủ công").first().fill("Đối chiếu lần 1.");
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("link", { name: "OCR và mapping", exact: true }).click();
  await expect(page.getByLabel("Điểm câu 1, c1", { exact: true })).toHaveValue("4");
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(page.getByText(/Review #2:/)).toBeVisible();
  await other.getByLabel("Điểm câu 1, c1", { exact: true }).fill("5");
  await other.getByLabel("Lý do sửa hoặc chấm thủ công").first().fill("Đối chiếu lần 2.");
  await showReviewActions(other);
  await other.getByRole("button", { name: "Lưu review", exact: true }).click();
  await expect(other.getByText("GRADE_REVIEW_REVISION_STALE", { exact: true })).toBeVisible();
  await expect(other.getByLabel("Điểm câu 1, c1", { exact: true })).toHaveValue("5");
  other.once("dialog", dialog => dialog.accept());
  await other.getByRole("button", { name: "Tải review mới nhất", exact: true }).click();
  await expect(other.getByLabel("Điểm câu 1, c1", { exact: true })).toHaveValue("4");
  await other.close();
});

test("source publication after review blocks finalization and does not trigger a new grade", async ({ page, request }) => {
  const { exam, sub } = await setup(page, request);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt điểm", exact: true })).toBeEnabled();
  await uploadMaterial(request, exam.id, "reference", "new-reference.md", "# Phiên bản mới\nNguồn bổ sung.");
  const writes: string[] = [];
  page.on("request", event => { if (event.method() === "POST") writes.push(event.url()); });
  await showReviewActions(page);
  await page.getByRole("button", { name: "Chốt điểm", exact: true }).click();
  await expect(page.getByText("GRADING_INPUT_STALE", { exact: true })).toBeVisible();
  expect((await (await request.get(`/api/v1/submissions/${sub.id}`)).json()).currentFinalizationId).toBeUndefined();
  await page.reload();
  await expect(page.getByText(/Run cũ: tài liệu/)).toBeVisible();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt điểm", exact: true })).toBeDisabled();
  expect(writes.filter(url => /\/grading-runs$/.test(url))).toEqual([]);
});

test("unknown provider outcome is never retried by polling and explicit retries preserve progress", async ({ page, request }) => {
  const { sub } = await setup(page, request, `BROWSER_UNKNOWN_ONCE ${crypto.randomUUID()}`);
  await expect(page.getByRole("button", { name: "Retry câu 1", exact: true })).toBeVisible();
  const history = await (await request.get(`/api/v1/submissions/${sub.id}/grading-runs`)).json();
  const runId = history.data[0].id;
  const first = await (await request.get(`/api/v1/submissions/${sub.id}/grading-runs/${runId}`)).json();
  expect(first.questions[0].attempts).toHaveLength(1);
  expect(first.questions[1].attempts).toHaveLength(0);
  await page.getByRole("button", { name: "Retry câu 1", exact: true }).click();
  await expect(page.getByRole("button", { name: "Retry câu 2", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Retry câu 2", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  await expect(page.getByLabel("Điểm câu 2, c2", { exact: true })).toHaveValue("0");
  const done = await (await request.get(`/api/v1/submissions/${sub.id}/grading-runs/${runId}`)).json();
  expect(done.questions[0].attempts).toHaveLength(2);
  expect(done.questions[1].status).toBe("noAnswer");
});

test("a delayed grading history response cannot replace the selected student", async ({ page, request }) => {
  const { exam, sub } = await setup(page, request);
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  const uploaded = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: "10002.pdf", mimeType: "application/pdf", buffer: pdf() } },
  });
  expect(uploaded.status()).toBe(201);
  const other = await uploaded.json();
  let release!: () => void;
  let intercepted!: () => void;
  const delayed = new Promise<void>(resolve => { release = resolve; });
  const started = new Promise<void>(resolve => { intercepted = resolve; });
  await page.route(`**/submissions/${sub.id}/grading-runs?*`, async route => {
    const response = await route.fetch();
    intercepted();
    await delayed;
    await route.fulfill({ response }).catch(() => undefined);
  });
  await page.reload({ waitUntil: "domcontentloaded" });
  await started;
  await page.getByRole("link").filter({ hasText: "10002" }).click();
  await expect(page).toHaveURL(new RegExp(`/submissions/${other.id}$`));
  release();
  await page.getByRole("link", { name: "Chấm bài", exact: true }).click();
  await expect(page.getByText("Chưa có grading run cho bài làm này.", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("10002 10002");
});
