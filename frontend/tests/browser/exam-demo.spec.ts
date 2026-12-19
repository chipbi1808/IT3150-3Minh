import { showManual } from "./ui";
import { test, expect, type APIRequestContext, type Page } from "@playwright/test";

function pdf() {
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
  objects.forEach((object, i) => { offsets.push(Buffer.byteLength(text)); text += `${i + 1} 0 obj\n${object}\nendobj\n`; });
  const start = Buffer.byteLength(text);
  text += `xref\n0 7\n0000000000 65535 f \n${offsets.slice(1).map((offset) => `${offset.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

async function exam(request: APIRequestContext, title: string) {
  const response = await request.post("/api/v1/exams", { headers: { "Idempotency-Key": crypto.randomUUID() }, data: { title, subject: "Toán", maxScore: 10, passingScore: 5 } });
  expect(response.status()).toBe(201);
  return response.json();
}

async function submission(request: APIRequestContext, examId: string, studentId: string) {
  const response = await request.post(`/api/v1/exams/${examId}/pdf-submissions`, {
    headers: { "Idempotency-Key": crypto.randomUUID() },
    multipart: { file: { name: `${studentId}.pdf`, mimeType: "application/pdf", buffer: pdf() } },
  });
  expect(response.status()).toBe(201);
  return response.json();
}

async function restored(page: Page, request: APIRequestContext, withRubric = false) {
  const value = await exam(request, `OCR ${crypto.randomUUID()}`);
  if (withRubric) {
    const rubric = await request.post(`/api/v1/exams/${value.id}/materials?kind=rubric`, {
      headers: { "Idempotency-Key": crypto.randomUUID() },
      multipart: {
        file: {
          name: "official.json",
          mimeType: "application/json",
          buffer: Buffer.from(JSON.stringify({ questions: [{ number: 1, prompt: "Câu 1", maxScore: 10, criteria: [{ id: "C1", description: "Lập luận và kết quả", maxScore: 10 }] }] })),
        },
      },
    });
    expect(rubric.status()).toBe(201);
  }
  const sub = await submission(request, value.id, "00123");
  await page.goto(`/exams/${value.id}/submissions/${sub.id}`);
  await showManual(page);
  await page.getByRole("button", { name: "Chạy OCR riêng", exact: true }).click();
  await page.getByRole("button", { name: "Hiệu chỉnh văn bản", exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bài đã khôi phục $x=2$.");
  return { exam: value, sub };
}

test("OCR text draft survives a refresh and switching submissions", async ({ page, request }) => {
  const { exam: value } = await restored(page, request);
  const other = await submission(request, value.id, "00456");
  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("Nội dung đã sửa và tự lưu");
  await expect(page.getByText("Đã tự lưu văn bản", { exact: true })).toBeVisible();
  page.once("dialog", dialog => dialog.accept());
  await page.reload();
  await expect(editor).toHaveValue("Nội dung đã sửa và tự lưu");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("link", { name: /00456/ }).click();
  await expect(page).toHaveURL(new RegExp(`/submissions/${other.id}$`));
  await page.getByRole("link", { name: /00123/ }).click();
  await expect(editor).toHaveValue("Nội dung đã sửa và tự lưu");
});

test("create exam, upload materials/PDF, run OCR and LLM, approve unchanged text", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto("/");
  await page.getByLabel("Tên kỳ thi", { exact: true }).fill("Kỳ thi tạo từ UI");
  await page.getByLabel("Môn học", { exact: true }).fill("Giải tích");
  await page.getByRole("button", { name: "Tạo kỳ thi", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Kỳ thi tạo từ UI");
  await expect(page.getByLabel("Rubric chấm điểm")).toHaveCount(0);
  await page.getByLabel("Tài liệu tham chiếu cho RAG").setInputFiles({ name: "reference.md", mimeType: "text/markdown", buffer: Buffer.from("Tài liệu Toán") });
  const materialsSection = page.locator("section", { has: page.getByRole("heading", { name: "Tài liệu tham chiếu (Knowledge Base)", exact: true }) });
  await expect(materialsSection.getByRole("heading", { name: "Trạng thái Knowledge Base", exact: true })).toBeVisible();
  await expect(materialsSection.getByRole("button", { name: "Lập chỉ mục tài liệu", exact: true })).toBeVisible();
  await expect(materialsSection.getByRole("listitem").filter({ hasText: "Chờ lập chỉ mục" }).getByText("reference.md", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Tải PDF bài thi" }).click();
  await page.getByLabel("Chọn các bài PDF").setInputFiles({ name: "00123.pdf", mimeType: "application/pdf", buffer: pdf() });
  await page.getByRole("button", { name: "Tạo 1 bài làm" }).click();
  await page.getByRole("link", { name: "Mở bài và chạy OCR" }).click();
  await expect(page.getByRole("img")).toBeVisible();
  await showManual(page);
  await page.getByRole("button", { name: "Chạy OCR riêng", exact: true }).click();
  await page.getByRole("button", { name: "Hiệu chỉnh văn bản" }).click();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bài đã khôi phục $x=2$.");
  await showManual(page);
  await expect(page.getByRole("button", { name: "Duyệt văn bản", exact: true })).toBeEnabled();
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await expect(page.getByText("Đã duyệt và lưu văn bản đã hiệu chỉnh.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("Văn bản đã duyệt", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/workspace-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "test-results/workspace-mobile.png", fullPage: true });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test("saved draft can be approved without editing again", async ({ page, request }) => {
  await restored(page, request);
  await page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" }).fill("Bản nháp đã sửa $x=3$.");
  await page.getByRole("button", { name: "Lưu nháp", exact: true }).click();
  await expect(page.getByText("Đã lưu bản nháp.", { exact: true })).toBeVisible();
  await showManual(page);
  await expect(page.getByRole("button", { name: "Duyệt văn bản", exact: true })).toBeEnabled();
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await expect(page.getByText("Đã duyệt và lưu văn bản đã hiệu chỉnh.", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bản nháp đã sửa $x=3$.");
  await expect(page.getByText("Văn bản đã duyệt", { exact: true })).toBeVisible();
});

test("LLM review opens its source page without changing the unsaved draft", async ({ page, request }) => {
  await restored(page, request);
  await expect(page.getByText("đoạn chữ cần đối chiếu", { exact: true })).toBeVisible();
  await expect(page.getByText("So sánh lại với nét chữ trên ảnh.", { exact: true })).toBeVisible();

  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("Nháp đang sửa, chưa lưu");
  const postRequests: string[] = [];
  page.on("request", value => { if (value.method() === "POST") postRequests.push(value.url()); });
  const previousPostCount = postRequests.length;

  const openPage = page.getByRole("button", { name: "Xem trang 2", exact: true });
  await openPage.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("img")).toHaveAttribute("alt", "Trang 2 bài làm 00123");
  await expect(editor).toHaveValue("Nháp đang sửa, chưa lưu");
  expect(postRequests).toHaveLength(previousPostCount);
});

test("student navigation protects unsaved edits", async ({ page, request }) => {
  const { exam: value, sub } = await restored(page, request);
  const other = await submission(request, value.id, "00456");
  await page.reload();
  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("Bản chưa lưu");
  const dismissDialog = page.waitForEvent("dialog").then(dialog => dialog.dismiss());
  await page.getByRole("link").filter({ hasText: "00456" }).click();
  await dismissDialog;
  await expect(page).toHaveURL(new RegExp(`/submissions/${sub.id}$`));
  await expect(editor).toHaveValue("Bản chưa lưu");
  const acceptDialog = page.waitForEvent("dialog").then(dialog => dialog.accept());
  await page.getByRole("link").filter({ hasText: "00456" }).click();
  await acceptDialog;
  await expect(page).toHaveURL(new RegExp(`/submissions/${other.id}$`));
  await expect(page.getByText("đoạn chữ cần đối chiếu", { exact: true })).toHaveCount(0);
  // The discarded text must not keep the next student's screen dirty.
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("link", { name: "Về kỳ thi", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`\\?exam=${value.id}$`));
});

test("grading tab stays on the selected submission and only reads readiness", async ({ page, request }) => {
  const { exam: value, sub } = await restored(page, request, true);
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await expect(page.getByText("Đã duyệt và lưu văn bản đã hiệu chỉnh.", { exact: true })).toBeVisible();

  const writes: string[] = [];
  page.on("request", requestEvent => {
    if (requestEvent.method() !== "GET") writes.push(`${requestEvent.method()} ${requestEvent.url()}`);
  });
  const gradingTab = page.getByRole("link", { name: "Chấm bài", exact: true });
  await gradingTab.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/submissions/${sub.id}\\?tab=grading$`));
  await expect(page.getByRole("heading", { name: "Đề xuất chấm theo rubric" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Chạy grading", exact: true })).toBeDisabled();
  await expect(page.getByText("Hãy lưu mapping AnswerSet cho tất cả câu hỏi trước khi chấm.", { exact: true })).toBeVisible();
  expect(writes).toEqual([]);

  await page.getByRole("link", { name: "OCR và mapping", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/submissions/${sub.id}\\?tab=ocr$`));
  await expect(page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" })).toHaveValue("Bài đã khôi phục $x=2$.");
  expect(value.id).toBeTruthy();
});

test("keyboard mapping stores emoji selection as Unicode code-point offsets", async ({ page, request }) => {
  const { exam: value, sub } = await restored(page, request, true);
  const editor = page.getByRole("textbox", { name: "Văn bản đã hiệu chỉnh" });
  await editor.fill("A 🧮 x = 2.");
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Phân đoạn bài làm theo rubric" })).toBeVisible();

  const approvedText = page.getByRole("textbox", { name: "Văn bản đã duyệt để gán câu" });
  await approvedText.focus();
  await approvedText.press("End");
  for (let index = 0; index < 7; index += 1) await approvedText.press("ArrowLeft");
  await approvedText.press("Shift+ArrowLeft");
  await expect(page.getByText(/Đoạn sẽ gán: “🧮”/)).toBeVisible();
  await page.getByRole("button", { name: "Thêm đoạn đã chọn", exact: true }).click();
  await page.getByRole("button", { name: "Lưu mapping revision", exact: true }).click();
  await expect(page.getByText("Đã lưu AnswerSet revision; các câu sẽ dùng snapshot và rubric đã khóa.", { exact: true })).toBeVisible();

  const list = await (await request.get(`/api/v1/submissions/${sub.id}/answer-sets`)).json();
  const saved = list.data.find((item: { id: string }) => item.id === list.currentRevisionId);
  expect(saved.questions[0].spans[0]).toMatchObject({ start: 2, end: 3, text: "🧮" });
  expect(saved.documentSnapshotId).toBeTruthy();
  expect(saved.rubricRevisionId).toBeTruthy();
  expect(value.id).toBe(saved.examId);
});

test("retry one failed PDF keeps successful files and permits correcting MSSV", async ({ page, request }) => {
  const value = await exam(request, "Retry PDF");
  await page.goto(`/exams/${value.id}/upload`);
  await page.getByLabel("Chọn các bài PDF").setInputFiles([
    { name: "100.pdf", mimeType: "application/pdf", buffer: pdf() },
    { name: "Bad name.pdf", mimeType: "application/pdf", buffer: pdf() },
  ]);
  await page.getByRole("button", { name: "Tạo 2 bài làm" }).click();
  await expect(page.getByRole("link", { name: "Mở bài và chạy OCR" })).toHaveCount(1);
  await expect(page.getByText("Lỗi · INVALID_STUDENT_METADATA", { exact: true })).toBeVisible();
  await page.getByRole("textbox", { name: "MSSV của Bad name.pdf" }).fill("200");
  const save = page.getByRole("button", { name: /Tạo \d+ bài làm/ });
  await expect(save).toBeEnabled();
  await save.click();
  await expect(page.getByRole("link", { name: "Mở bài và chạy OCR" })).toHaveCount(2);
  const list = await request.get(`/api/v1/exams/${value.id}/submissions`);
  expect((await list.json()).pagination.totalItems).toBe(2);
});

test("late exam response cannot replace the exam currently selected", async ({ page, request }) => {
  const first = await exam(request, "Kỳ thi phản hồi chậm");
  const second = await exam(request, "Kỳ thi đang chọn");
  let release!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  let observed!: () => void;
  const waiting = new Promise<void>(resolve => { observed = resolve; });
  await page.route(`**/api/v1/exams/${first.id}`, async route => {
    observed();
    await gate;
    await route.fulfill({ json: first });
  });
  await page.goto(`/?exam=${first.id}`);
  await waiting;
  await page.getByRole("combobox", { name: "Đang chọn", exact: true }).selectOption(second.id);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(second.title);
  const slowResponse = page.waitForResponse(response => response.url().endsWith(`/exams/${first.id}`));
  release();
  await slowResponse;
  // Let the three-request refresh complete and React commit its result.
  await page.waitForTimeout(250);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(second.title);
});

test("unknown exam deep link displays error instead of falling back", async ({ page }) => {
  await page.goto("/?exam=missing-exam");
  await expect(page.getByRole("alert")).toContainText("NOT_FOUND");
  await expect(page.getByRole("link", { name: "Tải PDF bài thi" })).toHaveCount(0);
});

test("creating two exams from home still permits selecting older exams", async ({ page, request }) => {
  const older = await exam(request, "Kỳ thi cũ trước khi tạo mới");
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(older.title);
  const created: { id: string; title: string }[] = [];
  for (const title of ["Kỳ thi mới thứ nhất", "Kỳ thi mới thứ hai"]) {
    await page.getByLabel("Tên kỳ thi", { exact: true }).fill(title);
    await page.getByLabel("Môn học", { exact: true }).fill("Giải tích");
    const response = page.waitForResponse(value => value.request().method() === "POST" && value.url().endsWith("/api/v1/exams"));
    await page.getByRole("button", { name: "Tạo kỳ thi", exact: true }).click();
    created.push(await (await response).json());
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  }

  const selected = page.getByRole("combobox", { name: "Đang chọn", exact: true });
  for (const value of [older, created[0], created[1], older]) {
    await selected.selectOption(value.id);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(value.title);
    await expect(selected).toHaveValue(value.id);
    await expect(page).toHaveURL(new RegExp(`\\?exam=${value.id}$`));
  }
  await page.goBack();
  await expect(selected).toHaveValue(created[1].id);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(created[1].title);
  await page.goBack();
  await expect(selected).toHaveValue(created[0].id);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(created[0].title);
  await page.goForward();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(created[1].title);
  await page.goForward();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(older.title);
  await page.reload();
  await expect(selected).toHaveValue(older.id);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(older.title);
});

test("switching tabs keeps unsaved question mapping", async ({ page, request }) => {
  await restored(page, request, true);
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await page.getByRole("button", { name: "Dùng toàn bộ văn bản", exact: true }).click();
  await showManual(page);
  await expect(page.getByText("Toàn bộ văn bản", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Chấm bài", exact: true }).click();
  await page.getByRole("link", { name: "OCR và mapping", exact: true }).click();
  await showManual(page);
  await expect(page.getByText("Toàn bộ văn bản", { exact: true })).toBeVisible();
});

test("unsaved mapping warns before leaving the submission", async ({ page, request }) => {
  const { sub } = await restored(page, request, true);
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await page.getByRole("button", { name: "Dùng toàn bộ văn bản", exact: true }).click();
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("link", { name: "Về kỳ thi", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/submissions/${sub.id}$`));
  await showManual(page);
  await expect(page.getByText("Toàn bộ văn bản", { exact: true })).toBeVisible();
});

test("mapping draft survives reload for the same approved snapshot", async ({ page, request }) => {
  await restored(page, request, true);
  await showManual(page);
  await page.getByRole("button", { name: "Duyệt văn bản", exact: true }).click();
  await page.getByRole("button", { name: "Dùng toàn bộ văn bản", exact: true }).click();
  await expect(page.getByText("Đã tự lưu phân đoạn", { exact: true })).toBeVisible();
  page.once("dialog", dialog => dialog.accept());
  await page.reload();
  await showManual(page);
  await expect(page.getByText("Toàn bộ văn bản", { exact: true })).toBeVisible();
});

test("student sidebar can find a student beyond its first page", async ({ page, request }) => {
  const { exam: value, sub } = await restored(page, request, true);
  const rows = Array.from({ length: 105 }, (_, i) => ({ ...sub, id: `extra-${i}`, studentId: `SV${String(i).padStart(3, '0')}`, studentName: '' }));
  await page.route(`**/api/v1/exams/${value.id}/submissions?*`, async route => {
    const url = new URL(route.request().url());
    const search = url.searchParams.get('search')?.toLowerCase() || '';
    const filtered = rows.filter(row => row.studentId.toLowerCase().includes(search));
    const number = Number(url.searchParams.get('page') || 1);
    const size = Number(url.searchParams.get('pageSize') || 100);
    await route.fulfill({ json: { data: filtered.slice((number - 1) * size, number * size), pagination: { totalItems: filtered.length, page: number, pageSize: size } } });
  });
  await page.reload();
  await expect(page.getByText('105 bài trong kỳ thi')).toBeVisible();
  await page.getByLabel('Tìm sinh viên trong kỳ thi').fill('SV104');
  await expect(page.getByRole('link', { name: /SV104/ })).toBeVisible();
});

test("one action runs OCR and restoration without another click", async ({ page, request }) => {
  const value = await exam(request, `Tự xử lý ${crypto.randomUUID()}`);
  const sub = await submission(request, value.id, 'AUTO001');
  await page.goto(`/exams/${value.id}/submissions/${sub.id}`);
  await page.getByRole('button', { name: 'Nhận dạng bài làm', exact: true }).click();
  await expect(page.getByRole('textbox', { name: 'Văn bản đã hiệu chỉnh' })).toHaveValue('Bài đã khôi phục $x=2$.');
  await showManual(page);
  await expect(page.getByRole('button', { name: 'Duyệt văn bản' })).toBeEnabled();
});
