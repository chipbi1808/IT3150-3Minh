import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/examApi";
import { useWorkflowConfig } from "../hooks/useWorkflowConfig";
import { workflowApi } from "../api/workflows";
import DraftConflictBanner from "../components/DraftConflictBanner";
import { ErrorMessage, Status } from "../components/Feedback";
import MarkdownPreview from "../components/MarkdownPreview";
import RestorationReviewPanel from "../components/RestorationReviewPanel";
import AnswerMappingPanel from "../components/AnswerMappingPanel";
import GradingPanel from "../components/GradingPanel";
import SubmissionReviewPanel from "../components/SubmissionReviewPanel";
import { useNavigationGuard, usePersistentDraft } from "../hooks/usePreparationDraft";
import type { AnswerSetList, AnswerSetQuestionInput, Exam, ProcessingWorkflow, ReviewAndGradeResponse, Run, Snapshot, Submission } from "../types/web";

export default function SubmissionWorkspacePage() {
  const params = useParams();
  const submissionId = params.submissionId || params.id || "";
  return <SubmissionWorkspace key={submissionId} />;
}

function SubmissionWorkspace() {
  const params = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const searchParams = new URLSearchParams(location.search);
  const workspaceTab = searchParams.get("tab") === "grading" ? "grading" : "ocr";
  const activeFilter = searchParams.get("workflowFilter") || "all";
  const submissionId = params.submissionId || params.id || "";
  const routeExamId = params.examId || "";
  const { flags, error: configError } = useWorkflowConfig();
  const [manualTools, setManualTools] = useState(false);
  const showManual = manualTools || flags?.WORKFLOW_AUTOMATION_ENABLED === false;
  const [sub, setSub] = useState<Submission | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [sidebarTotal, setSidebarTotal] = useState(0);
  const [sidebarPage, setSidebarPage] = useState(1);
  const [sidebarSearch, setSidebarSearch] = useState("");
  const [sidebarError, setSidebarError] = useState("");
  const [exam, setExam] = useState<Exam | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [workflow, setWorkflow] = useState<ProcessingWorkflow | null>(null);
  const [approvedSnapshot, setApprovedSnapshot] = useState<Snapshot | null>(null);
  const [answerSets, setAnswerSets] = useState<AnswerSetList | null>(null);
  const [markdown, setMarkdown] = useState("");
  const [savedMarkdown, setSavedMarkdown] = useState("");
  const [page, setPage] = useState(0);
  const [zoom, setZoom] = useState(100);
  const [preview, setPreview] = useState(false);
  const [mobilePane, setMobilePane] = useState<"work" | "image">("work");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [gradeDirty, setGradeDirty] = useState(false);
  const [mappingDirty, setMappingDirty] = useState(false);
  const [pendingGradingTab, setPendingGradingTab] = useState(false);
  const textDraft = usePersistentDraft<{ markdown: string; runId: string }>(
    `/api/v1/submissions/${encodeURIComponent(submissionId)}/review-text-draft`,
    `submission-text:${submissionId}`,
  );
  const loadTextDraft = textDraft.load;
  const [textDraftLoaded, setTextDraftLoaded] = useState(false);
  const draftRef = useRef<{ markdown: string; runId: string } | null>(null);
  const editedRef = useRef(false);
  const dirty = markdown !== savedMarkdown;
  const anyDirty = dirty || gradeDirty || mappingDirty || textDraft.hasUnsynced;
  useNavigationGuard(
    anyDirty,
    "Có thay đổi chưa lưu. Bạn muốn bỏ thay đổi và chuyển trang?",
  );

  useEffect(() => {
    if (!pendingGradingTab || anyDirty) return;
    setPendingGradingTab(false);
    const nextParams = new URLSearchParams(location.search);
    nextParams.set("tab", "grading");
    navigate(`${location.pathname}?${nextParams.toString()}`, { replace: true });
  }, [pendingGradingTab, anyDirty, location.pathname, location.search, navigate]);

  useEffect(() => {
    let active = true;
    loadTextDraft().then((draft) => {
      if (!active) return;
      draftRef.current = draft;
      setTextDraftLoaded(true);
    }).catch(() => {
      if (active) setError("Không tải được nháp văn bản; hãy kiểm tra kết nối và tải lại trang.");
    });
    return () => { active = false; };
  }, [loadTextDraft]);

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
        const examValue = await api.exam(submission.examId);
        const currentRun = submission.currentRunId ? await api.run(submission.currentRunId) : null;
        const latestWorkflow = await workflowApi.submissionWorkflows(submission.id).then((res) => res.latest).catch(() => null);
        if (!active) return;
        setSub(submission);
        setExam(examValue);
        setRun(currentRun);
        setWorkflow(latestWorkflow);
        if (currentRun?.restoration.status === "complete") {
          const text = currentRun.review?.markdown ?? currentRun.restoration.result?.markdown ?? "";
          setSavedMarkdown(text);
          if (!editedRef.current && textDraftLoaded) {
            const draft = draftRef.current;
            setMarkdown(draft?.markdown ?? text);
            if (draft && draft.runId !== currentRun.id && draft.markdown !== text) {
              setNotice("Nháp văn bản thuộc lượt xử lý trước; hãy đối chiếu trước khi duyệt.");
            }
          }
        }
        setError("");
        const wfActive = latestWorkflow && (latestWorkflow.status === "queued" || latestWorkflow.status === "running");
        if (currentRun?.job.status === "running" || wfActive) timer = setTimeout(() => void poll(), 1200);
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Không tải được bài làm");
      }
    }
    setSub(null);
    setRun(null);
    setPage(0);
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [submissionId, routeExamId, refreshKey, textDraftLoaded]);

  useEffect(() => {
    if (!sub?.examId) return;
    let active = true;
    const timer = window.setTimeout(() => {
      workflowApi
        .listSubmissionsFiltered(sub.examId, {
          page: sidebarPage,
          pageSize: 100,
          search: sidebarSearch.trim(),
          workflowFilter: activeFilter,
        })
        .then((list) => {
          if (active) { setSubmissions(list.data); setSidebarTotal(list.pagination.totalItems); setSidebarError(""); }
        })
        .catch((cause: unknown) => {
          if (active) setSidebarError(cause instanceof Error ? cause.message : "Không tải được danh sách sinh viên");
        });
    }, sidebarSearch ? 250 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [sub?.examId, sidebarPage, sidebarSearch, activeFilter, refreshKey]);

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

  async function act(kind: "start" | "auto" | "resume" | "retry" | "restore" | "restoreRetry") {
    if (!sub || busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      if (kind === "start") {
        await api.start(sub, false);
      } else if (kind === "auto") {
        if (!flags) return;
        if (flags.WORKFLOW_AUTOMATION_ENABLED) {
          await workflowApi.startProcessingWorkflow(
            sub.id,
            sub.revision,
            `wf:${sub.id}:${sub.revision}`,
          );
        } else {
          await api.start(sub, true);
        }
      } else if (run && (kind === "restore" || kind === "restoreRetry")) await api.restore(run, kind === "restoreRetry");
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
      if (approved) textDraft.clearLocal();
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

  async function openNextAfterFinalize() {
    if (!exam || !sub) return;
    let nextId: string | null = null;
    let nextStatus: string | undefined;
    if (activeFilter !== "all") {
      const res = await workflowApi.listSubmissionsFiltered(exam.id, {
        workflowFilter: activeFilter,
        search: sidebarSearch.trim(),
        afterSubmissionId: sub.id,
        pageSize: 20,
      });
      nextId = res.nextSubmissionId;
      nextStatus = res.data.find((item) => item.id === nextId)?.status;
    } else {
      for (const candidateFilter of ["needs_finalization", "ready_to_grade", "needs_action"]) {
        const res = await workflowApi.listSubmissionsFiltered(exam.id, {
          workflowFilter: candidateFilter,
          search: sidebarSearch.trim(),
          afterSubmissionId: sub.id,
          pageSize: 20,
        });
        if (res.nextSubmissionId && res.nextSubmissionId !== sub.id) {
          nextId = res.nextSubmissionId;
          nextStatus = res.data.find((item) => item.id === nextId)?.status;
          break;
        }
      }
    }
    if (nextId) {
      const nextParams = new URLSearchParams();
      nextParams.set("tab", nextStatus === "OCR_APPROVED" ? "grading" : "ocr");
      if (activeFilter !== "all") nextParams.set("workflowFilter", activeFilter);
      navigate(`/exams/${exam.id}/submissions/${nextId}?${nextParams.toString()}`);
    } else {
      navigate(`/?exam=${encodeURIComponent(exam.id)}`);
    }
  }

  function handleReviewCommitted(res: ReviewAndGradeResponse) {
    setMappingDirty(false);
    setSavedMarkdown(markdown);
    editedRef.current = false;
    textDraft.clearLocal();
    setSub(res.submission);
    setApprovedSnapshot({ ...res.snapshot, markdown });
    setRefreshKey((value) => value + 1);
    if (res.gradingWorkflow) {
      setPendingGradingTab(true);
    }
  }

  return (
    <div className="mx-auto max-w-screen-2xl space-y-4">
      <section className="panel flex flex-wrap items-center justify-between gap-3">
        <div><p className="eyebrow">{exam?.title || "Kỳ thi"}</p><h1>{sub?.studentName || "Bài làm"} <span className="muted text-base font-normal">{sub?.studentId}</span></h1><div className="mt-2"><Status value={currentStatus} /></div></div>
        <div className="flex flex-wrap gap-2">
          {sub && <Link className="btn" to={`/?exam=${sub.examId}`}>Về kỳ thi</Link>}
          {sub && <Link className="btn" to={`/exams/${sub.examId}/upload`}>Tải PDF khác</Link>}
          {workspaceTab === "ocr" && <>
            {!run && (!workflow || workflow.status === "cancelled") && <button className="btn-primary" disabled={busy || !sub || !flags} onClick={() => void act("auto")}>Nhận dạng bài làm</button>}
            <button className="btn" aria-expanded={manualTools} disabled={busy} onClick={() => { if (!mappingDirty || window.confirm("Gán câu có thay đổi chưa lưu. Chuyển công cụ và bỏ thay đổi?")) { setMappingDirty(false); setManualTools(value => !value); } }}>Thao tác thủ công</button>
            {manualTools && !run && <button className="btn" disabled={busy || !sub} onClick={() => void act("start")}>Chạy OCR riêng</button>}
            {workflow?.status === "queued" && <><p role="status" className="self-center text-sm">Đang chờ trong hàng đợi xử lý…</p><button className="btn" disabled={busy} onClick={() => void workflowApi.pauseWorkflow(workflow.id).then(() => setRefreshKey((v) => v + 1))}>Tạm dừng</button><button className="btn" disabled={busy} onClick={() => void workflowApi.cancelWorkflow(workflow.id).then(() => setRefreshKey((v) => v + 1))}>Bỏ khỏi hàng đợi</button></>}
            {workflow?.status === "paused" && <><p role="status" className="self-center text-sm text-amber-800">Hàng đợi đang tạm dừng.</p><button className="btn-primary" disabled={busy} onClick={() => void workflowApi.resumeWorkflow(workflow.id).then(() => setRefreshKey((v) => v + 1))}>Tiếp tục xử lý</button><button className="btn" disabled={busy} onClick={() => void workflowApi.cancelWorkflow(workflow.id).then(() => setRefreshKey((v) => v + 1))}>Bỏ khỏi hàng đợi</button></>}
            {workflow && (workflow.status === "failed" || workflow.status === "unknown_outcome") && <button className="btn-primary" disabled={busy} onClick={() => void workflowApi.retryWorkflow(workflow.id, workflow.status === "unknown_outcome", crypto.randomUUID()).then(() => setRefreshKey((v) => v + 1))}>{workflow.status === "unknown_outcome" ? "Thử lại bước chưa rõ kết quả" : "Thử lại xử lý"}</button>}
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
      <ErrorMessage message={configError || error} />
      {notice && <p role="status" aria-live="polite" className="rounded-lg bg-emerald-50 p-3 text-emerald-800">{notice}</p>}

      <div className="flex flex-wrap items-center justify-between gap-2 lg:hidden">
        <button
          type="button"
          className="btn text-xs"
          aria-expanded={sidebarOpen}
          aria-controls="workspace-student-sidebar"
          onClick={() => setSidebarOpen((cur) => !cur)}
        >
          {sidebarOpen ? "Ẩn danh sách sinh viên" : `Danh sách sinh viên (${sidebarTotal})`}
        </button>
        <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-xs" role="group" aria-label="Chuyển vùng hiển thị trên điện thoại">
          <button
            type="button"
            aria-pressed={mobilePane === "image"}
            className={`rounded px-2.5 py-1 ${mobilePane === "image" ? "bg-slate-900 text-white" : "text-slate-700"}`}
            onClick={() => setMobilePane("image")}
          >
            Ảnh bài thi
          </button>
          <button
            type="button"
            aria-pressed={mobilePane === "work"}
            className={`rounded px-2.5 py-1 ${mobilePane === "work" ? "bg-slate-900 text-white" : "text-slate-700"}`}
            onClick={() => setMobilePane("work")}
          >
            Nội dung & duyệt
          </button>
        </div>
      </div>

      <nav aria-label="Chế độ workspace" className="flex gap-2 border-b border-slate-200">
        <Link className={`rounded-t-lg px-4 py-2 text-sm ${workspaceTab === "ocr" ? "border border-b-white border-slate-200 bg-white font-semibold" : "muted hover:bg-slate-50"}`} aria-current={workspaceTab === "ocr" ? "page" : undefined} to={`${location.pathname}?tab=ocr${activeFilter !== "all" ? `&workflowFilter=${encodeURIComponent(activeFilter)}` : ""}`}>OCR và mapping</Link>
        <Link className={`rounded-t-lg px-4 py-2 text-sm ${workspaceTab === "grading" ? "border border-b-white border-slate-200 bg-white font-semibold" : "muted hover:bg-slate-50"}`} aria-current={workspaceTab === "grading" ? "page" : undefined} to={`${location.pathname}?tab=grading${activeFilter !== "all" ? `&workflowFilter=${encodeURIComponent(activeFilter)}` : ""}`}>Chấm bài</Link>
      </nav>

      {workspaceTab === "grading" && mappingDirty && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Phân đoạn có thay đổi chưa được lưu. Hãy quay lại và lưu trước khi chấm.</p>}

      <div className="grid min-h-[72vh] gap-4 lg:grid-cols-[230px_minmax(0,1fr)_minmax(0,1fr)]">
        <aside id="workspace-student-sidebar" className={`panel min-h-0 space-y-3 ${sidebarOpen ? "block" : "hidden"} lg:block`}>
          <h2>Sinh viên</h2>
          <p className="muted text-xs">{sidebarTotal} bài trong {activeFilter !== "all" ? "nhóm đang lọc" : "kỳ thi"}</p>
          <label className="field text-xs">Tìm sinh viên trong kỳ thi<input value={sidebarSearch} onChange={(event) => { setSidebarSearch(event.target.value); setSidebarPage(1); }} /></label>
          {sidebarError && <p role="alert" className="text-xs text-red-800">{sidebarError}</p>}
          <nav aria-label="Chọn sinh viên" className="max-h-[65vh] space-y-2 overflow-y-auto">
            {submissions.map((item) => <Link key={item.id} to={`/exams/${item.examId}/submissions/${item.id}${activeFilter !== "all" ? `?workflowFilter=${encodeURIComponent(activeFilter)}` : ""}`} className={`block rounded-lg border p-3 text-sm ${item.id === sub?.id ? "border-blue-500 bg-blue-50" : "hover:bg-slate-50"}`}>
              <strong className="block truncate">{item.studentName || item.studentId}</strong><span className="muted">{item.studentId}</span><span className="mt-2 block"><Status value={item.status} /></span>
            </Link>)}
          </nav>
          {sidebarTotal > 100 && <div className="flex items-center justify-between gap-1 text-xs"><button className="btn" disabled={sidebarPage <= 1} onClick={() => setSidebarPage((value) => value - 1)}>Trước</button><span>{sidebarPage} / {Math.ceil(sidebarTotal / 100)}</span><button className="btn" disabled={sidebarPage * 100 >= sidebarTotal} onClick={() => setSidebarPage((value) => value + 1)}>Sau</button></div>}
        </aside>

        <section id="student-image-viewer" className={`panel min-h-0 flex-col gap-3 ${mobilePane === "image" ? "flex" : "hidden"} lg:flex`}>
          <div className="flex flex-wrap items-center justify-between gap-2"><h2>Ảnh bài thi</h2>{sub?.originalPdf && <a className="text-sm text-blue-700 underline" href={sub.originalPdf.downloadUrl} target="_blank" rel="noreferrer">Mở PDF gốc</a>}</div>
          {!!sub?.pages.length && <div className="flex flex-wrap items-center gap-2">
            <button className="btn" disabled={page === 0} onClick={() => setPage((value) => value - 1)}>Trang trước</button><span className="text-sm">{page + 1} / {sub.pages.length}</span><button className="btn" disabled={page >= sub.pages.length - 1} onClick={() => setPage((value) => value + 1)}>Trang sau</button><span className="ml-auto" /><button className="btn" aria-label="Thu nhỏ" onClick={() => setZoom((value) => Math.max(60, value - 20))}>−</button><span className="text-xs">{zoom}%</span><button className="btn" aria-label="Phóng to" onClick={() => setZoom((value) => Math.min(200, value + 20))}>+</button>
          </div>}
          <div className="min-h-[420px] flex-1 overflow-auto rounded-lg bg-slate-100 p-3 text-center">
            {selectedPage ? <img src={selectedPage.imageUrl} alt={`Trang ${page + 1} bài làm ${sub?.studentId}`} className="mx-auto h-auto" style={{ width: `${zoom}%`, maxWidth: "none" }} /> : <p className="mt-16 muted">Chưa có ảnh bài thi.</p>}
          </div>
          {!!run?.images.length && <div className="flex flex-wrap gap-2">{run.images.map((image) => <span key={image.index} className="rounded bg-slate-50 px-2 py-1 text-xs">Trang {image.index}: {image.status === "succeeded" ? "xong" : image.status}</span>)}</div>}
        </section>

        {workspaceTab === "ocr" ? <section className={`panel min-h-0 flex-col gap-3 ${mobilePane === "work" ? "flex" : "hidden"} lg:flex`}>
          <div className="flex flex-wrap items-center justify-between gap-2"><div><h2>Văn bản đã hiệu chỉnh</h2><p className="muted text-xs">Có thể sửa nội dung và Markdown trước khi lưu.</p></div>{run?.restoration.result && <button className="btn" onClick={() => setPreview((value) => !value)}>{preview ? "Sửa Markdown" : "Xem trước"}</button>}</div>
          {run?.job.errorCode && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{run.job.errorCode}</p>}
          {!!run?.restoration.result?.warnings.length && <div className="flex flex-wrap gap-1">{run.restoration.result.warnings.map((warning) => <span key={warning} className="rounded bg-amber-100 px-2 py-1 text-xs text-amber-900">{warning}</span>)}</div>}
          {run?.restoration.result ? <>
            <RestorationReviewPanel
              items={run.restoration.result.review ?? []}
              pageNumbers={reviewPageNumbers}
              onOpenPage={openReviewPage}
            />
            {preview ? <div className="min-h-[420px] flex-1 overflow-auto rounded-lg border p-4"><MarkdownPreview markdown={markdown} /></div> : <textarea aria-label="Văn bản đã hiệu chỉnh" className="min-h-[420px] flex-1 resize-y rounded-lg border border-slate-300 p-3 font-mono text-sm leading-6" value={markdown} disabled={!textDraftLoaded || busy} onChange={(event) => {
              const value = { markdown: event.target.value, runId: run.id };
              editedRef.current = true;
              draftRef.current = value;
              setMarkdown(value.markdown);
              textDraft.schedule(value);
            }} />}
            {textDraft.status && <p role="status" className="text-sm text-slate-600">{textDraft.status === "Đã tự lưu" ? "Đã tự lưu văn bản" : textDraft.status}</p>}
            <DraftConflictBanner
              hasConflict={Boolean(textDraft.conflict)}
              hasUnsynced={textDraft.hasUnsynced}
              localPreview={textDraft.conflict?.localData.markdown}
              remotePreview={textDraft.conflict?.remoteData?.markdown}
              busy={busy}
              onKeepLocal={() => { void textDraft.resolveConflict("keep_local"); }}
              onUseRemote={() => {
                void textDraft.resolveConflict("use_remote").then((remote) => {
                  if (remote?.markdown !== undefined) {
                    editedRef.current = false;
                    setMarkdown(remote.markdown);
                  }
                });
              }}
              onClearLocal={() => textDraft.clearLocal()}
            />
            <div className="flex flex-wrap items-center justify-between gap-2"><span className="muted text-xs">{dirty ? "Có thay đổi chưa lưu" : run.review?.approved ? "Văn bản đã duyệt" : "Bản khôi phục cần được đối chiếu với ảnh"}</span><div className="flex gap-2"><button className="btn" disabled={busy || !dirty} onClick={() => void save(false)}>Lưu nháp</button>{showManual && <button className="btn-primary" disabled={busy || !markdown.trim() || (!dirty && !!run.review?.approved)} onClick={() => void save(true)}>Duyệt văn bản</button>}</div></div>
          </> : <div className="min-h-[420px] flex-1 rounded-lg border border-dashed p-5 text-sm muted">{!run ? "Bấm Nhận dạng bài làm để tự nhận dạng và hiệu chỉnh các trang." : run.captureStatus !== "complete" ? "Kết quả văn bản xuất hiện sau khi OCR hoàn tất và bước hiệu chỉnh hoàn tất." : run.restoration.status === "running" ? "Đang hiệu chỉnh văn bản…" : "Chọn Hiệu chỉnh văn bản để tạo bản có thể sửa."}</div>}
        </section> : <div className={`${mobilePane === "work" ? "block" : "hidden"} lg:block`}>{exam && sub ? <GradingPanel
          exam={exam}
          submission={sub}
          snapshot={approvedSnapshot}
          answerSets={answerSets}
          approved={sub.status === "OCR_APPROVED" && !sub.hasUnpublishedChanges && !mappingDirty}
          onDirtyChange={setGradeDirty}
          onFinalizedNavigateNext={openNextAfterFinalize}
        /> : <section className="panel"><p className="muted">Đang tải dữ liệu bài làm…</p></section>}</div>}
      </div>
      {workspaceTab === "ocr" && !showManual && flags?.WORKFLOW_AUTOMATION_ENABLED && exam && sub && run?.restoration.status === "complete" && exam.rubricRevision && (
        <SubmissionReviewPanel
          exam={exam}
          submission={sub}
          run={run}
          markdown={markdown}
          disabled={busy || Boolean(textDraft.conflict) || !textDraftLoaded}
          answerSets={answerSets}
          snapshot={approvedSnapshot}
          proposalEnabled={Boolean(flags?.WORKFLOW_MAPPING_PROPOSAL_ENABLED)}
          onDirtyChange={setMappingDirty}
          onSubmittingChange={setBusy}
          onCommitted={handleReviewCommitted}
          onOpenPage={openReviewPage}
        />
      )}
      {exam && sub && run?.restoration.status === "complete" && !exam.rubricRevision && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Đã có văn bản duyệt nhưng kỳ thi chưa có rubric revision. Hãy về kỳ thi để tạo và duyệt rubric trước khi gán câu và chấm.</p>}
      {showManual && workspaceTab === "ocr" && exam && sub && approvedSnapshot && answerSets && <div><AnswerMappingPanel
        exam={exam}
        submission={sub}
        snapshot={approvedSnapshot}
        answerSets={answerSets}
        approved={sub.status === "OCR_APPROVED" && !sub.hasUnpublishedChanges}
        proposalEnabled={Boolean(flags?.WORKFLOW_MAPPING_PROPOSAL_ENABLED)}
        saving={busy}
        onSave={saveAnswerMapping}
        onDirtyChange={setMappingDirty}
        onOpenPage={openReviewPage}
      /></div>}
    </div>
  );
}
