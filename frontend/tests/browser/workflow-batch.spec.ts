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

async function seedTenWithOneFailure(request: APIRequestContext) {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Batch 10 bài", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  expect(examRes.status()).toBe(201);
  const exam = await examRes.json();
  const buf = pdfBuffer();
  const ids = ["SV01", "SV02", "SV03", "FAIL_OCR", "SV05", "SV06", "SV07", "SV08", "SV09", "SV10"];
  for (const sid of ids) {
    const subRes = await request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
      headers: { "Idempotency-Key": crypto.randomUUID() },
      multipart: {
        studentId: sid,
        studentName: `Sinh viên ${sid}`,
        file: { name: `${sid}.pdf`, mimeType: "application/pdf", buffer: buf },
      },
    });
    expect(subRes.status()).toBe(201);
  }
  return exam;
}

test("batch processes 10 submissions with 1 failure, survives reload, and links to failed submission", async ({ page, request }) => {
  const exam = await seedTenWithOneFailure(request);
  await page.goto(`/?exam=${exam.id}`);

  let postCalls = 0;
  page.on("request", (req) => {
    if (req.url().includes("/processing-batches") && req.method() === "POST") {
      postCalls += 1;
    }
  });

  await page.getByRole("button", { name: "Xử lý tất cả", exact: true }).click();
  await expect(page.getByText(/Tổng khóa: 10/)).toBeVisible();
  await expect(page.getByText("Chờ duyệt: 9")).toBeVisible({ timeout: 25000 });
  await expect(page.getByText("Lỗi: 1")).toBeVisible();

  // Reloading must read existing batch without re-issuing POST
  await page.reload();
  await expect(page.getByText("Chờ duyệt: 9")).toBeVisible();
  await expect(page.getByText("Lỗi: 1")).toBeVisible();
  expect(postCalls).toBe(1);

  // Follow link to failed submission
  await page.locator("li", { hasText: "Lỗi" }).getByRole("link", { name: "Mở bài xử lý" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("FAIL_OCR");
});
