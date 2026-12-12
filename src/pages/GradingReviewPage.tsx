import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useExam } from '../context/ExamContext';
import { BookOpen, Quote, History, ShieldCheck } from 'lucide-react';

export default function GradingReviewPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { exam, submissions, finalizeSubmissionGrade } = useExam();

  const submission = submissions.find((s) => s.id === id) || submissions[0];
  const criteria = exam.questions[0].criteria;

  const [scores, setScores] = useState<Record<string, number>>({});
  const [overrideReason, setOverrideReason] = useState('');

  useEffect(() => {
    const initial: Record<string, number> = {};
    criteria.forEach((c) => {
      const found = submission.gradingResults.find((r) => r.criterionId === c.id);
      initial[c.id] = found ? found.finalScore : c.maxScore;
    });
    setScores(initial);
  }, [submission, criteria]);

  const totalScore = Object.values(scores).reduce((a, b) => a + b, 0);
  const isFinalized = submission.status === 'FINALIZED';

  const handleScoreChange = (criterionId: string, max: number, val: string) => {
    const num = parseFloat(val);
    if (isNaN(num)) return;
    const clamped = Math.max(0, Math.min(max, num));
    setScores((prev) => ({ ...prev, [criterionId]: clamped }));
  };

  const handleApprove = () => {
    finalizeSubmissionGrade(submission.id, scores, overrideReason);
  };

  return (
    <div className="space-y-6">
      <div className="bg-white p-5 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-4">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-blue-700 bg-blue-50 px-2 py-0.5 rounded">
            Checkpoint 2: Human Approval & Explainable Grading
          </span>
          <h1 className="text-xl font-bold text-slate-900 mt-1">
            Bảng điểm chi tiết: {submission.studentName} ({submission.studentId})
          </h1>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-right">
            <p className="text-xs text-slate-500">Tổng điểm hiện tại</p>
            <p className="text-2xl font-bold text-blue-600">
              {totalScore} / {exam.questions[0].maxScore}
            </p>
          </div>

          <button
            onClick={handleApprove}
            className={`flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-semibold ${
              isFinalized ? 'bg-green-600 text-white' : 'bg-slate-900 text-white hover:bg-slate-800'
            }`}
          >
            <ShieldCheck className="w-4 h-4" />
            {isFinalized ? 'Đã chốt điểm chính thức (Cập nhật lại)' : 'Phê duyệt điểm chính thức'}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-4">
          {criteria.map((crit) => {
            const res = submission.gradingResults.find((r) => r.criterionId === crit.id);
            return (
              <div key={crit.id} className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
                <div className="flex justify-between items-start gap-4">
                  <div>
                    <span className="text-xs font-semibold text-slate-400">TIÊU CHÍ RUBRIC ({exam.rubricVersion})</span>
                    <h3 className="font-semibold text-slate-900">{crit.description}</h3>
                  </div>
                  <div className="flex items-center gap-2 shrink-0 bg-slate-50 px-3 py-1.5 rounded-lg border border-slate-200">
                    <span className="text-xs text-slate-500">Điểm:</span>
                    <input
                      type="number"
                      step="0.25"
                      min={0}
                      max={crit.maxScore}
                      value={scores[crit.id] ?? 0}
                      onChange={(e) => handleScoreChange(crit.id, crit.maxScore, e.target.value)}
                      className="w-16 font-bold text-center border border-slate-300 rounded px-1 py-0.5 text-sm"
                    />
                    <span className="text-xs text-slate-500">/ {crit.maxScore}</span>
                  </div>
                </div>

                {res && (
                  <div className="space-y-2 pt-2 border-t border-slate-100 text-sm">
                    <p className="text-slate-700">
                      <strong className="text-slate-900">Lập luận của AI:</strong> {res.explanation}
                    </p>
                    <div className="bg-amber-50/70 border-l-4 border-amber-400 p-2.5 rounded-r text-xs text-slate-700 flex gap-2">
                      <Quote className="w-4 h-4 text-amber-600 shrink-0" />
                      <span>
                        <strong>Trích từ bài làm:</strong> "{res.submissionQuote}"
                      </span>
                    </div>
                    <div className="bg-blue-50/70 border-l-4 border-blue-400 p-2.5 rounded-r text-xs text-slate-700 flex gap-2">
                      <BookOpen className="w-4 h-4 text-blue-600 shrink-0" />
                      <span>
                        <strong>Căn cứ tài liệu (RAG):</strong> {res.ragCitation}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>

        <div className="space-y-4">
          <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
            <h3 className="font-semibold text-slate-800 text-sm">Lý do điều chỉnh điểm (nếu có)</h3>
            <textarea
              rows={3}
              placeholder="Ghi chú lý do sửa điểm để lưu vào AuditLog..."
              value={overrideReason}
              onChange={(e) => setOverrideReason(e.target.value)}
              className="w-full text-sm border border-slate-300 rounded-lg p-2.5 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-3">
            <h3 className="font-semibold text-slate-800 text-sm flex items-center gap-1.5">
              <History className="w-4 h-4 text-slate-500" /> Nhật ký truy vết (AuditLog)
            </h3>
            <div className="space-y-3 text-xs max-h-72 overflow-y-auto">
              {submission.auditLogs.map((log) => (
                <div key={log.id} className="border-l-2 border-slate-300 pl-3 py-0.5">
                  <p className="font-semibold text-slate-800">{log.action}</p>
                  <p className="text-slate-600">{log.detail}</p>
                  <p className="text-slate-400 mt-0.5">
                    {log.actor} • {log.timestamp}
                  </p>
                </div>
              ))}
            </div>
            <button
              onClick={() => navigate('/')}
              className="w-full mt-2 py-2 border border-slate-300 rounded-lg text-xs font-medium hover:bg-slate-50"
            >
              ← Quay lại danh sách kỳ thi
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
