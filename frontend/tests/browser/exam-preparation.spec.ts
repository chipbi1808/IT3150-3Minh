import { test, expect } from "@playwright/test";

test("paste 5-question exam with missing score, fix structure, chain to rubric draft and approve", async ({ page, request }) => {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Đề 5 câu chuẩn bị", subject: "Toán", maxScore: 10, passingScore: 5 },
  });
  const exam = await examRes.json();

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByText("Dán toàn bộ đề và đáp án").click();

  await page.getByLabel("Toàn bộ đề", { exact: true }).fill(
    [
      "Câu 1 (2 điểm): Giải phương trình $x+1=3$",
      "Câu 2 (2 điểm): Tính đạo hàm $x^2$",
      "Câu 3 (2 điểm): Tính tích phân $\\int_0^1 x dx$",
      "Câu 4 (2 điểm): Tìm cực trị",
      "Câu 5: Chứng minh bất đẳng thức",
    ].join("\n"),
  );
  await page.getByLabel("Toàn bộ đáp án (tùy chọn)", { exact: true }).fill("Câu 1: x = 2\nCâu 5: Theo AM-GM.");

  await page.getByRole("button", { name: "Phân tích và tạo rubric nháp", exact: true }).click();
  await expect(page.getByText("Cần kiểm tra cấu trúc câu hỏi trước khi tạo rubric nháp")).toBeVisible();
  await expect(page.getByText(/Câu 5 chưa có điểm rõ ràng/)).toBeVisible();

  // Official rubric must NOT exist yet
  expect((await (await request.get(`/api/v1/exams/${exam.id}`)).json()).rubricRevision).toBeNull();

  // Fix missing score on Question 5 and continue
  await page.getByLabel("Điểm câu 5", { exact: true }).fill("2");
  await page.getByRole("button", { name: "Tiếp tục tạo rubric nháp", exact: true }).click();

  // Generated rubric draft appears automatically and can be approved without JSON
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible({ timeout: 15000 });
  await page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true }).click();
  await expect(page.getByText("Đã duyệt và lưu rubric chính thức.", { exact: true })).toBeVisible();
});

test("upload preparation source file previews extracted text and chains to rubric draft", async ({ page, request }) => {
  const examRes = await request.post("/api/v1/exams", {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Nhập đề từ file", subject: "Lý", maxScore: 10, passingScore: 5 },
  });
  const exam = await examRes.json();

  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole("button", { name: "Hiện", exact: true }).click();
  await page.getByText("Dán toàn bộ đề và đáp án").click();
  await page.getByRole("tab", { name: /Tải tài liệu/ }).click();

  await page.getByLabel(/Chọn tài liệu đề \/ đáp án/).setInputFiles({
    name: "de-ly.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("Câu 1 (5 điểm): Tính vận tốc.\nCâu 2 (5 điểm): Tính gia tốc."),
  });
  await expect(page.getByText(/de-ly\.md/)).toBeVisible();

  await page.getByRole("button", { name: "Phân tích và tạo rubric nháp", exact: true }).click();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible({ timeout: 15000 });
});
