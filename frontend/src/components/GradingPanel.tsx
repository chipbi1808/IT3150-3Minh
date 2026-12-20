import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/examApi";
import { workflowApi } from "../api/workflows";
import { describeGradingWorkflowState } from "../utils/workflowMessages";
import { ErrorMessage, Status } from "./Feedback";
import GradeReviewEditor from "./GradeReviewEditor";
import type {
  AnswerSetList,
  Exam,
  EvidenceDetail,
  GradingQuestionRun,
  GradingRun,
  GradingWorkflow,
  RetrievalRun,
  Snapshot,
  Submission,
} from "../types/web";

interface Props {
  exam: Exam;
  submission: Submission;
  snapshot: Snapshot | null;
  answerSets: AnswerSetList | null;
  approved: boolean;
  onDirtyChange?: (dirty: boolean) => void;
  onFinalizedNavigateNext?: () => Promise<void> | void;
}

const TERMINAL_RETRIEVAL = new Set(["completed", "noAnswer", "noEvidence", "failed", "interrupted"]);
const RETRYABLE_QUESTION = new Set(["pending", "error", "unknown_outcome"]);

function errorCode(error: unknown) {
  return error instanceof Error ? error.message : "Không thực hiện được thao tác";
}

function wait(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function locatorLabel(evidence: EvidenceDetail) {
  return evidence.locator.kind === "pdfPage"
    ? `Trang ${evidence.locator.page}${evidence.locator.section ? ` · ${evidence.locator.section}` : ""}`
    : evidence.locator.section || "Vị trí trong tài liệu";
}

function EvidenceCitation({ id }: { id: string }) {
  const [expanded, setExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [evidence, setEvidence] = useState<EvidenceDetail | null>(null);
  const [error, setError] = useState("");

  async function toggle() {
    const next = !expanded;
    setExpanded(next);
    if (!next || evidence || loading) return;
    setLoading(true);
    setError("");
    try {
      setEvidence(await api.evidence(id));
    } catch (cause) {
      setError(errorCode(cause));
    } finally {
      setLoading(false);
    }
  }

  const sourceHref = evidence?.sourceUrl
    ? `${evidence.sourceUrl}${evidence.locator.kind === "pdfPage" && evidence.locator.page ? `#page=${evidence.locator.page}` : ""}`
    : null;

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
      <button className="text-left font-medium text-blue-800 underline" onClick={() => void toggle()} aria-expanded={expanded}>
        {expanded ? "Ẩn dẫn chứng" : "Mở dẫn chứng"}
      </button>
      {expanded && <div className="mt-2 space-y-2">
        {loading && <p role="status" className="muted">Đang kiểm tra nguồn và phiên bản…</p>}
        {error && <p role="alert" className="text-red-800">{error}</p>}
        {evidence && <>
          <p><strong>{evidence.sourceName}</strong> · {locatorLabel(evidence)}</p>
          <p className="break-all text-xs text-slate-600">SHA-256: {evidence.sourceHash}</p>
          {evidence.available && evidence.quote
            ? <blockquote className="whitespace-pre-wrap border-l-2 border-blue-300 pl-3 text-slate-800">{evidence.quote}</blockquote>
            : <p role="status" className="rounded bg-amber-50 p-2 text-amber-900">Nguồn không còn khả dụng ({evidence.unavailableReason || "EVIDENCE_SOURCE_UNAVAILABLE"}); không hiển thị nội dung trích dẫn.</p>}
          {sourceHref && evidence.available && <a className="inline-block text-blue-800 underline" href={sourceHref} target="_blank" rel="noreferrer">Mở đúng tài liệu nguồn</a>}
        </>}
      </div>}
    </div>
  );
}

function QuestionResult({
  question,
  questionRun,
  submissionId,
}: {
  question: Exam["questions"][number];
  questionRun: GradingQuestionRun | undefined;
  submissionId: string;
}) {
  if (!questionRun) return <div className="rounded-lg border p-4"><h3>Câu {question.number}</h3><Status value="pending" /></div>;
  const result = questionRun.result;
  return (
    <article className="space-y-3 rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">Câu {question.number}</h3>
        <Status value={questionRun.status} />
      </div>
      <p className="whitespace-pre-wrap text-sm text-slate-700">{question.prompt}</p>
      {questionRun.errorCode && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{questionRun.errorCode}</p>}
      {!!questionRun.attempts.length && <p className="muted text-xs">Số lần gọi đã ghi nhận: {questionRun.attempts.length}</p>}
      {result && <>
        <p className="text-lg font-semibold">{result.totalScore ?? "—"} / {result.maxScore}</p>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead><tr className="border-b"><th className="py-2 pr-3">Tiêu chí</th><th className="py-2 pr-3">Điểm</th><th className="py-2">Nhận xét</th></tr></thead>
            <tbody>{result.criteria.map((criterion) => <tr key={criterion.criterionId} className="border-b align-top">
              <td className="py-2 pr-3 font-mono text-xs">{criterion.criterionId}</td>
              <td className="whitespace-nowrap py-2 pr-3">{criterion.score} / {criterion.maxScore}</td>
              <td className="py-2">{criterion.comment || "—"}
                {!!criterion.answerQuotes.length && <div className="mt-2 space-y-1">
                  {criterion.answerQuotes.map((quote, index) => <div key={`${index}-${quote}`} className="rounded bg-blue-50 p-2 text-xs text-blue-950">
                    <span className="font-medium">Trích từ bài làm:</span> <span className="whitespace-pre-wrap">“{quote}”</span>
                    <button className="ml-2 text-blue-800 underline" onClick={() => document.getElementById("student-image-viewer")?.scrollIntoView({ behavior: "smooth", block: "center" })}>Về ảnh bài làm</button>
                  </div>)}
                </div>}
                {!!criterion.evidenceIds.length && <div className="mt-2 space-y-2">{criterion.evidenceIds.map((id) => <EvidenceCitation key={`${submissionId}-${id}`} id={id} />)}</div>}
              </td>
            </tr>)}</tbody>
          </table>
        </div>
        {result.feedback && <p className="whitespace-pre-wrap text-sm">{result.feedback}</p>}
        {!!result.issues.length && <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950"><strong>Cần xem xét</strong><ul className="mt-1 list-disc pl-5">{result.issues.map((issue, index) => <li key={`${index}-${issue}`}>{issue}</li>)}</ul></div>}
      </>}
    </article>
  );
}

export default function GradingPanel({ exam, submission, snapshot, answerSets, approved, onDirtyChange, onFinalizedNavigateNext }: Props) {
  const [run, setRun] = useState<GradingRun | null>(null);
  const [history, setHistory] = useState<GradingRun[]>([]);
  const [gradingWorkflow, setGradingWorkflow] = useState<GradingWorkflow | null>(null);
  const [pinnedExam, setPinnedExam] = useState<Exam | null>(null);
  const [reviewDirty, setReviewDirty] = useState(false);
  const [retrievals, setRetrievals] = useState<Record<string, RetrievalRun>>({});
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [historyLoading, setHistoryLoading] = useState(true);
  const [pollEpoch, setPollEpoch] = useState(0);
  const mounted = useRef(false);

  const answerSet = answerSets?.data.find((item) => item.id === answerSets.currentRevisionId) ?? null;
  const mappingReady = Boolean(
    answerSet && answerSet.documentSnapshotId === snapshot?.id &&
    answerSet.rubricRevisionId === exam.rubricRevision &&
    answerSet.questions.length === exam.questions.length &&
    exam.questions.every((question) => answerSet.questions.some((item) => item.questionId === question.id)),
  ) || Boolean(
    !answerSet && answerSets?.legacyWholeDocument && exam.questions.length === 1 &&
    answerSets.legacyWholeDocument.questionId === exam.questions[0]?.id,
  );
  const noRag = exam.gradingMode === "rubric_only";
  const ready = approved && Boolean(snapshot?.id) && Boolean(exam.rubricRevision) && mappingReady &&
    (noRag || Boolean(exam.retrievalReady && exam.currentKnowledgeSnapshotId));
  const mappingLoading = approved && Boolean(exam.rubricRevision && submission.currentDocumentSnapshotId) && !snapshot && !answerSets;
  const questionById = useMemo(() => new Map((pinnedExam ?? exam).questions.map((question) => [question.id, question])), [exam, pinnedExam]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    let active = true;
    setHistoryLoading(true);
    setRun(null);
    setRetrievals({});
    setError("");
    Promise.all([
      api.gradingHistory(submission.id),
      workflowApi.submissionGradingWorkflows(submission.id).catch(() => ({ data: [], latest: null })),
    ])
      .then(async ([historyRes, wfRes]) => {
        if (!active) return;
        let runs = historyRes.data;
        if (wfRes.latest?.gradingRunId && !runs.some((item) => item.id === wfRes.latest?.gradingRunId)) {
          const refreshed = await api.gradingHistory(submission.id);
          if (!active) return;
          runs = refreshed.data;
        }
        const latest = [...runs].sort((left, right) => right.createdAt.localeCompare(left.createdAt))[0] ?? null;
        setHistory(runs);
        setRun(latest);
        setGradingWorkflow(wfRes.latest);
      })
      .catch((cause: unknown) => { if (active) setError(errorCode(cause)); })
      .finally(() => { if (active) setHistoryLoading(false); });
    return () => { active = false; };
  }, [submission.id, submission.revision]);

  useEffect(() => {
    if (!gradingWorkflow || (gradingWorkflow.status !== "queued" && gradingWorkflow.status !== "running")) return;
    let active = true;
    const timer = window.setTimeout(() => {
      workflowApi
        .getGradingWorkflow(gradingWorkflow.id)
        .then(async (updated) => {
          if (!active) return;
          if (updated.status !== "queued" && updated.status !== "running") {
            const historyRes = await api.gradingHistory(submission.id);
            if (!active) return;
            const latest = [...historyRes.data].sort((left, right) => right.createdAt.localeCompare(left.createdAt))[0] ?? null;
            setHistory(historyRes.data);
            setRun(latest);
          }
          setGradingWorkflow(updated);
        })
        .catch(() => {
          /* retry next poll cycle */
        });
    }, 900);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [gradingWorkflow, submission.id]);

  useEffect(() => {
    let active = true;
    if (run?.id) api.gradingRun(submission.id, run.id)
      .then((value) => { if (active) setRun(value); })
      .catch((cause: unknown) => { if (active) setError(errorCode(cause)); });
    return () => { active = false; };
  }, [
    submission.id, run?.id,
    submission.revision,
    submission.currentDocumentSnapshotId,
    answerSets?.currentRevisionId,
    submission.currentAnswerSetRevisionId,
    exam.rubricRevision,
    exam.rubricRevisionHash,
    exam.currentKnowledgeSnapshotId,
    exam.currentKnowledgeManifestHash,
    exam.gradingMode,
    exam.gradingModeRevision,
  ]);

  useEffect(() => {
    let active = true;
    setPinnedExam(null);
    if (run) api.rubricRevision(exam.id, run.rubricRevisionId).then((rubric) => {
      if (active) setPinnedExam({ ...exam, questions: rubric.questions.map((question) => ({
        ...question, maxScore: Number(question.maxScore),
        criteria: question.criteria.map((criterion) => ({ ...criterion, maxScore: Number(criterion.maxScore) })),
      })) });
    }).catch((cause: unknown) => { if (active) setError(errorCode(cause)); });
    return () => { active = false; };
    // Only the pinned revision changes these historical question definitions.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [exam.id, run?.rubricRevisionId]);

  function canDiscardReview() {
    return !reviewDirty || window.confirm("Review có thay đổi chưa lưu. Bỏ thay đổi để tiếp tục?");
  }

  const dirtyChanged = useCallback((value: boolean) => {
    setReviewDirty(value);
    onDirtyChange?.(value);
  }, [onDirtyChange]);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const runId = run?.id;
    const runStatus = run?.job.status;
    async function poll() {
      if (!runId || runStatus !== "running") return;
      try {
        const fresh = await api.gradingRun(submission.id, runId);
        if (!active) return;
        setRun(fresh);
        if (fresh.job.status === "running") timer = window.setTimeout(() => void poll(), 1200);
      } catch (cause) {
        if (active) {
          setError(errorCode(cause));
          timer = window.setTimeout(() => void poll(), 2500);
        }
      }
    }
    void poll();
    return () => { active = false; if (timer !== undefined) window.clearTimeout(timer); };
  }, [submission.id, run?.id, run?.job.status, pollEpoch]);

  async function waitForRetrieval(retrievalId: string) {
    for (let attempt = 0; attempt < 250; attempt += 1) {
      if (!mounted.current) throw new Error("WORKSPACE_CLOSED");
      const value = await api.retrieval(submission.id, retrievalId);
      if (!mounted.current) throw new Error("WORKSPACE_CLOSED");
      setRetrievals((current) => ({ ...current, [value.questionId]: value }));
      if (TERMINAL_RETRIEVAL.has(value.status) && value.job.status !== "running") return value;
      await wait(1200);
    }
    throw new Error("RETRIEVAL_STILL_RUNNING");
  }

  async function startGrading() {
    if (!ready || busy || !snapshot) return;
    if (!canDiscardReview()) return;
    setBusy(true);
    setError("");
    setProgress("Đang chuẩn bị retrieval theo từng câu…");
    setRetrievals({});
    try {
      const completed: { questionId: string; retrievalId: string }[] = [];
      for (let index = 0; !noRag && index < exam.questions.length; index += 1) {
        const question = exam.questions[index];
        setProgress(`Đang tìm dẫn chứng · câu ${question.number} (${index + 1}/${exam.questions.length})`);
        const started = await api.startRetrieval(
          submission,
          answerSet?.id ?? null,
          exam.currentKnowledgeSnapshotId!,
          question.id,
          `grading-demo:${submission.id}:${submission.revision}:${crypto.randomUUID()}:${question.id}`,
        );
        const retrieval = await waitForRetrieval(started.retrievalId);
        if (retrieval.status === "failed" || retrieval.status === "interrupted") {
          throw new Error(retrieval.job.errorCode || `RETRIEVAL_${retrieval.status.toUpperCase()}`);
        }
        completed.push({ questionId: question.id, retrievalId: started.retrievalId });
      }
      setProgress(noRag ? "Đang chấm theo rubric đã duyệt…" : "Đã khóa retrieval. Đang tạo grading run…");
      const started = await api.startGrading(
        submission,
        answerSet?.id ?? null,
        noRag ? null : exam.currentKnowledgeSnapshotId!,
        completed,
        `grading-demo:${submission.id}:${submission.revision}:${crypto.randomUUID()}:grading`,
      );
      const firstRead = await api.gradingRun(submission.id, started.gradingRunId);
      setRun(firstRead);
      setHistory((current) => [firstRead, ...current.filter((item) => item.id !== firstRead.id)]);
      setPollEpoch((value) => value + 1);
      setProgress("");
    } catch (cause) {
      if (errorCode(cause) !== "WORKSPACE_CLOSED") setError(errorCode(cause));
      setProgress("");
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  async function retry(questionRun: GradingQuestionRun) {
    if (!run || busy || run.isStale || !RETRYABLE_QUESTION.has(questionRun.status)) return;
    if (!canDiscardReview()) return;
    setBusy(true);
    setError("");
    setProgress(`Đang gửi retry chủ động · câu ${questionById.get(questionRun.questionId)?.number ?? "?"}…`);
    try {
      await api.retryGrading(
        submission,
        run.id,
        [questionRun.questionId],
        `grading-demo:${run.id}:${questionRun.questionId}:${crypto.randomUUID()}:retry`,
      );
      setRun({ ...run, status: "running", job: { ...run.job, status: "running", errorCode: null }, questions: run.questions.map((item) => item.questionId === questionRun.questionId ? { ...item, status: "pending", errorCode: null } : item) });
      setPollEpoch((value) => value + 1);
    } catch (cause) {
      setError(errorCode(cause));
    } finally {
      setProgress("");
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-4" aria-labelledby="grading-panel-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><p className="eyebrow">Grading demo</p><h2 id="grading-panel-title">Đề xuất chấm theo rubric</h2><p className="muted mt-1 text-sm">Mỗi điểm là đề xuất cần giảng viên duyệt. {noRag ? "Chấm trực tiếp theo rubric và đáp án đã duyệt, không cần tài liệu RAG." : "Citation khóa theo đúng phiên bản tài liệu đã lập chỉ mục."}</p></div>
        {run && !run.isStale ? <details><summary className="btn cursor-pointer">Thao tác chấm khác</summary>
        <button className="btn-primary" disabled={!ready || busy || run?.job.status === "running"} onClick={() => void startGrading()}>
          {busy ? "Đang xử lý…" : "Chạy grading"}
        </button>
        </details> : <>
        <button className="btn-primary" disabled={!ready || busy || run?.job.status === "running"} onClick={() => void startGrading()}>
          {busy ? "Đang xử lý…" : "Chạy grading"}
        </button>
        </>}

      </div>
      <ErrorMessage message={error} />
      {gradingWorkflow && (gradingWorkflow.status === "queued" || gradingWorkflow.status === "running") && (
        <p role="status" className="rounded-lg bg-blue-50 p-3 text-sm text-blue-950">
          Đang chấm bài trên server (retrieval và grading); đóng tab không làm mất tiến độ.
        </p>
      )}
      {gradingWorkflow && gradingWorkflow.status === "stale" && (!run || gradingWorkflow.gradingRunId === run.id) && (() => {
        const msg = describeGradingWorkflowState("stale", gradingWorkflow.errorCode);
        return (
          <div role="alert" className="space-y-1 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <p className="font-medium">{msg.summary}</p>
            {msg.action && <p className="text-xs">{msg.action}</p>}
            {msg.technicalDetails && (
              <details className="text-xs">
                <summary className="cursor-pointer underline">Chi tiết kỹ thuật</summary>
                <code className="font-mono">{msg.technicalDetails}</code>
              </details>
            )}
          </div>
        );
      })()}
      {gradingWorkflow && (gradingWorkflow.status === "approved_grading_failed" || gradingWorkflow.status === "approved_grading_unknown") && (() => {
        const msg = describeGradingWorkflowState(gradingWorkflow.status, gradingWorkflow.errorCode);
        return (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <div className="space-y-1">
              <p className="font-medium">{msg.summary}</p>
              {msg.action && <p className="text-xs">{msg.action}</p>}
              {msg.technicalDetails && (
                <details className="text-xs">
                  <summary className="cursor-pointer underline">Chi tiết kỹ thuật</summary>
                  <code className="font-mono">{msg.technicalDetails}</code>
                </details>
              )}
            </div>
            <button
              type="button"
              className="btn text-xs"
              disabled={busy}
              onClick={() => {
                void workflowApi.retryGradingWorkflow(gradingWorkflow.id, crypto.randomUUID()).then(setGradingWorkflow);
              }}
            >
              Thử lại bước chấm
            </button>
          </div>
        );
      })()}
      {history.length > 1 && <details><summary className="cursor-pointer">Chi tiết lượt chấm</summary><label className="block text-sm">Lịch sử grading run<select className="mt-1 w-full rounded border p-2" aria-label="Lịch sử grading run" value={run?.id ?? ""} disabled={busy} onChange={(event) => {
        if (canDiscardReview()) setRun(history.find((item) => item.id === event.target.value) ?? null);
      }}>{[...history].sort((left, right) => right.createdAt.localeCompare(left.createdAt)).map((item) => <option key={item.id} value={item.id}>{new Date(item.createdAt).toLocaleString()} · {item.status} · {item.id.slice(0, 8)}</option>)}</select></label></details>}
      {progress && <p role="status" className="rounded-lg bg-blue-50 p-3 text-sm text-blue-950">{progress}</p>}
      {!approved && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Hãy duyệt bản OCR hiện tại trước khi chấm.</p>}
      {approved && !exam.rubricRevision && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Kỳ thi chưa có rubric revision hợp lệ.</p>}
      {mappingLoading && <p role="status" className="muted">Đang tải approved snapshot và mapping…</p>}
      {approved && exam.rubricRevision && !mappingLoading && !mappingReady && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Hãy lưu mapping AnswerSet cho tất cả câu hỏi trước khi chấm.</p>}
      {!noRag && approved && mappingReady && !exam.retrievalReady && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Knowledge snapshot chưa sẵn sàng. Hãy lập chỉ mục tài liệu tham khảo ở trang kỳ thi.</p>}
      {!noRag && exam.currentKnowledgeSnapshotId && <p className="muted break-all text-xs">Knowledge snapshot: {exam.currentKnowledgeSnapshotId} · manifest {exam.currentKnowledgeManifestHash || "—"}</p>}
      {Object.values(retrievals).length > 0 && <div className="flex flex-wrap gap-2">{exam.questions.filter((question) => retrievals[question.id]).map((question) => <span key={question.id} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-1 text-xs">Câu {question.number}: <Status value={retrievals[question.id].status} /></span>)}</div>}
      {historyLoading ? <p role="status" className="muted">Đang đọc lịch sử grading…</p> : !run ? <p className="muted text-sm">Chưa có grading run cho bài làm này.</p> : <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-50 p-3 text-sm">
          <Status value={run.status} />
          <span>{run.questions.filter((item) => ["complete", "needs_review", "noAnswer"].includes(item.status)).length}/{run.questions.length} câu đã có kết quả</span>
          {run.isStale && <strong role="alert" className="text-amber-900">Run cũ: tài liệu, mapping, rubric hoặc nguồn tham khảo đã thay đổi. Không dùng làm điểm hiện hành.</strong>}
          <span className="ml-auto break-all font-mono text-xs">{run.id}</span>
        </div>
        <details className="rounded-lg border border-slate-200 p-3 text-xs">
          <summary className="cursor-pointer font-medium">Đầu vào đã khóa cho run</summary>
          <dl className="mt-2 grid gap-1 break-all text-slate-700">
            <div><dt className="inline font-semibold">Approved document: </dt><dd className="inline">{run.documentSnapshotId} · SHA-256 {run.documentContentHash}</dd></div>
            <div><dt className="inline font-semibold">AnswerSet: </dt><dd className="inline">{run.answerSetRevisionId || "legacy whole-document mapping"}</dd></div>
            <div><dt className="inline font-semibold">Rubric: </dt><dd className="inline">{run.rubricRevisionId} · SHA-256 {run.rubricRevisionHash}</dd></div>
            <div><dt className="inline font-semibold">Chế độ: </dt><dd className="inline">{run.gradingMode === "rubric_only" ? "Không RAG" : "Có RAG"}</dd></div>
            {run.knowledgeSnapshotId && <div><dt className="inline font-semibold">Knowledge: </dt><dd className="inline">{run.knowledgeSnapshotId} · manifest {run.knowledgeManifestHash}</dd></div>}
          </dl>
        </details>
        {run.job.errorCode && <p role="alert" className="rounded bg-amber-50 p-2 text-sm text-amber-900">{run.job.errorCode}</p>}
        {run.questions.map((questionRun) => {
          const question = questionById.get(questionRun.questionId);
          if (!question) return null;
          return <div key={questionRun.questionId} className="space-y-2">
            <QuestionResult question={question} questionRun={questionRun} submissionId={submission.id} />
            {!run.isStale && run.job.status !== "running" && RETRYABLE_QUESTION.has(questionRun.status) && <button className="btn" disabled={busy} onClick={() => void retry(questionRun)}>Retry câu {question.number}</button>}
          </div>;
        })}
        {run.job.status !== "running" && pinnedExam && <GradeReviewEditor key={`${run.id}:${run.resultFingerprint}`} exam={pinnedExam} submission={submission} run={run} onDirtyChange={dirtyChanged} onFinalizedNavigateNext={onFinalizedNavigateNext} />}
      </div>}
    </section>
  );
}
