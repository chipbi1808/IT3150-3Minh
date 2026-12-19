import { showReviewActions } from "./ui";
import { test, expect, type APIRequestContext } from "@playwright/test";

function pdfBuffer() {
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

async function setupTwoSubmissionsRubricOnly(request: APIRequestContext) {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Duyệt chấm xuyên suốt", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  const exam = await examRes.json();
  const rubric = {
    questions: [
      { id: "q1", number: 1, prompt: "Giải x", maxScore: 5, criteria: [{ id: "c1", description: "Đúng", maxScore: 5 }] },
      { id: "q2", number: 2, prompt: "Giải y", maxScore: 5, criteria: [{ id: "c2", description: "Đúng", maxScore: 5 }] },
    ],
  };
  await request.post(`/api/v1/exams/${exam.id}/materials?kind=rubric`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: "rubric.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(rubric)) } },
  });
  const updatedExam = await (await request.get(`/api/v1/exams/${exam.id}`)).json();
  await request.put(`/api/v1/exams/${exam.id}/grading-mode`, {
    data: { revisionNumber: updatedExam.revisionNumber, gradingMode: "rubric_only" },
  });

  const subs = [];
  for (const sid of ["001", "002"]) {
    const res = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
      headers: { "Idempotency-Key": crypto.randomUUID() },
      multipart: { studentId: sid, studentName: `Sinh viên ${sid}`, file: { name: `${sid}.pdf`, mimeType: "application/pdf", buffer: pdfBuffer() } },
    });
    subs.push(await res.json());
  }
  return { exam, subs };
}

test("unified review-and-grade and finalize-and-open-next flow without manual tab switching", async ({ page, request }) => {
  const { exam, subs } = await setupTwoSubmissionsRubricOnly(request);
  const [first, second] = subs;

  await page.goto(`/exams/${exam.id}/submissions/${first.id}`);
  await page.getByRole("button", { name: "Nhận dạng bài làm", exact: true }).click();

  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("Câu 1: x = 2\nCâu 2: y = 3");

  // Propose spans directly from live text and approve+grade in one button!
  await page.getByRole("button", { name: "Gợi ý lại gán câu", exact: true }).click();
  await expect(page.getByText(/Đã gợi ý đủ 2\/2 câu/)).toBeVisible();
  await page.getByRole("button", { name: "Duyệt và chấm", exact: true }).click();

  // Switches automatically to grading tab and completes on server (even across reload)
  await expect(page).toHaveURL(new RegExp(`/submissions/${first.id}\\?tab=grading`));
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Lưu review", exact: true })).toBeVisible({ timeout: 15000 });

  await page.reload();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Lưu review", exact: true })).toBeVisible();

  await showReviewActions(page);
  await page.getByRole("button", { name: "Lưu review", exact: true }).click();
  await showReviewActions(page);
  await expect(page.getByRole("button", { name: "Chốt và mở bài tiếp theo", exact: true })).toBeEnabled();
  await showReviewActions(page);
  await page.getByRole("button", { name: "Chốt và mở bài tiếp theo", exact: true }).click();

  // Navigates cleanly to the second submission on its required stage!
  await expect(page).toHaveURL(new RegExp(`/submissions/${second.id}\\?tab=ocr`));
});
