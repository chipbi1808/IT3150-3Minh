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

test("dashboard shows full counts, persists filter/search/page across reload, and workspace sidebar searches beyond 100 items", async ({ page, request }) => {
  test.setTimeout(90000);
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Kỳ thi 201 bài", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  expect(examRes.status()).toBe(201);
  const exam = await examRes.json();

  const pdf = tinyPdfBuffer();
  for (let start = 1; start <= 201; start += 15) {
    const end = Math.min(201, start + 14);
    await Promise.all(
      Array.from({ length: end - start + 1 }, (_, idx) => {
        const num = String(start + idx).padStart(3, "0");
        const sid = `SV${num}`;
        return request.post(`/api/v1/exams/${exam.id}/pdf-submissions`, {
          headers: { "Idempotency-Key": crypto.randomUUID() },
          multipart: {
            studentId: sid,
            studentName: `Thí sinh ${sid}`,
            file: { name: `${sid}.pdf`, mimeType: "application/pdf", buffer: pdf },
          },
        });
      }),
    );
  }

  await page.goto(`/?exam=${exam.id}`);
  const summarySection = page.getByRole("region", { name: "Tổng quan tiến độ kỳ thi" });
  await expect(summarySection).toBeVisible();
  await expect(summarySection.getByText("201", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("201 bài làm")).toBeVisible();
  await expect(page.getByText("Trang 1 / 3").first()).toBeVisible();

  await page.getByRole("button", { name: "Trang tiếp theo" }).first().click();
  await expect(page).toHaveURL(/page=2/);
  await expect(page.getByText("Trang 2 / 3")).toBeVisible();

  await page.reload();
  await expect(page.getByText("Trang 2 / 3")).toBeVisible();

  await summarySection.getByRole("button", { name: /Chờ duyệt văn bản \(201\)/ }).click();
  await expect(page).toHaveURL(/workflowFilter=needs_ocr_review/);

  await page.getByLabel("Tìm sinh viên").fill("SV201");
  await expect(page).toHaveURL(/search=SV201/);
  await expect(page.getByText("Thí sinh SV201").first()).toBeVisible();

  await page.reload();
  await expect(page.getByText("Thí sinh SV201").first()).toBeVisible();

  const gradebookSection = page.getByRole("region", { name: "Bảng điểm kỳ thi" });
  await expect(gradebookSection).toBeVisible();
  await expect(gradebookSection.getByText("Thí sinh SV201")).toBeVisible();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    gradebookSection.getByRole("link", { name: "Xuất bảng điểm CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toContain(`gradebook-${exam.id}.csv`);

  await page.getByRole("link", { name: "Mở bài làm" }).click();
  await expect(page).toHaveURL(new RegExp(`/exams/${exam.id}/submissions/.*workflowFilter=needs_ocr_review`));
  await expect(page.getByText("201 bài trong nhóm đang lọc")).toBeVisible();

  await page.getByLabel("Tìm sinh viên trong kỳ thi").fill("SV150");
  await expect(page.getByRole("link", { name: /Thí sinh SV150/ })).toBeVisible();
});
