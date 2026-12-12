import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useExam } from '../context/ExamContext';
import { OCRLine } from '../types/exam';
import { AlertCircle, CheckCircle2, Filter, ArrowRight } from 'lucide-react';

export default function OcrReviewPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { submissions, saveOcrCorrections } = useExam();

  const submission = submissions.find((s) => s.id === id) || submissions[0];
  const [pageIdx, setPageIdx] = useState(0);
  const currentPage = submission.pages[pageIdx] || submission.pages[0];

  const [lines, setLines] = useState<OCRLine[]>(currentPage?.ocrLines || []);
  const [activeLineId, setActiveLineId] = useState<string | null>(null);
  const [onlyLowConf, setOnlyLowConf] = useState(false);

  useEffect(() => {
    const pageLines = submission.pages[pageIdx]?.ocrLines || [];
    setLines(pageLines);
    setActiveLineId(pageLines[0]?.id || null);
  }, [submission, pageIdx]);

  const handleTextChange = (lineId: string, newText: string) => {
    setLines((prev) =>
      prev.map((l) =>
        l.id === lineId ? { ...l, correctedText: newText, isEdited: newText !== l.text } : l
      )
    );
  };

  const handleConfirm = () => {
    if (currentPage) {
      saveOcrCorrections(submission.id, currentPage.pageNumber, lines);
    }
    navigate(`/grading/${submission.id}`);
  };

  const displayedLines = onlyLowConf ? lines.filter((l) => l.confidence < 0.75) : lines;

  return (
    <div className="space-y-4">
      <div className="bg-white p-4 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-4">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-amber-700 bg-amber-50 px-2 py-0.5 rounded">
            Checkpoint 1: Human-in-the-loop OCR
          </span>
          <h1 className="text-lg font-bold text-slate-900 mt-1">
            Đối chiếu bài làm: {submission.studentName} ({submission.studentId})
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Chuyển trang bài làm */}
          <div className="flex bg-slate-100 p-1 rounded-lg">
            {submission.pages.map((p, idx) => (
              <button
                key={p.pageNumber}
                onClick={() => setPageIdx(idx)}
                className={`px-3 py-1 rounded-md text-xs font-semibold ${
                  pageIdx === idx ? 'bg-white shadow text-slate-900' : 'text-slate-600'
                }`}
              >
                Trang {p.pageNumber}
              </button>
            ))}
          </div>

          <button
            onClick={() => setOnlyLowConf(!onlyLowConf)}
            className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border ${
              onlyLowConf
                ? 'bg-amber-100 border-amber-400 text-amber-900'
                : 'bg-white border-slate-300 text-slate-700 hover:bg-slate-50'
            }`}
          >
            <Filter className="w-3.5 h-3.5" />
            {onlyLowConf ? 'Đang lọc tin cậy thấp' : 'Lọc dòng < 75%'}
          </button>

          <button
            onClick={handleConfirm}
            className="flex items-center gap-2 px-4 py-2 bg-emerald-600 text-white rounded-lg hover:bg-emerald-700 text-xs font-semibold"
          >
            Xác nhận OCR & Chấm điểm <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Split-View */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 h-[calc(100vh-220px)]">
        <div className="bg-slate-900 rounded-xl p-4 overflow-auto flex justify-center items-start relative">
          {currentPage && (
            <div className="relative inline-block w-full max-w-[540px]">
              <img src={currentPage.imageUrl} alt="Bài làm" className="w-full h-auto rounded shadow-lg block" />
              {lines.map((line) => {
                const [x, y, w, h] = line.bbox;
                const isSelected = line.id === activeLineId;
                const isLowConf = line.confidence < 0.75;
                return (
                  <div
                    key={line.id}
                    onClick={() => setActiveLineId(line.id)}
                    style={{ left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%` }}
                    className={`absolute cursor-pointer transition-all rounded-sm ${
                      isSelected
                        ? 'border-2 border-blue-500 bg-blue-500/25 ring-2 ring-blue-300'
                        : isLowConf
                        ? 'border-2 border-amber-400 bg-amber-400/20'
                        : 'border border-emerald-400/70 bg-emerald-400/10'
                    }`}
                  />
                );
              })}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-4 overflow-y-auto space-y-3">
          <div className="flex justify-between items-center pb-2 border-b border-slate-100">
            <span className="text-sm font-semibold text-slate-700">
              Trang {currentPage?.pageNumber} — {displayedLines.length} dòng văn bản
            </span>
          </div>

          {displayedLines.map((line) => {
            const isSelected = line.id === activeLineId;
            const isLowConf = line.confidence < 0.75;
            return (
              <div
                key={line.id}
                onClick={() => setActiveLineId(line.id)}
                className={`p-3 rounded-lg border transition-all cursor-pointer ${
                  isSelected
                    ? 'border-blue-500 bg-blue-50/40 ring-1 ring-blue-500'
                    : isLowConf
                    ? 'border-amber-300 bg-amber-50/40'
                    : 'border-slate-200'
                }`}
              >
                <div className="flex justify-between items-center mb-1.5">
                  <span className="text-xs font-mono font-semibold text-slate-500">Dòng #{line.lineNumber}</span>
                  <div className="flex items-center gap-2">
                    {line.isEdited && (
                      <span className="text-xs px-2 py-0.5 rounded bg-blue-100 text-blue-700 font-medium">
                        Đã sửa
                      </span>
                    )}
                    <span
                      className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded ${
                        isLowConf ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'
                      }`}
                    >
                      {isLowConf ? <AlertCircle className="w-3 h-3" /> : <CheckCircle2 className="w-3 h-3" />}
                      Tin cậy: {Math.round(line.confidence * 100)}%
                    </span>
                  </div>
                </div>

                <textarea
                  rows={2}
                  value={line.correctedText}
                  onChange={(e) => handleTextChange(line.id, e.target.value)}
                  className="w-full text-sm text-slate-900 bg-white border border-slate-300 rounded-md p-2 focus:outline-none focus:border-blue-500"
                />
                {line.isEdited && (
                  <p className="text-xs text-slate-400 mt-1 line-through">Gốc OCR: {line.text}</p>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
