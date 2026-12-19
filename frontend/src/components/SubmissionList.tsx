import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { workflowApi } from "../api/workflows";
import { ErrorMessage, Status } from "./Feedback";
import type { Submission } from "../types/web";

const WORKFLOW_FILTER_LABELS: Record<string, string> = {
  all: "Tất cả",
  needs_action: "Chưa chốt điểm",
  needs_ocr_review: "Chờ duyệt văn bản",
  ready_to_grade: "Sẵn sàng chấm",
  needs_finalization: "Chờ chốt điểm",
  needs_attention: "Cần chú ý / lỗi",
  finalized: "Đã chốt điểm",
};

export default function SubmissionList({
  examId,
  page = 1,
  search = "",
  status = "",
  workflowFilter = "all",
  refreshKey = 0,
  onQueryChange,
  onRefresh,
}: {
  examId: string;
  page?: number;
  search?: string;
  status?: string;
  workflowFilter?: string;
  refreshKey?: number;
  onQueryChange?: (next: { page?: number; search?: string; status?: string; workflowFilter?: string }, replace?: boolean) => void;
  onRefresh?: () => void;
}) {
  const [rows, setRows] = useState<Submission[]>([]);
  const [total, setTotal] = useState(0);
  const [searchInput, setSearchInput] = useState(search);
  const [localReload, setLocalReload] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const pageSize = 100;

  useEffect(() => {
    setSearchInput(search);
  }, [search]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (searchInput !== search) {
        onQueryChange?.({ search: searchInput, page: 1 }, true);
      }
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput, search, onQueryChange]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    workflowApi
      .listSubmissionsFiltered(examId, {
        page,
        pageSize,
        search: search.trim(),
        status,
        workflowFilter,
      })
      .then((result) => {
        if (!active) return;
        setRows(result.data);
        setTotal(result.pagination.totalItems);
        setError("");
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được bài làm.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [examId, page, search, status, workflowFilter, refreshKey, localReload]);

  const filterSuffix = workflowFilter && workflowFilter !== "all" ? `?workflowFilter=${encodeURIComponent(workflowFilter)}` : "";

  return (
    <section className="panel space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2>Danh sách sinh viên</h2>
          <p className="muted text-sm">Mỗi PDF là một bài làm theo MSSV.</p>
        </div>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setLocalReload((value) => value + 1);
            onRefresh?.();
          }}
        >
          Làm mới
        </button>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="field flex-1">
          Tìm sinh viên
          <input
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="MSSV hoặc họ tên"
          />
        </label>
        <label className="field">
          Nhóm việc
          <select
            value={workflowFilter || "all"}
            onChange={(event) => onQueryChange?.({ workflowFilter: event.target.value, page: 1 })}
          >
            {Object.entries(WORKFLOW_FILTER_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Trạng thái OCR
          <select
            value={status}
            onChange={(event) => onQueryChange?.({ status: event.target.value, page: 1 })}
          >
            <option value="">Tất cả</option>
            <option value="UPLOADED">Đã tải bài</option>
            <option value="OCR_PROCESSING">Đang OCR</option>
            <option value="OCR_PARTIAL">OCR chưa đủ trang</option>
            <option value="OCR_NEEDS_REVIEW">Chờ duyệt văn bản</option>
            <option value="OCR_APPROVED">Đã duyệt văn bản</option>
          </select>
        </label>
        <span className="text-sm text-slate-600">{total} bài làm</span>
      </div>
      <ErrorMessage message={error} />
      {loading ? (
        <p role="status" className="muted">Đang tải bài làm…</p>
      ) : !rows.length ? (
        <p className="muted">Không tìm thấy bài làm.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b text-slate-500">
                <th>Sinh viên</th>
                <th>Trang</th>
                <th>Trạng thái</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((sub) => (
                <tr key={sub.id} className="border-b last:border-0">
                  <td>
                    <strong>{sub.studentName || sub.studentId}</strong>
                    <div className="muted">{sub.studentId}</div>
                  </td>
                  <td>{sub.pages.length}</td>
                  <td>
                    <Status value={sub.status} />
                  </td>
                  <td>
                    <Link className="text-blue-700 underline" to={`/exams/${examId}/submissions/${sub.id}${filterSuffix}`}>
                      Mở bài làm
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {total > pageSize && (
        <div className="flex items-center gap-3">
          <button
            type="button"
            className="btn"
            disabled={loading || page <= 1}
            onClick={() => onQueryChange?.({ page: Math.max(1, page - 1) })}
          >
            Trang trước
          </button>
          <span className="text-sm">
            Trang {page} / {Math.ceil(total / pageSize)}
          </span>
          <button
            type="button"
            className="btn"
            disabled={loading || page * pageSize >= total}
            onClick={() => onQueryChange?.({ page: page + 1 })}
          >
            Trang tiếp theo
          </button>
        </div>
      )}
    </section>
  );
}
