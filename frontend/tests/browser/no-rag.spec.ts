import { editQuestions, showManual, showReviewActions } from "./ui";
import { test, expect } from "@playwright/test";

function pdf() {
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 4 0 R >>", "<< /Length 0 >>\nstream\n\nendstream"];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, index) => { offsets.push(Buffer.byteLength(text)); text += `${index + 1} 0 obj\n${object}\nendobj\n`; });
  const start = Buffer.byteLength(text);
  text += `xref\n0 5\n0000000000 65535 f \n${offsets.slice(1).map((offset) => `${offset.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

test("question to reviewed rubric to no-RAG grading and finalization", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  const forbidden: string[] = [];
  page.on("request", req => { if (/knowledge-snapshots|\/retrievals/.test(req.url())) forbidden.push(req.url()); });
  const created = await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Toán không RAG", subject: "Toán", maxScore: 10, passingScore: 5 } });
  const exam = await created.json();
  // Set the mode before loading so no RAG panel requests are needed.
  expect((await request.put(`/api/v1/exams/${exam.id}/grading-mode`, { data: { revisionNumber: exam.revisionNumber, gradingMode: "rubric_only" } })).status()).toBe(200);
  await page.goto(`/?exam=${exam.id}`);
  await expect(page.getByLabel("Chế độ chấm", { exact: true })).toHaveValue("rubric_only");
  await expect(page.getByLabel("Đề câu 1", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await editQuestions(page);
  await page.getByLabel("Đề câu 1", { exact: true }).fill("Giải $x^2-5x+6=0$.");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  const showCriteria = page.getByRole("button", { name: "Hiện tiêu chí chấm (1)", exact: true });
  await expect(showCriteria).toBeVisible();
  const critDesc = page.getByLabel("Mô tả tiêu chí 1 câu 1", { exact: true });
  await expect(critDesc).toHaveCount(0);
  await showCriteria.click();
  await expect(critDesc).toBeVisible();
  expect((await (await request.get(`/api/v1/exams/${exam.id}`)).json()).rubricRevision).toBeNull();
  // Invalid JSON retains the form draft and cannot publish; valid edits are reviewed explicitly.
  await page.getByText("Chỉnh JSON nâng cao", { exact: true }).click();
  const editor = page.getByLabel("Rubric JSON đề xuất", { exact: true });
  await expect(editor).toBeVisible();
  await editor.fill('{"questions":[null]}');
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric" })).toBeDisabled();
  const history = (await (await request.get(`/api/v1/exams/${exam.id}/rubric-generation-runs`)).json()).data;
  const draft = history[0].result;
  await editor.fill(JSON.stringify(draft));
  await critDesc.fill("Đáp án và lập luận đã được giảng viên duyệt.");
  await page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true }).click();
  await expect(page.getByText("rubric-generated.json", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Hiện", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByText("Rubric từ lượt sinh này đã được duyệt.", { exact: true })).toBeVisible();
  const uploaded = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() }, multipart: { file: { name: "math-01.pdf", mimeType: "application/pdf", buffer: pdf() } },
  });
  const sub = await uploaded.json();
  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await showManual(page);
  await page.getByRole("button", { name: "Chạy OCR riêng", exact: true }).click();
  await page.getByRole("button", { name: "Hiệu chỉnh văn bản", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bài đã khôi phục $x=2$.");
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await page.getByRole("button", { name: "Dùng toàn bộ văn bản", exact: true }).click();
  await page.getByRole("button", { name: "Lưu mapping revision", exact: true }).click();
  await expect(page.getByText("Đã lưu mapping r1", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Chấm bài", exact: true }).click();
  await page.getByRole("button", { name: "Chạy grading", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Duyệt và chốt điểm", exact: true })).toBeVisible();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt điểm", exact: true })).toBeEnabled();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Chốt điểm", exact: true }).click();
  await expect(page.getByText("Đã chốt điểm; bản chốt được lưu vào lịch sử.", { exact: true })).toBeVisible();
  await page.reload();
  const finalizations = await (await request.get(`/api/v1/submissions/${sub.id}/grade-finalizations`)).json();
  expect(finalizations.data[0].gradingMode).toBe("rubric_only");
  expect(finalizations.data[0].isCurrent).toBe(true);
  expect(forbidden).toEqual([]);
  expect(errors).toEqual([]);
});


test("exam mode persists and unknown rubric generation requires explicit retry", async ({ page, request }) => {
  const created = await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Retry rubric", subject: "Toán", maxScore: 10, passingScore: 5 } });
  const exam = await created.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByLabel("Chế độ chấm", { exact: true }).selectOption("rubric_only");
  await expect.poll(async () => (await (await request.get(`/api/v1/exams/${exam.id}`)).json()).gradingMode).toBe("rubric_only");
  await page.reload();
  await expect(page.getByLabel("Chế độ chấm", { exact: true })).toHaveValue("rubric_only");
  await expect(page.getByRole("button", { name: "Lập chỉ mục tài liệu", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await editQuestions(page);
  await page.getByLabel("Đề câu 1", { exact: true }).fill("Giải $x^2=4$. BROWSER_RUBRIC_UNKNOWN_ONCE");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText(/RUBRIC_PROVIDER_UNKNOWN_OUTCOME/)).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(page.getByText(/RUBRIC_PROVIDER_UNKNOWN_OUTCOME/)).toBeVisible();
  const before = (await (await request.get(`/api/v1/exams/${exam.id}/rubric-generation-runs`)).json()).data;
  expect(before[0].attemptNumber).toBe(1);
  await page.getByRole("button", { name: "Thử lại lượt sinh rubric", exact: true }).click();
  await page.getByRole("button", { name: "Hiện tiêu chí chấm (1)", exact: true }).click();
  await expect(page.getByLabel("Mô tả tiêu chí 1 câu 1", { exact: true })).toBeVisible();
  const after = (await (await request.get(`/api/v1/exams/${exam.id}/rubric-generation-runs`)).json()).data;
  expect(after[0].attemptNumber).toBe(2);
  expect(after[0].status).toBe("complete");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/rubric-generation-mobile.png", fullPage: true });
});


test("mismatched generated scores keep draft with warning until fixed in visual editor", async ({ page, request }) => {
  const created = await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Mismatch rubric", subject: "Toán", maxScore: 10, passingScore: 5 } });
  const exam = await created.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await editQuestions(page);
  await page.getByLabel("Đề câu 1", { exact: true }).fill("Giải phương trình. BROWSER_RUBRIC_MISMATCH");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await expect(page.getByText(/CRITERIA_SUM_MISMATCH/)).toBeVisible();
  await expect(page.getByText("Thiếu 2 điểm", { exact: true })).toBeVisible();
  const publish = page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true });
  await expect(publish).toBeDisabled();
  await page.getByRole("button", { name: "Hiện tiêu chí chấm (1)", exact: true }).click();
  await page.getByLabel("Điểm tiêu chí 1 câu 1", { exact: true }).fill("10");
  await expect(page.getByText("Khớp 10 điểm", { exact: true })).toBeVisible();
  await expect(publish).toBeEnabled();
  await publish.click();
  await expect(page.getByText("rubric-generated.json", { exact: true })).toBeVisible();
});


test("indexed references ground rubric generation and display criterion evidence", async ({ page, request }) => {
  const created = await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Grounded rubric", subject: "Toán", maxScore: 10, passingScore: 5 } });
  const exam = await created.json();
  const refUpload = await request.post(`/api/v1/exams/${exam.id}/materials?kind=reference`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: {
      file: {
        name: "giao_trinh.md",
        mimeType: "text/markdown",
        buffer: Buffer.from("# Phương trình bậc hai\nGiải $x^2-5x+6=0$ bằng phân tích nhân tử $(x-2)(x-3)=0$.\n"),
      },
    },
  });
  expect(refUpload.status()).toBe(201);
  const idx = await request.post(`/api/v1/exams/${exam.id}/knowledge-snapshots`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: {},
  });
  expect(idx.status()).toBe(202);
  const snapId = (await idx.json()).snapshotId;
  await expect.poll(async () => (await (await request.get(`/api/v1/exams/${exam.id}/knowledge-snapshots/${snapId}`)).json()).status).toBe("ready");

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByText("Tùy chọn tham chiếu", { exact: true }).click();
  const useRefs = page.getByLabel("Dùng tài liệu tham chiếu đã lập chỉ mục", { exact: true });
  await expect(useRefs).toBeChecked();
  await expect(page.getByText(/Sẽ dùng 1 tài liệu tham chiếu/)).toBeVisible();
  await editQuestions(page);
  await page.getByLabel("Đề câu 1", { exact: true }).fill("Giải phương trình bậc hai $x^2-5x+6=0$.");
  await page.getByRole("button", { name: "Tạo rubric nháp", exact: true }).click();
  await page.getByRole("button", { name: "Hiện tiêu chí chấm (1)", exact: true }).click();
  await page.getByText("Căn cứ (1)", { exact: true }).click();
  await expect(page.getByText("giao_trinh.md", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true }).click();
  await expect(page.getByText("rubric-generated.json", { exact: true })).toBeVisible();
});
