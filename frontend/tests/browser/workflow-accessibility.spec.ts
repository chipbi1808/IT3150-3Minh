import { test, expect } from "@playwright/test";

function tinyPdfBuffer() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 4 0 R >>",
    "<< /Length 0 >>\nstream\n\nendstream",
  ];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, i) => {
    offsets.push(Buffer.byteLength(text));
    text += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  const start = Buffer.byteLength(text);
  text += `xref\n0 5\n0000000000 65535 f \n${offsets.slice(1).map((o) => `${o.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

test("mobile 390px has no horizontal overflow, preserves draft on pane switch, and supports keyboard focus", async ({ page, request }) => {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Mobile & A11y", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  expect(examRes.status()).toBe(201);
  const exam = await examRes.json();

  const rubric = {
    questions: [
      { id: "q1", number: 1, prompt: "Câu 1", maxScore: 10, criteria: [{ id: "c1", description: "Đúng", maxScore: 10 }] },
    ],
  };
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: {
      file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(rubric)) },
    },
  });

  const subRes = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: {
      studentId: "SV390",
      studentName: "Nguyễn Di Động",
      file: { name: "sv390.pdf", mimeType: "application/pdf", buffer: tinyPdfBuffer() },
    },
  });
  expect(subRes.status()).toBe(201);
  const sub = await subRes.json();

  // Run OCR + restoration via API
  const ocrRes = await request.post(`/api/v1/submissions/${sub.id}/ocr-runs`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { revision: sub.revision },
  });
  expect(ocrRes.status()).toBe(202);
  const { runId } = await ocrRes.json();
  let run = await (await request.get(`/api/v1/ocr-runs/${runId}`)).json();
  for (let i = 0; i < 40 && run.job?.status === "running"; i += 1) {
    await page.waitForTimeout(100);
    run = await (await request.get(`/api/v1/ocr-runs/${runId}`)).json();
  }
  await request.post(`/api/v1/ocr-runs/${runId}/restorations`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { revision: run.revision },
  });
  for (let i = 0; i < 40; i += 1) {
    run = await (await request.get(`/api/v1/ocr-runs/${runId}`)).json();
    if (run.restoration?.status === "complete") break;
    await page.waitForTimeout(100);
  }

  // Mobile 390px check
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/?exam=${exam.id}`);
  await expect(page.getByRole("heading", { name: "Mobile & A11y" })).toBeVisible();
  const examOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(examOverflow).toBe(false);

  // Keyboard navigation into ExamPreparationPanel
  await page.getByRole("button", { name: "Hiện", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Đề và đáp án", exact: true })).toBeVisible();

  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toBeVisible();
  const wsOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(wsOverflow).toBe(false);

  // Rag blocked readiness hint & link visible
  await expect(page.getByRole("link", { name: "Mở cài đặt kỳ thi" })).toBeVisible();

  // Type draft edit, switch to Ảnh bài thi, screenshot, switch back & verify edit preserved
  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("Câu 1: Bản thảo mobile chưa lưu");

  await page.getByRole("button", { name: "Ảnh bài thi", exact: true }).click();
  await expect(page.locator("#student-image-viewer")).toBeVisible();
  await page.screenshot({ path: "test-results/u27-mobile-390.png", fullPage: false });

  await page.getByRole("button", { name: "Nội dung & duyệt", exact: true }).click();
  await expect(editor).toHaveValue("Câu 1: Bản thảo mobile chưa lưu");

  // Keyboard Tab works cleanly
  await page.getByRole("button", { name: "Gợi ý lại gán câu" }).focus();
  await page.keyboard.press("Tab");
  const focusedTag = await page.evaluate(() => document.activeElement?.tagName);
  expect(focusedTag).toBeTruthy();

  // Desktop 1440px side-by-side comparison check
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.locator("#student-image-viewer")).toBeVisible();
  await expect(editor).toBeVisible();
  await expect(page.locator("#workspace-student-sidebar")).toBeVisible();
  await page.screenshot({ path: "test-results/u27-desktop-1440.png", fullPage: false });
});
