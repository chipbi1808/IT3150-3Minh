import React, { createContext, useContext, useState } from 'react';
import { Exam, OCRLine, RubricCriterion, Submission } from '../types/exam';
import { initialExams, initialSubmissions } from '../mock/data';

interface ExamContextValue {
  exam: Exam;
  submissions: Submission[];
  updateExamRubric: (title: string, prompt: string, criteria: RubricCriterion[], newRagDoc?: string) => void;
  addSubmissionFromUpload: (studentId: string, studentName: string, imageUrls: string[], transformMeta: string) => string;
  saveOcrCorrections: (submissionId: string, pageNumber: number, updatedLines: OCRLine[]) => void;
  finalizeSubmissionGrade: (submissionId: string, scores: Record<string, number>, reason: string) => void;
  retryFailedSubmission: (submissionId: string) => void;
  runBatchGrading: () => void;
}

const ExamContext = createContext<ExamContextValue | null>(null);

const nowStr = () => {
  const d = new Date();
  return `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')} 12/12/2026`;
};

export const ExamProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [exam, setExam] = useState<Exam>(initialExams[0]);
  const [submissions, setSubmissions] = useState<Submission[]>(initialSubmissions);

  // Guardrail Version Consistency: Sửa Rubric -> tăng version và đánh dấu OUTDATED các bài đã chấm
  const updateExamRubric = (title: string, prompt: string, criteria: RubricCriterion[], newRagDoc?: string) => {
    const currentMinor = parseInt(exam.rubricVersion.split('.')[1] || '2', 10);
    const nextVersion = `v1.${currentMinor + 1}`;
    const totalMax = criteria.reduce((sum, c) => sum + c.maxScore, 0);

    setExam((prev) => ({
      ...prev,
      title,
      rubricVersion: nextVersion,
      ragDocuments: newRagDoc ? [...prev.ragDocuments, newRagDoc] : prev.ragDocuments,
      questions: [
        {
          ...prev.questions[0],
          prompt,
          maxScore: totalMax,
          rubricVersion: nextVersion,
          criteria,
        },
      ],
    }));

    setSubmissions((prev) =>
      prev.map((sub) =>
        sub.status === 'GRADED' || sub.status === 'FINALIZED'
          ? {
              ...sub,
              status: 'OUTDATED',
              auditLogs: [
                ...sub.auditLogs,
                {
                  id: `log-${Date.now()}-${sub.id}`,
                  timestamp: nowStr(),
                  actor: 'Hệ thống Version Guardrail',
                  action: `Đánh dấu OUTDATED (Rubric nâng lên ${nextVersion})`,
                  detail: 'Điểm cũ không còn khớp tiêu chí chấm mới, cần chấm lại.',
                },
              ],
            }
          : sub
      )
    );
  };

  // Màn hình 2: Thêm bài làm mới sau khi cắt/xoay ảnh
  const addSubmissionFromUpload = (
    studentId: string,
    studentName: string,
    imageUrls: string[],
    transformMeta: string
  ) => {
    const newId = `sub-${Date.now()}`;
    const newSub: Submission = {
      id: newId,
      studentId,
      studentName,
      examId: exam.id,
      status: 'OCR_NEEDS_REVIEW',
      pages: imageUrls.map((url, idx) => ({
        pageNumber: idx + 1,
        imageUrl: url,
        transformMetadata: transformMeta,
        ocrLines: [
          {
            id: `new-l-${idx}-1`,
            lineNumber: 1,
            text: `Dòng nhận dạng mẫu trang ${idx + 1} của thí sinh ${studentName}.`,
            correctedText: `Dòng nhận dạng mẫu trang ${idx + 1} của thí sinh ${studentName}.`,
            confidence: 0.71,
            bbox: [10, 15, 78, 6],
          },
        ],
      })),
      gradingResults: exam.questions[0].criteria.map((c) => ({
        criterionId: c.id,
        aiScore: c.maxScore,
        finalScore: c.maxScore,
        explanation: 'AI đề xuất điểm dựa trên nội dung OCR đã duyệt.',
        submissionQuote: `Nội dung trang 1 của ${studentName}`,
        ragCitation: exam.ragDocuments[0] || 'Tài liệu chuẩn',
      })),
      auditLogs: [
        {
          id: `log-${Date.now()}`,
          timestamp: nowStr(),
          actor: 'Giảng viên (Upload UI)',
          action: `Tải lên ${imageUrls.length} trang & chạy OCR`,
          detail: `Transform metadata: ${transformMeta}`,
        },
      ],
    };

    setSubmissions((prev) => [newSub, ...prev]);
    return newId;
  };

  // Màn hình 3: Lưu bản sửa OCR (Checkpoint 1)
  const saveOcrCorrections = (submissionId: string, pageNumber: number, updatedLines: OCRLine[]) => {
    setSubmissions((prev) =>
      prev.map((sub) => {
        if (sub.id !== submissionId) return sub;
        const editedCount = updatedLines.filter((l) => l.isEdited).length;
        const wasGraded = sub.status === 'GRADED' || sub.status === 'FINALIZED';
        return {
          ...sub,
          status: wasGraded ? 'OUTDATED' : 'GRADED',
          pages: sub.pages.map((p) => (p.pageNumber === pageNumber ? { ...p, ocrLines: updatedLines } : p)),
          auditLogs: [
            ...sub.auditLogs,
            {
              id: `log-${Date.now()}`,
              timestamp: nowStr(),
              actor: 'Người duyệt OCR',
              action: `Duyệt OCR Trang ${pageNumber} (sửa ${editedCount} dòng)`,
              detail: wasGraded
                ? 'Văn bản OCR thay đổi sau khi chấm -> tự động chuyển trạng thái OUTDATED.'
                : 'Đã chuyển sang AI Grading Engine.',
            },
          ],
        };
      })
    );
  };

  // Màn hình 4: Phê duyệt điểm chính thức (Checkpoint 2)
  const finalizeSubmissionGrade = (submissionId: string, scores: Record<string, number>, reason: string) => {
    const total = Object.values(scores).reduce((a, b) => a + b, 0);
    setSubmissions((prev) =>
      prev.map((sub) => {
        if (sub.id !== submissionId) return sub;
        return {
          ...sub,
          status: 'FINALIZED',
          gradedRubricVersion: exam.rubricVersion,
          gradingResults: sub.gradingResults.map((r) => ({
            ...r,
            finalScore: scores[r.criterionId] ?? r.finalScore,
          })),
          auditLogs: [
            ...sub.auditLogs,
            {
              id: `log-${Date.now()}`,
              timestamp: nowStr(),
              actor: 'Giảng viên chấm thi',
              action: `Phê duyệt điểm chính thức: ${total}đ (Rubric ${exam.rubricVersion})`,
              detail: reason || 'Xác nhận điểm đề xuất của AI.',
            },
          ],
        };
      })
    );
  };

  // Màn hình 5: Retry bài lỗi (Error Isolation)
  const retryFailedSubmission = (submissionId: string) => {
    setSubmissions((prev) =>
      prev.map((sub) =>
        sub.id === submissionId
          ? {
              ...sub,
              status: 'OCR_NEEDS_REVIEW',
              errorMessage: undefined,
              pages: [
                {
                  pageNumber: 1,
                  imageUrl: 'https://placehold.co/800x1100/f8fafc/334155?text=Da+Khoi+Phuc+Anh+Bai+Thi',
                  ocrLines: [
                    {
                      id: 'retry-1',
                      lineNumber: 1,
                      text: 'Câu 1: Khóa chính dùng để phân biệt các dòng dữ liệu.',
                      correctedText: 'Câu 1: Khóa chính dùng để phân biệt các dòng dữ liệu.',
                      confidence: 0.85,
                      bbox: [10, 15, 75, 5],
                    },
                  ],
                },
              ],
              auditLogs: [
                ...sub.auditLogs,
                {
                  id: `log-${Date.now()}`,
                  timestamp: nowStr(),
                  actor: 'Celery Worker Retry',
                  action: 'Chạy lại riêng lẻ thành công',
                  detail: 'Khôi phục từ hàng đợi lỗi mà không ảnh hưởng các bài khác.',
                },
              ],
            }
          : sub
      )
    );
  };

  // Màn hình 5: Chấm hàng loạt tất cả bài đang chờ / OUTDATED
  const runBatchGrading = () => {
    setSubmissions((prev) =>
      prev.map((sub) =>
        sub.status === 'OCR_NEEDS_REVIEW' || sub.status === 'OUTDATED'
          ? {
              ...sub,
              status: 'GRADED',
              gradedRubricVersion: exam.rubricVersion,
              auditLogs: [
                ...sub.auditLogs,
                {
                  id: `log-${Date.now()}-${sub.id}`,
                  timestamp: nowStr(),
                  actor: 'Batch Grading Worker',
                  action: `Chấm hàng loạt theo Rubric ${exam.rubricVersion}`,
                  detail: 'Hoàn tất cập nhật điểm đề xuất.',
                },
              ],
            }
          : sub
      )
    );
  };

  return (
    <ExamContext.Provider
      value={{
        exam,
        submissions,
        updateExamRubric,
        addSubmissionFromUpload,
        saveOcrCorrections,
        finalizeSubmissionGrade,
        retryFailedSubmission,
        runBatchGrading,
      }}
    >
      {children}
    </ExamContext.Provider>
  );
};

export const useExam = () => {
  const ctx = useContext(ExamContext);
  if (!ctx) throw new Error('useExam must be used inside ExamProvider');
  return ctx;
};
