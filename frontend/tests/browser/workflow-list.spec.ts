import { test, expect } from '@playwright/test';

test('exam list supports pages and searching beyond the first 100 students', async ({ page, request }) => {
  const response = await request.post('/api/v1/exams', { headers: { 'Idempotency-Key': crypto.randomUUID() },
    data: { title: 'Danh sách lớn', subject: 'Toán', maxScore: 10, passingScore: 5 } });
  const exam = await response.json();
  const rows = Array.from({ length: 105 }, (_, i) => ({ id: `student-${i}`, examId: exam.id,
    studentId: `SV${String(i).padStart(3, '0')}`, studentName: '', pages: [], status: 'UPLOADED' }));
  await page.route(`**/api/v1/exams/${exam.id}/submissions?*`, async route => {
    const url = new URL(route.request().url());
    const search = url.searchParams.get('search')?.toLowerCase() || '';
    const filtered = rows.filter(row => row.studentId.toLowerCase().includes(search));
    const number = Number(url.searchParams.get('page') || 1);
    const size = Number(url.searchParams.get('pageSize') || 100);
    await route.fulfill({ json: { data: filtered.slice((number - 1) * size, number * size), pagination: { totalItems: filtered.length, page: number, pageSize: size } } });
  });
  await page.goto(`/?exam=${exam.id}`);
  await expect(page.getByText('105 bài làm', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Trang tiếp theo', exact: true }).click();
  await expect(page.getByText('SV104', { exact: true }).first()).toBeVisible();
  await page.getByLabel('Tìm sinh viên').fill('SV104');
  await expect(page.getByText('1 bài làm', { exact: true })).toBeVisible();
  await expect(page.getByText('SV104', { exact: true }).first()).toBeVisible();
});
