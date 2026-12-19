import { editQuestions, openSharedDraftTabs } from "./ui";
import { test, expect } from '@playwright/test';

test('exam question edits survive navigation and reload', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Lưu nháp đề', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(page);
  await page.getByRole('textbox', { name: 'Đề câu 1', exact: true }).fill('Tính diện tích hình tròn.');
  await expect(page.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Tải PDF bài thi' }).click();
  await expect(page.getByRole('heading', { name: 'Tải bài làm PDF' })).toBeVisible();
  await page.goBack();
  await page.waitForLoadState('networkidle');
  await expect(page.getByRole('heading', { name: 'Tạo rubric từ đề bằng LLM' })).toBeVisible();
  if (await page.getByRole('button', { name: 'Hiện', exact: true }).count()) await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1', exact: true })).toHaveValue('Tính diện tích hình tròn.');
  await page.reload();
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1', exact: true })).toHaveValue('Tính diện tích hình tròn.');
});

test('two tabs preserve the conflicting edit instead of overwriting it', async ({ browser, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Xung đột nháp', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  await first.goto(`/?exam=${exam.id}`);
  await first.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(first);
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  await second.goto(`/?exam=${exam.id}`);
  await second.getByRole('button', { name: 'Hiện', exact: true }).click();
  await expect(second.getByRole('tab', { name: 'Chỉnh từng câu' })).toHaveAttribute('aria-selected', 'true');
  await expect(second.getByRole('textbox', { name: 'Đề câu 1' })).toBeEnabled();
  await first.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung tab thứ nhất');
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung tab thứ hai');
  await expect(second.getByText(/Bản nháp đã đổi ở tab khác/)).toBeVisible();
  second.once('dialog', dialog => dialog.accept());
  await second.reload();
  await second.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(second);
  await expect(second.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Nội dung tab thứ hai');
  const server = await (await request.get(`/api/v1/exams/${exam.id}/preparation-draft`)).json();
  expect(server.data.questions[0].prompt).toBe('Nội dung tab thứ nhất');
  await context.close();
});

test('recovers an unsent question after a connection error', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Khôi phục nháp', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await page.route('**/preparation-draft', async route => {
    if (route.request().method() === 'PUT') await route.abort();
    else await route.continue();
  });
  await editQuestions(page);
  await page.getByRole('textbox', { name: 'Đề câu 1' }).fill('Câu hỏi chưa gửi được');
  await expect(page.getByText(/Không tự lưu được/)).toBeVisible();
  await page.unroute('**/preparation-draft');
  page.once('dialog', dialog => dialog.accept());
  await page.reload();
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Câu hỏi chưa gửi được');
  await expect(page.getByText('Đã tự lưu', { exact: true })).toBeVisible();
});

test('paste a whole exam and answer to prepare questions for rubric generation', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Đề nhiều câu', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await page.getByLabel('Toàn bộ đề', { exact: true }).fill('Câu 1 (4 điểm): Giải x\nCâu 2 (6 điểm): Giải y');
  await page.getByLabel('Toàn bộ đáp án (tùy chọn)', { exact: true }).fill('Câu 1: x=2\nCâu 2: y=3');
  await page.getByRole('button', { name: 'Tạo rubric nháp' }).click();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
  await editQuestions(page);
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Giải x');
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 2' })).toHaveValue('Giải y');
  await expect(page.getByRole('textbox', { name: 'Đáp án có sẵn câu 2 (tùy chọn)' })).toHaveValue('y=3');
  await expect(page.getByRole('button', { name: 'Tạo rubric nháp' })).toBeEnabled();
});

test('load text documents for the exam and answer before splitting', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', { headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Đề từ tệp', subject: 'Toán', maxScore: 10, passingScore: 5 } });
  const exam = await response.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await page.getByLabel('Tệp đề (TXT hoặc Markdown)').setInputFiles({ name: 'de.txt', mimeType: 'text/plain', buffer: Buffer.from('Câu 1 (10 điểm): Giải x') });
  await page.getByLabel('Tệp đáp án (TXT hoặc Markdown)').setInputFiles({ name: 'dapan.md', mimeType: 'text/markdown', buffer: Buffer.from('Câu 1: x=2') });
  await page.getByRole('button', { name: 'Tạo rubric nháp' }).click();
  await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible();
  await editQuestions(page);
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Giải x');
  await expect(page.getByRole('textbox', { name: 'Đáp án có sẵn câu 1 (tùy chọn)' })).toHaveValue('x=2');
});

test('two-tab draft conflict can be resolved by keeping local or loading server version', async ({ browser, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Hòa giải xung đột', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  await openSharedDraftTabs(first, second, exam.id);
  await editQuestions(first);
  await first.getByRole('textbox', { name: 'Đề câu 1' }).fill('Bản tab 1');
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Bản tab 2');
  await expect(second.getByText(/Phát hiện xung đột bản nháp/)).toBeVisible();
  await second.getByRole('button', { name: 'Giữ bản của tôi (lưu đè)' }).click();
  await expect(second.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  const server = await (await request.get(`/api/v1/exams/${exam.id}/preparation-draft`)).json();
  expect(server.data.questions[0].prompt).toBe('Bản tab 2');
  await context.close();
});

test('keeping local after editing a conflicting draft saves the latest edit and survives reload', async ({ browser, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Giữ bản mới nhất sau xung đột', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  await openSharedDraftTabs(first, second, exam.id);
  await editQuestions(first);
  await first.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung A');
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();

  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung B');
  await expect(second.getByText(/Phát hiện xung đột bản nháp/)).toBeVisible();

  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung C');
  await expect(second.getByRole('alert')).toContainText('Nội dung C');

  await editQuestions(first);
  await first.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung A2');
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();

  await second.getByRole('button', { name: 'Giữ bản của tôi (lưu đè)' }).click();
  await expect(second.getByText(/Phát hiện xung đột bản nháp/)).toBeVisible();
  await expect(second.getByRole('alert')).toContainText('Nội dung C');
  await expect(second.getByRole('alert')).toContainText('Nội dung A2');

  await second.getByRole('button', { name: 'Giữ bản của tôi (lưu đè)' }).click();
  await expect(second.getByText('Đã tự lưu', { exact: true })).toBeVisible();

  const server = await (await request.get(`/api/v1/exams/${exam.id}/preparation-draft`)).json();
  expect(server.data.questions[0].prompt).toBe('Nội dung C');

  await second.reload();
  await second.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(second);
  await expect(second.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Nội dung C');
  await context.close();
});

test('edits made while a conflicting or resolving save request is in flight are preserved', async ({ browser, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Sửa khi đang lưu', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  const context = await browser.newContext();
  const first = await context.newPage();
  const second = await context.newPage();
  await openSharedDraftTabs(first, second, exam.id);

  await editQuestions(first);
  await first.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung A');
  await expect(first.getByText('Đã tự lưu', { exact: true })).toBeVisible();

  let holdNextPut = true;
  let releasePut!: () => void;
  let notifyPutStarted!: () => void;
  let putStarted = new Promise<void>((resolve) => {
    notifyPutStarted = resolve;
  });

  await second.route(`**/api/v1/exams/${exam.id}/preparation-draft`, async (route) => {
    if (holdNextPut && route.request().method() === 'PUT') {
      holdNextPut = false;
      notifyPutStarted();
      await new Promise<void>((done) => {
        releasePut = done;
      });
    }
    await route.continue();
  });

  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung B');
  await putStarted;
  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung C');
  releasePut();

  await expect(second.getByText(/Phát hiện xung đột bản nháp/)).toBeVisible();
  await expect(second.getByRole('alert')).toContainText('Nội dung C');

  putStarted = new Promise<void>((resolve) => {
    notifyPutStarted = resolve;
  });
  holdNextPut = true;

  await second.getByRole('button', { name: 'Giữ bản của tôi (lưu đè)' }).click();
  await putStarted;
  await editQuestions(second);
  await second.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nội dung D');
  releasePut();

  await expect(second.getByText('Đã tự lưu', { exact: true })).toBeVisible();
  const server = await (await request.get(`/api/v1/exams/${exam.id}/preparation-draft`)).json();
  expect(server.data.questions[0].prompt).toBe('Nội dung D');

  await second.reload();
  await second.getByRole('button', { name: 'Hiện', exact: true }).click();
  await editQuestions(second);
  await expect(second.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Nội dung D');
  await context.close();
});

test('back navigation prompts when unsynced local draft exists', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', {
    headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Chặn Back khi chưa lưu', subject: 'Toán', maxScore: 10, passingScore: 5 },
  });
  const exam = await response.json();
  await page.goto(`/?exam=${exam.id}`);
  await page.getByRole('link', { name: 'Tải PDF bài thi' }).click();
  await page.getByRole('link', { name: 'Quay lại kỳ thi' }).click();
  await page.getByRole('button', { name: 'Hiện', exact: true }).click();
  await page.route('**/preparation-draft', async route => {
    if (route.request().method() === 'PUT') await route.abort();
    else await route.continue();
  });
  await editQuestions(page);
  await page.getByRole('textbox', { name: 'Đề câu 1' }).fill('Nháp chưa kịp lưu');
  await expect(page.getByText(/Đang có bản nháp cục bộ chưa đồng bộ/)).toBeVisible();
  page.once('dialog', dialog => dialog.dismiss());
  await page.goBack();
  await editQuestions(page);
  await expect(page.getByRole('textbox', { name: 'Đề câu 1' })).toHaveValue('Nháp chưa kịp lưu');
  await page.unroute('**/preparation-draft');
});
