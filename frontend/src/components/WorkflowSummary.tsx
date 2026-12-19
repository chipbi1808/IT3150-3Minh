import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { workflowApi } from "../api/workflows";
import type { WorkflowSummary as WorkflowSummaryData } from "../types/web";
import { ErrorMessage } from "./Feedback";

const FILTER_BUTTONS: { filter: string; label: string; count?: (s: WorkflowSummaryData) => number }[] = [
  { filter: "all", label: "Tất cả", count: (s) => s.totalSubmissions },
  { filter: "needs_action", label: "Chưa chốt điểm", count: (s) => Math.max(0, s.totalSubmissions - s.finalized) },
  { filter: "needs_ocr_review", label: "Chờ duyệt văn bản", count: (s) => s.uploaded + s.processing + s.ocrNeedsReview },
  { filter: "ready_to_grade", label: "Sẵn sàng chấm" },
  { filter: "needs_finalization", label: "Chờ chốt điểm", count: (s) => s.readyToFinalize },
  { filter: "needs_attention", label: "Cần chú ý / lỗi", count: (s) => s.needsAttention },
  { filter: "finalized", label: "Đã chốt điểm", count: (s) => s.finalized },
];

export default function WorkflowSummary({
  examId,
  activeFilter,
  refreshKey = 0,
  onSelectFilter,
}: {
  examId: string;
  activeFilter: string;
  refreshKey?: number;
  onSelectFilter: (filter: string) => void;
}) {
  const [summary, setSummary] = useState<WorkflowSummaryData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    workflowApi
      .workflowSummary(examId)
      .then((data) => {
        if (active) {
          setSummary(data);
          setError("");
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được tổng quan tiến độ kỳ thi.");
      });
    return () => {
      active = false;
    };
  }, [examId, refreshKey]);

  return (
    <section className="panel space-y-3" aria-labelledby="workflow-summary-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="workflow-summary-title">Tổng quan tiến độ kỳ thi</h2>
          <p className="muted text-sm">Số liệu tính trên toàn bộ bài làm của kỳ thi để lọc nhanh việc cần làm.</p>
        </div>
        {summary?.nextActionSubmissionId && (
          <Link
            className="btn-primary text-sm"
            to={`/exams/${examId}/submissions/${summary.nextActionSubmissionId}${
              activeFilter && activeFilter !== "all" ? `?workflowFilter=${encodeURIComponent(activeFilter)}` : ""
            }`}
          >
            Mở bài cần làm tiếp
          </Link>
        )}
      </div>

      <ErrorMessage message={error} />

      {summary && (
        <>
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4 lg:grid-cols-8">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
              <span className="muted block">Tổng bài làm</span>
              <strong className="text-base">{summary.totalSubmissions}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
              <span className="muted block">Chưa xử lý</span>
              <strong className="text-base">{summary.uploaded}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-blue-50 p-2">
              <span className="muted block">Đang xử lý</span>
              <strong className="text-base">{summary.processing}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-amber-50 p-2">
              <span className="muted block">Chờ duyệt</span>
              <strong className="text-base">{summary.ocrNeedsReview}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-emerald-50 p-2">
              <span className="muted block">Đã duyệt</span>
              <strong className="text-base">{summary.ocrApproved}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-indigo-50 p-2">
              <span className="muted block">Chờ chốt điểm</span>
              <strong className="text-base">{summary.readyToFinalize}</strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-emerald-100 p-2">
              <span className="muted block">Đã chốt điểm</span>
              <strong className="text-base">{summary.finalized}</strong>
            </div>
            <div className="rounded-lg border border-red-200 bg-red-50 p-2">
              <span className="muted block">Cần chú ý</span>
              <strong className="text-base text-red-900">{summary.needsAttention}</strong>
            </div>
          </div>

          <div className="flex flex-wrap gap-2" role="group" aria-label="Bộ lọc tiến độ kỳ thi">
            {FILTER_BUTTONS.map((btn) => {
              const pressed = (activeFilter || "all") === btn.filter;
              const num = btn.count ? btn.count(summary) : null;
              return (
                <button
                  key={btn.filter}
                  type="button"
                  aria-pressed={pressed}
                  className={`rounded-full px-3 py-1 text-xs font-medium ${
                    pressed ? "bg-slate-900 text-white" : "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                  onClick={() => onSelectFilter(btn.filter)}
                >
                  {btn.label}
                  {num !== null ? ` (${num})` : ""}
                </button>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
