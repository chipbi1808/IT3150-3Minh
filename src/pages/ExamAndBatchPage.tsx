import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useExam } from '../context/ExamContext';
import { RubricCriterion, SubmissionStatus } from '../types/exam';
import {
  FileCheck,
  AlertTriangle,
  RefreshCw,
  Eye,
  Plus,
  UploadCloud,
  Play,
  Trash2,
  X,
  FileText,
} from 'lucide-react';

const statusBadge: Record<SubmissionStatus, { label: string; color: string }> = {
  UPLOADED: { label: 'Đã tải lên', color: 'bg-slate-100 text-slate-700' },
  OCR_PROCESSING: { label: 'Đang chạy OCR', color: 'bg-blue-100 text-blue-700' },
  OCR_NEEDS_REVIEW: { label: 'Cần duyệt OCR', color: 'bg-amber-100 text-amber-800 border border-amber-300' },
  OCR_APPROVED: { label: 'Đã duyệt OCR', color: 'bg-indigo-100 text-indigo-700' },
  GRADING: { label: 'AI đang chấm', color: 'bg-purple-100 text-purple-700' },
  GRADED: { label: 'Chờ chốt điểm', color: 'bg-emerald-100 text-emerald-800 border border-emerald-300' },
  OUTDATED: { label: 'Cần chấm lại (Outdated)', color: 'bg-orange-100 text-orange-800 border border-orange-300' },
  FINALIZED: { label: 'Đã chốt điểm', color: 'bg-green-600 text-white' },
  FAILED: { label: 'Lỗi xử lý', color: 'bg-red-100 text-red-700 border border-red-300' },
};

export default function ExamAndBatchPage() {
  const navigate = useNavigate();
  const { exam, submissions, updateExamRubric, retryFailedSubmission, runBatchGrading } = useExam();

  const [isRubricOpen, setIsRubricOpen] = useState(false);
  const [editTitle, setEditTitle] = useState(exam.title);
  const [editPrompt, setEditPrompt] = useState(exam.questions[0].prompt);
  const [editCriteria, setEditCriteria] = useState<RubricCriterion[]>(exam.questions[0].criteria);
  const [newRagName, setNewRagName] = useState('');

  const handleAddCriterion = () => {
    setEditCriteria((prev) => [
      ...prev,
      { id: `c-${Date.now()}`, description: 'Tiêu chí chấm bổ sung', maxScore: 1 },
    ]);
  };

  const handleSaveRubric = () => {
    updateExamRubric(editTitle, editPrompt, editCriteria, newRagName.trim() || undefined);
    setNewRagName('');
    setIsRubricOpen(false);
  };

  return (
    <div className="space-y-6">
      {/* Header Kỳ thi */}
      <div className="bg-white p-6 rounded-xl shadow-sm border border-slate-200 flex flex-wrap justify-between items-center gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold px-2.5 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200">
              Rubric {exam.rubricVersion}
            </span>
            {exam.ragDocuments.map((doc) => (
              <span
                key={doc}
                className="inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-600"
              >
                <FileText className="w-3 h-3" /> {doc}
              </span>
            ))}
          </div>
          <h1 className="text-2xl font-bold text-slate-900">{exam.title}</h1>
          <p className="text-sm text-slate-600">
            Câu 1 ({exam.questions[0].maxScore}đ): {exam.questions[0].prompt}
          </p>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            onClick={runBatchGrading}
            className="flex items-center gap-1.5 px-4 py-2 bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 text-sm font-medium"
          >
            <Play className="w-4 h-4" /> Chấm hàng loạt (Batch)
          </button>
          <button
            onClick={() => navigate('/upload')}
            className="flex items-center gap-1.5 px-4 py-2 bg-slate-900 text-white rounded-lg hover:bg-slate-800 text-sm font-medium"
          >
            <UploadCloud className="w-4 h-4" /> Upload bài thi
          </button>
          <button
            onClick={() => {
              setEditTitle(exam.title);
              setEditPrompt(exam.questions[0].prompt);
              setEditCriteria(exam.questions[0].criteria);
              setIsRubricOpen(true);
            }}
            className="flex items-center gap-1.5 px-4 py-2 border border-slate-300 rounded-lg hover:bg-slate-50 text-sm font-medium"
          >
            <Plus className="w-4 h-4" /> Sửa Rubric & RAG
          </button>
        </div>
      </div>

      {/* Thống kê Batch Processing (Màn hình 5) */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <p className="text-xs text-slate-500 uppercase font-semibold">Tổng bài trong lô</p>
          <p className="text-2xl font-bold text-slate-900 mt-1">{submissions.length} bài</p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <p className="text-xs text-slate-500 uppercase font-semibold">Cần duyệt OCR</p>
          <p className="text-2xl font-bold text-amber-600 mt-1">
            {submissions.filter((s) => s.status === 'OCR_NEEDS_REVIEW').length} bài
          </p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <p className="text-xs text-slate-500 uppercase font-semibold">Đã chốt điểm</p>
          <p className="text-2xl font-bold text-green-600 mt-1">
            {submissions.filter((s) => s.status === 'FINALIZED').length} / {submissions.length}
          </p>
        </div>
        <div className="bg-white p-4 rounded-xl border border-slate-200">
          <p className="text-xs text-slate-500 uppercase font-semibold">Lỗi / Cần chấm lại</p>
          <p className="text-2xl font-bold text-red-600 mt-1">
            {submissions.filter((s) => s.status === 'FAILED' || s.status === 'OUTDATED').length} bài
          </p>
        </div>
      </div>

      {/* Danh sách bài làm */}
      <div className="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-200">
          <h2 className="font-semibold text-slate-800">Danh sách bài thi & Hàng đợi xử lý</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-slate-50 text-slate-600 text-xs uppercase border-b border-slate-200">
                <th className="py-3 px-6">MSSV</th>
                <th className="py-3 px-6">Họ và tên</th>
                <th className="py-3 px-6">Số trang</th>
                <th className="py-3 px-6">Trạng thái</th>
                <th className="py-3 px-6">Ghi chú / Cảnh báo</th>
                <th className="py-3 px-6 text-right">Thao tác kiểm duyệt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 text-sm">
              {submissions.map((sub) => (
                <tr key={sub.id} className="hover:bg-slate-50">
                  <td className="py-4 px-6 font-mono font-medium">{sub.studentId}</td>
                  <td className="py-4 px-6 font-medium text-slate-900">{sub.studentName}</td>
                  <td className="py-4 px-6 text-slate-600">{sub.pages.length} trang</td>
                  <td className="py-4 px-6">
                    <span className={`px-2.5 py-1 rounded-full text-xs font-medium ${statusBadge[sub.status].color}`}>
                      {statusBadge[sub.status].label}
                    </span>
                  </td>
                  <td className="py-4 px-6 text-slate-600">
                    {sub.errorMessage ? (
                      <span className="flex items-center gap-1.5 text-red-600 text-xs">
                        <AlertTriangle className="w-4 h-4 shrink-0" /> {sub.errorMessage}
                      </span>
                    ) : sub.status === 'OUTDATED' ? (
                      <span className="text-orange-700 text-xs">Rubric/OCR đã đổi, hãy bấm Chấm hàng loạt</span>
                    ) : sub.status === 'OCR_NEEDS_REVIEW' ? (
                      <span className="text-amber-700 text-xs">Có dòng độ tin cậy thấp (&lt; 75%)</span>
                    ) : (
                      <span className="text-slate-400 text-xs">Hợp lệ</span>
                    )}
                  </td>
                  <td className="py-4 px-6 text-right space-x-2 whitespace-nowrap">
                    {sub.status === 'FAILED' ? (
                      <button
                        onClick={() => retryFailedSubmission(sub.id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 bg-red-50 text-red-700 hover:bg-red-100 rounded-md text-xs font-medium"
                      >
                        <RefreshCw className="w-3.5 h-3.5" /> Retry bài này
                      </button>
                    ) : (
                      <>
                        <button
                          onClick={() => navigate(`/ocr/${sub.id}`)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 rounded-md text-xs font-medium"
                        >
                          <Eye className="w-3.5 h-3.5" /> 1. Duyệt OCR
                        </button>
                        <button
                          onClick={() => navigate(`/grading/${sub.id}`)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 bg-blue-600 text-white hover:bg-blue-700 rounded-md text-xs font-medium"
                        >
                          <FileCheck className="w-3.5 h-3.5" /> 2. Chấm & Giải thích
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Modal Cấu hình Rubric động & Tài liệu RAG */}
      {isRubricOpen && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-2xl max-w-2xl w-full p-6 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center border-b pb-3">
              <h2 className="text-lg font-bold">Cấu hình Kỳ thi, Rubric & Tài liệu RAG</h2>
              <button onClick={() => setIsRubricOpen(false)} className="text-slate-400 hover:text-slate-700">
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-3 text-sm">
              <div>
                <label className="font-semibold text-slate-700 block mb-1">Tên kỳ thi</label>
                <input
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2"
                />
              </div>

              <div>
                <label className="font-semibold text-slate-700 block mb-1">Đề bài Câu 1</label>
                <textarea
                  rows={2}
                  value={editPrompt}
                  onChange={(e) => setEditPrompt(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2"
                />
              </div>

              <div>
                <div className="flex justify-between items-center mb-1">
                  <label className="font-semibold text-slate-700">Các tiêu chí Rubric</label>
                  <button
                    onClick={handleAddCriterion}
                    className="text-xs text-blue-600 font-semibold hover:underline"
                  >
                    + Thêm tiêu chí
                  </button>
                </div>
                <div className="space-y-2">
                  {editCriteria.map((crit, idx) => (
                    <div key={crit.id} className="flex gap-2 items-center">
                      <input
                        value={crit.description}
                        onChange={(e) =>
                          setEditCriteria((prev) =>
                            prev.map((c, i) => (i === idx ? { ...c, description: e.target.value } : c))
                          )
                        }
                        className="flex-1 border border-slate-300 rounded-lg px-3 py-1.5"
                      />
                      <input
                        type="number"
                        step="0.5"
                        value={crit.maxScore}
                        onChange={(e) =>
                          setEditCriteria((prev) =>
                            prev.map((c, i) =>
                              i === idx ? { ...c, maxScore: parseFloat(e.target.value) || 0 } : c
                            )
                          )
                        }
                        className="w-20 border border-slate-300 rounded-lg px-2 py-1.5 text-center"
                      />
                      <button
                        onClick={() => setEditCriteria((prev) => prev.filter((_, i) => i !== idx))}
                        className="text-red-500 hover:text-red-700 p-1"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <label className="font-semibold text-slate-700 block mb-1">
                  Bổ sung tài liệu tham khảo (RAG Knowledge Base)
                </label>
                <input
                  placeholder="Ví dụ: Bai_giang_Chuan_hoa_3NF.pdf"
                  value={newRagName}
                  onChange={(e) => setNewRagName(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg px-3 py-2"
                />
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-3 border-t">
              <button
                onClick={() => setIsRubricOpen(false)}
                className="px-4 py-2 border border-slate-300 rounded-lg text-sm"
              >
                Hủy
              </button>
              <button
                onClick={handleSaveRubric}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-semibold hover:bg-blue-700"
              >
                Lưu & Nâng phiên bản Rubric
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
