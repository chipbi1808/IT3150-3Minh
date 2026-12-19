import { showManual } from "./ui";
import { test, expect, type APIRequestContext } from "@playwright/test";

function twoPagePdf() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 4 0 R >>",
    "<< /Length 0 >>\nstream\n\nendstream",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 6 0 R >>",
    "<< /Length 0 >>\nstream\n\nendstream",
  ];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, i) => {
    offsets.push(Buffer.byteLength(text));
    text += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  const start = Buffer.byteLength(text);
  text += `xref\n0 7\n0000000000 65535 f \n${offsets.slice(1).map((o) => `${o.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function setupThreeQuestionExam(request: APIRequestContext) {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Gợi ý gán câu", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  const exam = await examRes.json();
  const rubric = {
    questions: [
      { id: "q1", number: 1, prompt: "Câu một", maxScore: 4, criteria: [{ id: "c1", description: "Đúng", maxScore: 4 }] },
      { id: "q2", number: 2, prompt: "Câu hai", maxScore: 3, criteria: [{ id: "c2", description: "Đúng", maxScore: 3 }] },
      { id: "q3", number: 3, prompt: "Câu ba", maxScore: 3, criteria: [{ id: "c3", description: "Đúng", maxScore: 3 }] },
    ],
  };
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(rubric)) } },
  });
  const subRes = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { studentId: "00777", studentName: "Nguyễn Văn B", file: { name: "00777.pdf", mimeType: "application/pdf", buffer: twoPagePdf() } },
  });
  const sub = await subRes.json();
  return { exam, sub };
}

test("mapping proposals handle inverted order, emoji offsets, page jump, and manual no-answer confirmation", async ({ page, request }) => {
  const { exam, sub } = await setupThreeQuestionExam(request);
  await page.goto(`/exams/${exam.id}/submissions/${sub.id}`);
  await showManual(page);
  await page.getByRole("button", { name: "Chạy OCR riêng", exact: true }).click();
  await page.getByRole("button", { name: "Hiệu chỉnh văn bản", exact: true }).click();

  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  const answerText = "Họ tên: B\n<!-- page:2 -->\nCâu 2: Đáp án câu hai 😀\nCâu 1: x = 4\n";
  await editor.fill(answerText);
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await expect(page.getByText("Đã duyệt và lưu văn bản đã hiệu chỉnh.", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Gợi ý gán câu tự động", exact: true }).click();
  await expect(page.getByText(/Đã điền gợi ý cho 2\/3 câu; còn 1 câu chưa rõ/)).toBeVisible();
  await expect(page.getByText("Đã kiểm tra 2/3 câu")).toBeVisible();
  await expect(page.getByText(/Phần văn bản chưa gán/)).toBeVisible();

  // Jump to source page 2 from proposed span
  await page.getByRole("button", { name: "Trang 2", exact: true }).first().click();
  await expect(page.getByText("2 / 2")).toBeVisible();

  // Question 3 remains unresolved until teacher explicitly confirms no-answer or maps a span
  await expect(page.getByRole("button", { name: "Lưu mapping revision", exact: true })).toBeDisabled();
  const q3Card = page.locator("article", { hasText: "Câu 3" });
  await q3Card.getByRole("button", { name: "Xác nhận không có bài làm" }).click();
  await expect(page.getByText("Đã kiểm tra 3/3 câu")).toBeVisible();
  await expect(page.getByRole("button", { name: "Lưu mapping revision", exact: true })).toBeEnabled();

  await page.getByRole("button", { name: "Lưu mapping revision", exact: true }).click();
  await expect(page.getByText(/Đã lưu mapping r1/)).toBeVisible();
});
