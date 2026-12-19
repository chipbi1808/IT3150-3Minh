import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { api } from "../api/examApi";
import { ErrorMessage, Status } from "../components/Feedback";
import MarkdownPreview from "../components/MarkdownPreview";
import RestorationReviewPanel from "../components/RestorationReviewPanel";
import AnswerMappingPanel from "../components/AnswerMappingPanel";
import GradingPanel from "../components/GradingPanel";
import type { AnswerSetList, AnswerSetQuestionInput, Exam, Run, Snapshot, Submission } from "../types/web";

export default function SubmissionWorkspacePage() {
  const params = useParams();
  const location = useLocation();
  const workspaceTab = new URLSearchParams(location.search).get("tab") === "grading" ? "grading" : "ocr";
  const submissionId = params.submissionId || params.id || "";
  const routeExamId = params.examId || "";
  const [sub, setSub] = useState<Submission | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [exam, setExam] = useState<Exam | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [approvedSnapshot, setApprovedSnapshot] = useState<Snapshot | null>(null);
  const [answerSets, setAnswerSets] = useState<AnswerSetList | null>(null);
  const [markdown, setMarkdown] = useState("");
  const [savedMarkdown, setSavedMarkdown] = useState("");
  const [page, setPage] = useState(0);
  const [zoom, setZoom] = useState(100);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [gradeDirty, setGradeDirty] = useState(false);
  const dirty = markdown !== savedMarkdown;
  const anyDirty = dirty || gradeDirty;

  useEffect(() => {
    setMarkdown("");
    setSavedMarkdown("");
    setApprovedSnapshot(null);
    setAnswerSets(null);
    setNotice("");
    setPreview(false);
    setZoom(100);
  }, [submissionId]);

  useEffect(() => {
    let active = true;
    const currentSubmissionId = sub?.id;
    const snapshotId = sub?.currentDocumentSnapshotId;
    const rubricRevision = exam?.rubricRevision;
    if (!currentSubmissionId || !snapshotId || !rubricRevision) {
      setApprovedSnapshot(null);
      setAnswerSets(null);
      return () => { active = false; };
    }
    setApprovedSnapshot(null);
    setAnswerSets(null);
    Promise.all([api.snapshot(snapshotId), api.answerSets(currentSubmissionId)])
      .then(([snapshot, history]) => {
        if (!active) return;
        if (snapshot.id !== snapshotId) throw new Error("DOCUMENT_SNAPSHOT_MISMATCH");
        setApprovedSnapshot(snapshot);
        setAnswerSets(history);
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được mapping câu hỏi");
      });
    return () => { active = false; };
  }, [sub?.id, sub?.currentDocumentSnapshotId, exam?.rubricRevision]);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const submission = await api.submission(submissionId);
        if (routeExamId && submission.examId !== routeExamId) throw new Error("NOT_FOUND");
        const [examValue, list] = await Promise.all([
          api.exam(submission.examId),
          api.list(submission.examId, 1, 100),
        ]);
        const currentRun = submission.currentRunId ? await api.run(submission.currentRunId) : null;
        if (!active) return;
        setSub(submission);
        setExam(examValue);
        setSubmissions(list.data);
        setRun(currentRun);
        if (currentRun?.restoration.status === "complete") {
          const text = currentRun.review?.markdown ?? currentRun.restoration.result?.markdown ?? "";
          setMarkdown(text);
          setSavedMarkdown(text);
        }
        setError("");
        if (currentRun?.job.status === "running") timer = setTimeout(() => void poll(), 1200);
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được bài làm");
      }
    }
    setSub(null);
    setRun(null);
    setPage(0);
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [submissionId, routeExamId, refreshKey]);

  useEffect(() => {
    function protect(event: BeforeUnloadEvent) {
      if (anyDirty) { event.preventDefault(); event.returnValue = ""; }
    }
    function protectLink(event: MouseEvent) {
      if (!anyDirty || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
      const destination = new URL(link.href, window.location.href);
      if (destination.origin !== window.location.origin || destination.href === window.location.href) return;
      if (!window.confirm("Có thay đổi chưa lưu. Bạn muốn bỏ thay đổi và chuyển trang?")) {
        event.preventDefault();
        event.stopPropagation();
      } else {
        if (dirty) setMarkdown(savedMarkdown);
        setGradeDirty(false);
      }
    }
    window.addEventListener("beforeunload", protect);
    document.addEventListener("click", protectLink, true);
    return () => {
      window.removeEventListener("beforeunload", protect);
      document.removeEventListener("click", protectLink, true);
    };
  }, [anyDirty, dirty, savedMarkdown]);

  const selectedPage = sub?.pages[page];
  const reviewPageNumbers = sub?.pages.map((item) => item.pageNumber) ?? [];
  function openReviewPage(pageNumber: number) {
    const pageIndex = sub?.pages.findIndex((item) => item.pageNumber === pageNumber) ?? -1;
    if (pageIndex >= 0) setPage(pageIndex);
  }
  const currentStatus = useMemo(() => {
    if (!run) return sub?.status || "UPLOADED";
    if (run.restoration.status === "complete") return run.review?.approved ? "OCR_APPROVED" : "OCR_NEEDS_REVIEW";
    if (run.job.status === "running") return "running";
    if (run.captureStatus === "complete") return "OCR_NEEDS_REVIEW";
    return run.captureStatus;
  }, [run, sub]);

  async function act(kind: "start" | "resume" | "retry" | "restore" | "restoreRetry") {
    if (!sub || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      if (kind === "start") await api.start(sub);
      else if (run && (kind === "restore" || kind === "restoreRetry")) await api.restore(run, kind === "restoreRetry");
      else if (run) await api.resume(run, kind === "retry");
      setRefreshKey((value) => value + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không thực hiện được thao tác");
    } finally { setBusy(false); }
  }

  async function save(approved: boolean) {
    if (!run || busy || !markdown.trim() || (!dirty && (!approved || run.review?.approved))) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.review(run, markdown, approved);
      setSavedMarkdown(markdown);
      setNotice(approved ? "Đã duyệt và lưu văn bản đã hiệu chỉnh." : "Đã lưu bản nháp.");
      setRefreshKey((value) => value + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không lưu được văn bản");
    } finally { setBusy(false); }
  }

  async function saveAnswerMapping(questions: AnswerSetQuestionInput[]) {
    if (!sub || !approvedSnapshot || !exam?.rubricRevision || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.saveAnswerSet(sub, approvedSnapshot, exam.rubricRevision, questions, crypto.randomUUID());
      const [updatedSubmission, history] = await Promise.all([
        api.submission(sub.id),
        api.answerSets(sub.id),
      ]);
      setSub(updatedSubmission);
      setAnswerSets(history);
      setNotice("Đã lưu AnswerSet revision; các câu sẽ dùng snapshot và rubric đã khóa.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không lưu được mapping câu hỏi");
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-screen-2xl space-y-4">
      <section className="panel flex flex-wrap items-center justify-between gap-3">
        <div><p className="eyebrow">{exam?.title || "Kỳ thi"}</p><h1>{sub?.studentName || "Bài làm"} <span className="muted text-base font-normal">{sub?.studentId}</span></h1><div className="mt-2"><Status value={currentStatus} /></div></div>
        <div className="flex flex-wrap gap-2">
          {sub && <Link className="btn" to={`/?exam=${sub.examId}`}>Về kỳ thi</Link>}
          {sub && <Link className="btn" to={`/exams/${sub.examId}/upload`}>Tải PDF khác</Link>}
          {workspaceTab === "ocr" && <>
            {!run && <button className="btn-primary" disabled={busy || !sub} onClick={() => void act("start")}>Chạy OCR</button>}
            {run?.job.status === "running" && <p role="status" className="self-center text-sm">{run.job.type === "ocr" ? "Đang nhận dạng các trang…" : "Đang hiệu chỉnh văn bản…"}</p>}
            {run && run.job.status !== "running" && run.captureStatus !== "complete" && <>
              <button className="btn" disabled={busy} onClick={() => void act("resume")}>Tiếp tục ảnh chưa gửi</button>
              <button className="btn" disabled={busy} onClick={() => void act("retry")}>Gửi lại ảnh lỗi</button>
            </>}
            {run && run.job.status !== "running" && run.captureStatus === "complete" && run.restoration.status === "not_started" && <button className="btn-primary" disabled={busy} onClick={() => void act("restore")}>Hiệu chỉnh văn bản</button>}
            {run && ["failed", "unknown_outcome"].includes(run.restoration.status) && <button className="btn" disabled={busy || run.job.status === "running"} onClick={() => void act("restoreRetry")}>Hiệu chỉnh lại</button>}
          </>}
        </div>
      </section>
      <ErrorMessage message={error} />
      {notice && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-emerald-800">{notice}</p>}

      <nav aria-label="Chế độ workspace" className="flex gap-2 border-b border-slate-200">
        <Link className={`rounded-t-lg px-4 py-2 text-sm ${workspaceTab === "ocr" ? "border border-b-white border-slate-200 bg-white font-semibold" : "muted hover:bg-slate-50"}`} aria-current={workspaceTab === "ocr" ? "page" : undefined} to={`${location.pathname}?tab=ocr`}>OCR và mapping</Link>
        <Link className={`rounded-t-lg px-4 py-2 text-sm ${workspaceTab === "grading" ? "border border-b-white border-slate-200 bg-white font-semibold" : "muted hover:bg-slate-50"}`} aria-current={workspaceTab === "grading" ? "page" : undefined} to={`${location.pathname}?tab=grading`}>Chấm bài</Link>
      </nav>

      <div className="grid min-h-[72vh] gap-4 lg:grid-cols-[230px_minmax(0,1fr)_minmax(0,1fr)]">
        <aside className="panel min-h-0 space-y-3">
          <h2>Sinh viên</h2>
          <p className="muted text-xs">{submissions.length} bài trong kỳ thi</p>
          <nav aria-label="Chọn sinh viên" className="max-h-[65vh] space-y-2 overflow-y-auto">
            {submissions.map((item) => <Link key={item.id} to={`/exams/${item.examId}/submissions/${item.id}`} className={`block rounded-lg border p-3 text-sm ${item.id === sub?.id ? "border-blue-500 bg-blue-50" : "hover:bg-slate-50"}`}>
              <strong className="block truncate">{item.studentName || item.studentId}</strong><span className="muted">{item.studentId}</span><span className="mt-2 block"><Status value={item.status} /></span>
            </Link>)}
          </nav>
        </aside>

        <section id="student-image-viewer" className="panel flex min-h-0 flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><h2>Ảnh bài thi</h2>{sub?.originalPdf && <a className="text-sm text-blue-700 underline" href={sub.originalPdf.downloadUrl} target="_blank" rel="noreferrer">Mở PDF gốc</a>}</div>
          {!!sub?.pages.length && <div className="flex flex-wrap items-center gap-2">
            <button className="btn" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>Trang trước</button><span className="text-sm">{page + 1} / {sub.pages.length}</span><button className="btn" disabled={page >= sub.pages.length - 1} onClick={() => setPage((value) => value + 1)}>Trang sau</button><span className="ml-auto" /><button className="btn" aria-label="Thu nhỏ" onClick={() => setZoom((value) => Math.max(60, value - 20))}>−</button><span className="text-xs">{zoom}%</span><button className="btn" aria-label="Phóng to" onClick={() => setZoom((value) => Math.min(200, value + 20))}>+</button>
          </div>}
          <div className="min-h-[420px] flex-1 overflow-auto rounded-lg bg-slate-100 p-3 text-center">
            {selectedPage ? <img src={selectedPage.imageUrl} alt={`Trang ${page + 1} bài làm ${sub?.studentId}`} className="mx-auto h-auto" style={{ width: `${zoom}%`, maxWidth: "none" }} /> : <p className="mt-16 muted">Chưa có ảnh bài thi.</p>}
          </div>
          {!!run?.images.length && <div className="flex flex-wrap gap-2">{run.images.map((image) => <span key={image.index} className="rounded bg-slate-50 px-2 py-1 text-xs">Trang {image.index}: {image.status === "succeeded" ? "xong" : image.status}</span>)}</div>}
        </section>

        {workspaceTab === "ocr" ? <section className="panel flex min-h-0 flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2"><div><h2>Văn bản đã hiệu chỉnh</h2><p className="muted text-xs">Có thể sửa nội dung và Markdown trước khi lưu.</p></div>{run?.restoration.result && <button className="btn" onClick={() => setPreview((value) => !value)}>{preview ? "Sửa Markdown" : "Xem trước"}</button>}</div>
          {run?.job.errorCode && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{run.job.errorCode}</p>}
          {!!run?.restoration.result?.warnings.length && <div className="flex flex-wrap gap-1">{run.restoration.result.warnings.map((warning) => <span key={warning} className="rounded bg-amber-100 px-2 py-1 text-xs text-amber-900">{warning}</span>)}</div>}
          {run?.restoration.result ? <>
            <RestorationReviewPanel
              items={run.restoration.result.review ?? []}
              pageNumbers={reviewPageNumbers}
              onOpenPage={openReviewPage}
            />
            {preview ? <div className="min-h-[420px] flex-1 overflow-auto rounded-lg border p-4"><MarkdownPreview markdown={markdown} /></div> : <textarea aria-label="Văn bản đã hiệu chỉnh" className="min-h-[420px] flex-1 resize-y rounded-lg border border-slate-300 p-3 font-mono text-sm leading-6" value={markdown} onChange={(event) => setMarkdown(event.target.value)} />}
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="muted text-xs">{dirty ? "Có thay đổi chưa lưu" : run.review?.approved ? "Văn bản đã duyệt" : "Bản khôi phục cần được đối chiếu với ảnh"}</span><div className="flex gap-2"><button className="btn" disabled={busy || !dirty} onClick={() => void save(false)}>Lưu nháp</button><button className="btn-primary" disabled={busy || !markdown.trim() || (!dirty && !!run.review?.approved)} onClick={() => void save(true)}>Duyệt văn bản</button></div></div>
          </> : <div className="min-h-[420px] flex-1 rounded-lg border border-dashed p-5 text-sm muted">{!run ? "Chạy OCR để nhận dạng các trang. Khi đủ ảnh, chọn Hiệu chỉnh văn bản." : run.captureStatus !== "complete" ? "Kết quả văn bản xuất hiện sau khi OCR hoàn tất và bước hiệu chỉnh hoàn tất." : run.restoration.status === "running" ? "Đang hiệu chỉnh văn bản…" : "Chọn Hiệu chỉnh văn bản để tạo bản có thể sửa."}</div>}
        </section> : exam && sub ? <GradingPanel
          exam={exam}
          submission={sub}
          snapshot={approvedSnapshot}
          answerSets={answerSets}
          approved={sub.status === "OCR_APPROVED" && !sub.hasUnpublishedChanges}
          onDirtyChange={setGradeDirty}
        /> : <section className="panel"><p className="muted">Đang tải dữ liệu bài làm…</p></section>}
      </div>
      {exam && sub && sub.currentDocumentSnapshotId && !exam.rubricRevision && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Đã có văn bản duyệt nhưng kỳ thi chưa có rubric revision. Hãy tải rubric JSON hợp lệ trước khi gán nội dung theo câu.</p>}
      {workspaceTab === "ocr" && exam && sub && approvedSnapshot && answerSets && <AnswerMappingPanel
        exam={exam}
        submission={sub}
        snapshot={approvedSnapshot}
        answerSets={answerSets}
        approved={sub.status === "OCR_APPROVED" && !sub.hasUnpublishedChanges}
        saving={busy}
        onSave={saveAnswerMapping}
      />}
    </div>
  );
}
