import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useWorkflowConfig } from "../hooks/useWorkflowConfig";
import { workflowApi } from "../api/workflows";
import type { ProcessingBatch } from "../types/web";
import { ErrorMessage } from "./Feedback";

export default function BatchProcessingPanel({
  examId,
  totalSubmissions,
  onBatchUpdated,
}: {
  examId: string;
  totalSubmissions: number;
  onBatchUpdated?: () => void;
}) {
  const { flags, error: configError } = useWorkflowConfig();
  const canCreate = Boolean(flags?.WORKFLOW_AUTOMATION_ENABLED && flags.WORKFLOW_BATCH_ENABLED);
  const [batch, setBatch] = useState<ProcessingBatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const intentRef = useRef<{ examId: string; key: string } | null>(null);
  const onBatchUpdatedRef = useRef(onBatchUpdated);
  onBatchUpdatedRef.current = onBatchUpdated;

  useEffect(() => {
    let active = true;
    setBatch(null);
    setError("");
    setNotice("");
    workflowApi
      .listBatches(examId, 1, 5)
      .then((res) => {
        if (active && res.data[0]) setBatch(res.data[0]);
      })
      .catch(() => {
        /* ignore initial fetch error if endpoint unavailable */
      });
    return () => {
      active = false;
    };
  }, [examId]);

  const activeWork = Boolean(batch && (batch.summary.queued > 0 || batch.summary.running > 0));

  useEffect(() => {
    if (!batch || !activeWork) return;
    let active = true;
    const timer = window.setTimeout(() => {
      workflowApi
        .getBatch(batch.id)
        .then((updated) => {
          if (!active) return;
          setBatch(updated);
          if (updated.summary.queued === 0 && updated.summary.running === 0) {
            onBatchUpdatedRef.current?.();
          }
        })
        .catch((cause: unknown) => {
          if (active) setError(cause instanceof Error ? cause.message : "Không tải được trạng thái batch");
        });
    }, 1000);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [batch, activeWork]);

  async function startAll() {
    if (!canCreate || busy || !totalSubmissions) return;
    if (!intentRef.current || intentRef.current.examId !== examId) {
      intentRef.current = { examId, key: crypto.randomUUID() };
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await workflowApi.createBatch(examId, intentRef.current.key, {
        selectAllEligible: true,
        skipApproved: true,
      });
      intentRef.current = null;
      setBatch(res.batch);
      setNotice(`Đã đưa ${res.batch.summary.total} bài trong kỳ thi vào đợt xử lý.`);
    } catch (cause) {
      const code = cause instanceof Error ? cause.message : "Không tạo được đợt xử lý";
      setError(
        code === "WORKFLOW_DISABLED"
          ? "Hàng đợi xử lý hàng loạt đang tắt theo cấu hình server (WORKFLOW_AUTOMATION_ENABLED)."
          : code,
      );
    } finally {
      setBusy(false);
    }
  }

  async function control(action: "pause" | "resume" | "cancel") {
    if (!batch || busy) return;
    setBusy(true);
    setError("");
    try {
      const updated =
        action === "pause"
          ? await workflowApi.pauseBatch(batch.id)
          : action === "resume"
            ? await workflowApi.resumeBatch(batch.id)
            : await workflowApi.cancelBatch(batch.id);
      setBatch(updated);
      setNotice(
        action === "pause"
          ? "Đã tạm dừng các bài đang chờ trong hàng đợi (bài đang chạy và bài đã xong được giữ nguyên)."
          : action === "resume"
            ? "Đã tiếp tục hàng đợi."
            : "Đã hủy các bài chưa xử lý xong (kết quả đã hoàn thành được giữ nguyên).",
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không cập nhật được batch");
    } finally {
      setBusy(false);
    }
  }

  const attentionItems =
    batch?.items.filter(
      (item) =>
        item.workflowStatus === "failed" ||
        item.workflowStatus === "unknown_outcome" ||
        item.workflowStatus === "needs_review" ||
        item.outcome === "rejected",
    ) ?? [];

  return (
    <section className="panel space-y-4" aria-labelledby="batch-processing-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="batch-processing-title">Xử lý tự động cả kỳ thi</h2>
          <p className="muted text-sm">
            Chạy OCR và hiệu chỉnh tuần tự cho toàn bộ bài chưa duyệt của kỳ thi. Không cần giữ trình duyệt mở; bản nháp sửa tay và bài đã duyệt không bị ghi đè.
          </p>
        </div>
        {canCreate && <button
          type="button"
          className="btn-primary shrink-0"
          disabled={busy || totalSubmissions === 0}
          onClick={() => void startAll()}
        >
          {busy ? "Đang xếp hàng…" : "Xử lý tất cả"}
        </button>}
      </div>

      <ErrorMessage message={configError || error} />
      {flags && !canCreate && <p className="muted text-sm">Xử lý hàng loạt đang tắt. Bạn có thể mở từng bài để nhận dạng và chấm.</p>}
      {notice && (
        <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}

      {batch && (
        <div className="space-y-3 rounded-xl border border-slate-200 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="rounded bg-slate-100 px-2 py-1">Tổng khóa: {batch.summary.total}</span>
              <span className="rounded bg-blue-50 px-2 py-1 text-blue-900">Đang chờ: {batch.summary.queued}</span>
              <span className="rounded bg-blue-100 px-2 py-1 text-blue-900">Đang chạy: {batch.summary.running}</span>
              <span className="rounded bg-amber-50 px-2 py-1 text-amber-900">Tạm dừng: {batch.summary.paused}</span>
              <span className="rounded bg-emerald-50 px-2 py-1 text-emerald-900">Chờ duyệt: {batch.summary.needsReview}</span>
              <span className="rounded bg-red-50 px-2 py-1 text-red-900">Lỗi: {batch.summary.failed}</span>
              <span className="rounded bg-amber-100 px-2 py-1 text-amber-950">Chưa rõ kết quả: {batch.summary.unknownOutcome}</span>
              {batch.summary.cancelled > 0 && (
                <span className="rounded bg-slate-200 px-2 py-1 text-slate-800">Đã hủy: {batch.summary.cancelled}</span>
              )}
              {batch.summary.skipped > 0 && (
                <span className="rounded bg-slate-100 px-2 py-1 text-slate-700">Bỏ qua (đã duyệt): {batch.summary.skipped}</span>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              {batch.summary.queued > 0 && (
                <button type="button" className="btn text-xs" disabled={busy} onClick={() => void control("pause")}>
                  Tạm dừng hàng đợi
                </button>
              )}
              {batch.summary.paused > 0 && (
                <button type="button" className="btn-primary text-xs" disabled={busy} onClick={() => void control("resume")}>
                  Tiếp tục hàng đợi
                </button>
              )}
              {(batch.summary.queued > 0 || batch.summary.paused > 0 || batch.summary.failed > 0 || batch.summary.unknownOutcome > 0) && (
                <button type="button" className="btn text-xs" disabled={busy} onClick={() => void control("cancel")}>
                  Hủy phần chưa chạy
                </button>
              )}
            </div>
          </div>

          {attentionItems.length > 0 && (
            <div className="space-y-1">
              <p className="text-xs font-semibold text-slate-700">Chi tiết bài trong đợt ({attentionItems.length}):</p>
              <ul className="max-h-48 divide-y overflow-y-auto rounded-lg border border-slate-200 text-xs">
                {attentionItems.map((item) => (
                  <li key={item.submissionId} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                    <span>
                      Bài <span className="font-mono">{item.submissionId.slice(0, 8)}</span> ·{" "}
                      {item.workflowStatus === "failed"
                        ? `Lỗi (${item.errorCode || "STAGE_FAILED"})`
                        : item.workflowStatus === "unknown_outcome"
                          ? `Chưa rõ kết quả (${item.errorCode || "UNKNOWN"})`
                          : item.workflowStatus === "needs_review"
                            ? "Sẵn sàng duyệt"
                            : `Từ chối (${item.reasonCode})`}
                    </span>
                    {item.outcome !== "rejected" && (
                      <Link className="text-blue-700 underline" to={`/exams/${examId}/submissions/${item.submissionId}`}>
                        Mở bài xử lý
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
