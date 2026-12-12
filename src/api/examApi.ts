import { Exam, OCRLine, Submission } from '../types/exam';

// Đổi thành false và điền URL FastAPI khi Backend sẵn sàng
export const USE_MOCK = true;
export const API_BASE_URL = 'http://localhost:8000/api/v1';

export const examApi = {
  // Màn hình 1: Lấy chi tiết kỳ thi & cập nhật Rubric
  async updateRubric(examId: string, payload: Partial<Exam>): Promise<Exam> {
    if (USE_MOCK) return payload as Exam;
    const res = await fetch(`${API_BASE_URL}/exams/${examId}/rubric`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    return res.json();
  },

  // Màn hình 2: Gửi metadata cắt/xoay ảnh (không ghi đè ảnh gốc)
  async uploadPageTransform(submissionId: string, pageNumber: number, transformJson: string) {
    if (USE_MOCK) return { ok: true };
    const res = await fetch(`${API_BASE_URL}/submissions/${submissionId}/pages/${pageNumber}/transform`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transform: transformJson }),
    });
    return res.json();
  },

  // Màn hình 3: Lưu bản hiệu chỉnh OCR (Checkpoint 1)
  async approveOcr(submissionId: string, pageNumber: number, lines: OCRLine[]) {
    if (USE_MOCK) return { ok: true };
    const res = await fetch(`${API_BASE_URL}/submissions/${submissionId}/ocr/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ pageNumber, lines }),
    });
    return res.json();
  },

  // Màn hình 4: Phê duyệt điểm chính thức (Checkpoint 2)
  async finalizeGrade(submissionId: string, scores: Record<string, number>, reason: string) {
    if (USE_MOCK) return { ok: true };
    const res = await fetch(`${API_BASE_URL}/submissions/${submissionId}/grade/finalize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scores, reason }),
    });
    return res.json();
  },

  // Màn hình 5: Chạy chấm hàng loạt (Batch Celery Job)
  async triggerBatchGrading(examId: string) {
    if (USE_MOCK) return { jobId: 'job-mock-999' };
    const res = await fetch(`${API_BASE_URL}/exams/${examId}/batch-grade`, { method: 'POST' });
    return res.json();
  },
};
