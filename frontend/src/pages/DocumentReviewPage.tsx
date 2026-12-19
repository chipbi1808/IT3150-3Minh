import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/examApi";
import type { Exam, Run, Snapshot, Submission } from "../types/web";
import MarkdownPreview from "../components/MarkdownPreview";
import { ErrorMessage } from "../components/Feedback";
export default function DocumentReviewPage() {
  const { runId } = useParams();
  const [run, setRun] = useState<Run | null>(null);
  const [sub, setSub] = useState<Submission | null>(null);
  const [exam, setExam] = useState<Exam | null>(null);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [markdown, setMarkdown] = useState("");
  const [savedText, setSavedText] = useState("");
  const [question, setQuestion] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState(true);
  const dirty = markdown !== savedText;
  const load = useCallback(
    async (active: () => boolean = () => true) => {
      const value = await api.run(runId || "");
      const submission = await api.submission(value.submissionId);
      const examValue = await api.exam(submission.examId);
      const published = submission.currentDocumentSnapshotId
        ? await api.snapshot(submission.currentDocumentSnapshotId)
        : null;
      const text =
        value.review?.markdown ?? value.restoration.result?.markdown ?? "";
      if (!active()) return;
      setRun(value);
      setSub(submission);
      setExam(examValue);
      setSnapshot(published?.runId === value.id ? published : null);
      setMarkdown(text);
      setSavedText(text);
      setQuestion(submission.answerMap?.questionId || "");
    },
    [runId],
  );
  useEffect(() => {
    let active = true;
    setRun(null);
    setSub(null);
    setSnapshot(null);
    setError("");
    void load(() => active).catch((e) => {
      if (active)
        setError(e instanceof Error ? e.message : "Không tải được văn bản");
    });
    return () => {
      active = false;
    };
  }, [load]);
  useEffect(() => {
    function protect(event: BeforeUnloadEvent) {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    }
    window.addEventListener("beforeunload", protect);
    return () => window.removeEventListener("beforeunload", protect);
  }, [dirty]);
  async function save(approved: boolean) {
    if (!run || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.review(run, markdown, approved);
      await load();
      setNotice(
        approved
          ? "Đã duyệt và lưu bản Markdown bất biến."
          : "Đã lưu bản nháp.",
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được");
    } finally {
      setBusy(false);
    }
  }
  async function map() {
    if (!sub || !snapshot || !question) return;
    setBusy(true);
    setError("");
    try {
      const value = await api.map(sub, snapshot, question);
      setSub(value);
      setNotice("Đã gán toàn bộ bài làm cho câu hỏi đã chọn.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được câu hỏi");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="space-y-5">
      <section className="panel flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="eyebrow">Bước 3 / Duyệt văn bản</p>
          <h1>{sub?.studentName || "Văn bản toàn bài"}</h1>
          <p className="muted">
            Đối chiếu ảnh gốc và sửa bản khôi phục. Kết quả DeepSeek luôn cần
            người duyệt.
          </p>
        </div>
        {sub && (
          <Link
            className="btn"
            to={`/ocr/${sub.id}`}
            onClick={(event) => {
              if (dirty && !window.confirm("Bản sửa chưa lưu. Rời trang?"))
                event.preventDefault();
            }}
          >
            Xem nguồn OCR
          </Link>
        )}
      </section>
      <ErrorMessage message={error} />
      {notice && (
        <p
          role="status"
          className="rounded-lg bg-emerald-50 p-3 text-emerald-800"
        >
          {notice}
        </p>
      )}
      {run && run.restoration.status !== "complete" && (
        <section className="panel">
          Chưa có bản khôi phục hoàn tất. Mở nguồn OCR để kiểm tra tiến độ.
        </section>
      )}
      {run?.restoration.result && (
        <>
          <section className="panel space-y-3">
            <h2>Cảnh báo & đoạn cần kiểm tra</h2>
            <div className="flex flex-wrap gap-2">
              {run.restoration.result.warnings.map((w) => (
                <span
                  key={w}
                  className="rounded bg-amber-100 px-2 py-1 text-sm text-amber-900"
                >
                  {w}
                </span>
              ))}
            </div>
            {!run.restoration.result.warnings.length && (
              <p className="muted">
                Không có cảnh báo tự động; vẫn cần đối chiếu nội dung với ảnh.
              </p>
            )}
            {(run.restoration.result.review ?? []).map((item, index) => (
              <p key={index} className="text-sm">
                <strong>Trang {item.page}:</strong> {item.text} — {item.reason}
              </p>
            ))}
          </section>
          <div className="grid gap-5 xl:grid-cols-[1fr_2fr]">
            <section className="panel space-y-3">
              <h2>Ảnh gốc</h2>
              {sub?.pages.map((p) => (
                <details key={p.id} open={sub.pages.length === 1}>
                  <summary className="cursor-pointer py-2 text-sm">
                    Trang {p.pageNumber}
                  </summary>
                  <img
                    className="w-full"
                    src={p.imageUrl}
                    alt={`Ảnh gốc trang ${p.pageNumber}`}
                  />
                </details>
              ))}
            </section>
            <section className="panel space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2>Bản văn bản cuối</h2>
                <span className="muted text-xs">
                  {dirty
                    ? "Có thay đổi chưa lưu"
                    : run.review?.approved
                      ? "Bản hiện tại đã duyệt"
                      : "Chưa duyệt"}
                </span>
              </div>
              <label className="field">
                Nội dung Markdown
                <textarea
                  className="min-h-[320px] font-mono text-sm"
                  value={markdown}
                  onChange={(e) => setMarkdown(e.target.value)}
                />
              </label>
              <div className="flex flex-wrap gap-2">
                <button
                  className="btn"
                  disabled={busy || !markdown.trim()}
                  onClick={() => void save(false)}
                >
                  Lưu nháp
                </button>
                <button
                  className="btn-primary"
                  disabled={busy || !markdown.trim()}
                  onClick={() => void save(true)}
                >
                  {busy ? "Đang lưu…" : "Duyệt & lưu"}
                </button>
                <button
                  className="btn"
                  aria-expanded={preview}
                  onClick={() => setPreview((v) => !v)}
                >
                  {preview ? "Ẩn" : "Hiện"} bản xem trước
                </button>
              </div>
              {preview && (
                <div className="rounded-lg border p-4">
                  <MarkdownPreview markdown={markdown} />
                </div>
              )}
            </section>
          </div>
          {snapshot && (
            <section className="panel space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2>Bản đã duyệt · phiên bản {snapshot.reviewRevision}</h2>
                  <p className="muted break-all text-xs">
                    SHA-256: {snapshot.contentHash}
                  </p>
                </div>
                <a className="btn-primary" href={snapshot.downloadUrl}>
                  Tải document.md đã duyệt
                </a>
              </div>
              {(dirty || sub?.hasUnpublishedChanges) && (
                <p className="text-sm text-amber-800">
                  Bản tải xuống vẫn là phiên bản đã duyệt trước đó; hãy “Duyệt &
                  lưu” để xuất bản sửa mới.
                </p>
              )}
              <label className="field max-w-xl">
                Gán toàn bộ bài demo cho một câu hỏi
                <select
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                >
                  <option value="">Chưa chọn câu hỏi</option>
                  {exam?.questions.map((q) => (
                    <option key={q.id} value={q.id}>
                      Câu {q.number}: {q.prompt}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="btn"
                disabled={
                  busy || !question || dirty || !!sub?.hasUnpublishedChanges
                }
                onClick={() => void map()}
              >
                Lưu câu hỏi cho bản đã duyệt
              </button>
              <p className="muted text-xs">
                Chuẩn bị đầu vào RAG; không vẽ vùng trên ảnh và chưa chấm điểm.
              </p>
            </section>
          )}
        </>
      )}
    </div>
  );
}
