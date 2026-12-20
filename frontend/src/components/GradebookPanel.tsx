import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { workflowApi } from "../api/workflows";
import type { GradebookResponse } from "../types/web";
import { ErrorMessage } from "./Feedback";

const STATUS_TEXT: Record<string, string> = {
  finalized: "Đã chốt điểm",
  stale: "Cần chấm lại",
  ready_to_finalize: "Chờ chốt điểm",
  pending: "Chưa có điểm",
};

export default function GradebookPanel({
  examId,
  search = "",
  workflowFilter = "all",
  refreshKey = 0,
}: {
  examId: string;
  search?: string;
  workflowFilter?: string;
  refreshKey?: number;
}) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<GradebookResponse | null>(null);
  const [error, setError] = useState("");
  const pageSize = 100;

  useEffect(() => {
    setPage(1);
  }, [examId, search, workflowFilter]);

  useEffect(() => {
    let active = true;
    workflowApi
      .gradebook(examId, { page, pageSize, search: search.trim(), workflowFilter })
      .then((res) => {
        if (active) {
          setData(res);
          setError("");
        }
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được bảng điểm.");
      });
    return () => {
      active = false;
    };
  }, [examId, page, search, workflowFilter, refreshKey]);

  const csvUrl = workflowApi.gradebookCsvUrl(examId, { search: search.trim(), workflowFilter });

  return (
    <section className="panel space-y-4" aria-labelledby="gradebook-panel-title">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="gradebook-panel-title">Bảng điểm kỳ thi</h2>
          <p className="muted text-sm">
            Tách riêng điểm AI gợi ý và điểm đã chốt chính thức; bài chưa chốt hoặc cần chấm lại không tính thành 0.
          </p>
        </div>
        <a className="btn" href={csvUrl} download={`gradebook-${examId}.csv`}>
          Xuất bảng điểm CSV
        </a>
      </div>

      <ErrorMessage message={error} />

      {data && (
        <>
          <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
              <span className="muted block">Tiến độ chốt điểm</span>
              <strong>
                {data.summary.finalizedCount} / {data.summary.totalSubmissions}
              </strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
              <span className="muted block">
                Tỷ lệ đạt ({data.summary.finalizedCount} bài đã chốt)
              </span>
              <strong>
                {data.summary.passRate === null ? "—" : `${Math.round(data.summary.passRate * 100)}% (${data.summary.passCount}/${data.summary.finalizedCount})`}
              </strong>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
              <span className="muted block">
                Điểm TB ({data.summary.finalizedCount} bài đã chốt)
              </span>
              <strong>{data.summary.averageFinalScore ?? "—"}</strong>
            </div>
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-2">
              <span className="muted block">Cần chấm lại</span>
              <strong>{data.summary.staleCount}</strong>
            </div>
          </div>

          {!data.data.length ? (
            <p className="muted text-sm">Chưa có bài nào khớp điều kiện trong bảng điểm.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b text-slate-500">
                    <th>MSSV & họ tên</th>
                    <th>Trạng thái</th>
                    <th>Điểm AI</th>
                    <th>Điểm cuối</th>
                    <th>Kết quả</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {data.data.map((row) => (
                    <tr key={row.submissionId} className="border-b last:border-0">
                      <td>
                        <strong>{row.studentName || row.studentId}</strong>
                        <div className="muted font-mono text-xs">{row.studentId}</div>
                      </td>
                      <td>
                        <span className={row.stale ? "text-amber-900 font-medium" : ""}>
                          {STATUS_TEXT[row.gradeStatus] || row.gradeStatus}
                        </span>
                      </td>
                      <td>{row.aiScore ?? "—"}</td>
                      <td>
                        <strong>{row.finalScore !== null ? `${row.finalScore} / ${row.maxScore}` : "—"}</strong>
                      </td>
                      <td>{row.passed === null ? "—" : row.passed ? "Đạt" : "Chưa đạt"}</td>
                      <td>
                        <Link
                          className="text-blue-700 underline"
                          to={`/exams/${examId}/submissions/${row.submissionId}?tab=grading`}
                        >
                          Xem chấm bài
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {data.pagination.totalItems > pageSize && (
            <div className="flex items-center gap-3 text-sm">
              <button
                type="button"
                className="btn"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                Trang trước
              </button>
              <span>
                Trang {page} / {Math.ceil(data.pagination.totalItems / pageSize)}
              </span>
              <button
                type="button"
                className="btn"
                disabled={page * pageSize >= data.pagination.totalItems}
                onClick={() => setPage((p) => p + 1)}
              >
                Trang tiếp theo
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
