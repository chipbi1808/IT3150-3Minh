import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/examApi";
import type { Run, Submission } from "../types/web";
import { ErrorMessage, Status } from "../components/Feedback";
import { matchesLineFilter, type LineFilter } from "../utils/ocrLines";
export default function OcrReviewPage() {
  const { id } = useParams();
  const [sub, setSub] = useState<Submission | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [page, setPage] = useState(0);
  const [filter, setFilter] = useState<LineFilter>("all");
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const submission = await api.submission(id || "");
        const value = submission.currentRunId
          ? await api.run(submission.currentRunId)
          : null;
        if (active) {
          setSub(submission);
          setRun(value);
          setError("");
          if (value?.job.status === "running")
            timer = setTimeout(() => void poll(), 1500);
        }
      } catch (e) {
        if (active)
          setError(e instanceof Error ? e.message : "Không tải được OCR");
      } finally {
        if (active) setLoading(false);
      }
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id, refresh]);
  async function action(
    kind: "start" | "resume" | "retry" | "restore" | "restoreRetry",
  ) {
    if (!sub || busy) return;
    setBusy(true);
    setError("");
    try {
      if (kind === "start") await api.start(sub);
      else if (run) {
        if (kind === "restore" || kind === "restoreRetry")
          await api.restore(run, kind === "restoreRetry");
        else await api.resume(run, kind === "retry");
      }
      setRefresh((n) => n + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không thực hiện được");
    } finally {
      setBusy(false);
    }
  }
  const running = busy || run?.job.status === "running";
  const current = sub?.pages[page];
  const lines =
    run?.pages
      .filter((p) => p.imageIndex === page + 1)
      .flatMap((p) => p.lines) || [];
  const visibleLines = lines.filter((line) => matchesLineFilter(line, filter));
  return (
    <div className="space-y-5">
      <section className="panel flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="eyebrow">Bước 2 / OCR</p>
          <h1>{sub ? sub.studentName : "Bài làm"}</h1>
          <p className="muted">
            {sub?.studentId} · Xem nguồn Hunyuan và SVTR. Sửa văn bản sau bước
            khôi phục.
          </p>
        </div>
        <Link className="btn" to="/">
          Danh sách bài
        </Link>
      </section>
      <ErrorMessage message={error} />
      {loading && <p role="status">Đang tải…</p>}
      {sub && (
        <section className="panel flex flex-wrap items-center gap-3">
          <Status value={sub.status} />
          {!run && (
            <button
              className="btn-primary"
              disabled={running}
              onClick={() => void action("start")}
            >
              Chạy OCR
            </button>
          )}
          {run && running && (
            <p role="status">
              Đang xử lý{" "}
              {run.job.type === "ocr" ? "OCR từng trang" : "khôi phục toàn bài"}
              … Có thể tải lại trang để xem tiến độ.
            </p>
          )}
          {run && !running && run.captureStatus !== "complete" && (
            <>
              <button className="btn" onClick={() => void action("resume")}>
                Tiếp tục ảnh chưa gửi
              </button>
              <button className="btn" onClick={() => void action("retry")}>
                Gửi lại ảnh lỗi / chưa rõ kết quả
              </button>
            </>
          )}
          {run &&
            !running &&
            run.captureStatus === "complete" &&
            run.restoration.status === "not_started" && (
              <button
                className="btn-primary"
                onClick={() => void action("restore")}
              >
                Khôi phục toàn bài
              </button>
            )}
          {run &&
            !running &&
            ["unknown_outcome", "failed"].includes(run.restoration.status) && (
              <div>
                <p className="muted mb-2">
                  Lần khôi phục trước chưa có kết quả đã lưu. Gọi lại có thể
                  phát sinh phí API.
                </p>
                <button
                  className="btn"
                  onClick={() => void action("restoreRetry")}
                >
                  Gọi lại DeepSeek
                </button>
              </div>
            )}
          {run?.restoration.status === "complete" && (
            <Link className="btn-primary" to={`/documents/${run.id}`}>
              Mở văn bản để duyệt
            </Link>
          )}
          <button
            className="btn"
            disabled={busy}
            onClick={() => setRefresh((n) => n + 1)}
          >
            Làm mới
          </button>
          {run?.job.errorCode && (
            <p role="alert" className="text-sm text-red-700">
              {run.job.errorCode}
            </p>
          )}
        </section>
      )}
      {!!run?.images.length && (
        <section className="panel flex flex-wrap gap-3">
          {run.images.map((image) => (
            <div key={image.index} className="text-sm">
              Trang {image.index}: <Status value={image.status} />
              {image.error_code && (
                <span className="ml-2 text-red-700">{image.error_code}</span>
              )}
            </div>
          ))}
        </section>
      )}
      {current && (
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="panel">
            <div className="mb-3 flex flex-wrap gap-2">
              {sub?.pages.map((p, index) => (
                <button
                  className={index === page ? "btn-primary" : "btn"}
                  key={p.id}
                  onClick={() => setPage(index)}
                >
                  Trang {p.pageNumber}
                </button>
              ))}
            </div>
            <img
              className="w-full bg-slate-100 object-contain"
              src={current.imageUrl}
              alt={`Ảnh gốc trang ${page + 1}`}
            />
          </section>
          <section className="panel space-y-3">
            <h2>Kết quả trang {page + 1}</h2>
            <label className="field">
              Lọc kết quả OCR
              <select
                value={filter}
                onChange={(event) =>
                  setFilter(event.target.value as LineFilter)
                }
              >
                <option value="all">Tất cả vùng</option>
                <option value="low">Confidence SVTR dưới 80%</option>
                <option value="missing">Không có confidence SVTR</option>
                <option value="review">
                  Cần kiểm tra (chưa agreement/reviewed)
                </option>
              </select>
            </label>
            {!visibleLines.length && (
              <p className="muted">
                Chưa có kết quả hoặc không có vùng khớp bộ lọc.
              </p>
            )}
            {visibleLines.map((line) => (
              <article key={line.id} className="rounded-lg border p-3 text-sm">
                <p className="eyebrow">
                  Vùng {line.readingOrder} ·{" "}
                  {line.classification || "chưa phân loại"}
                </p>
                <p className="whitespace-pre-wrap">
                  <strong>Hunyuan:</strong> {line.hunyuan}
                </p>
                <p className="mt-2 whitespace-pre-wrap">
                  <strong>SVTR:</strong> {line.svtr ?? "Không có prediction"}
                </p>
                <p className="muted mt-2 text-xs">
                  Confidence SVTR:{" "}
                  {line.confidence == null
                    ? "không có"
                    : `${Math.round(line.confidence * 100)}%`}{" "}
                  · {line.svtrStatus} · {line.verification}
                </p>
              </article>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}
