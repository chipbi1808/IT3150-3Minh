import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/examApi";
import { scoreText, scoreUnits } from "../api/gradeReview";
import type { Exam, GradeFinalization, GradeReview, GradeReviewInput, GradingRun, Submission } from "../types/web";

interface Props {
  exam: Exam;
  submission: Submission;
  run: GradingRun;
  onDirtyChange?: (dirty: boolean) => void;
  onFinalizedNavigateNext?: () => Promise<void> | void;
}

interface CriterionDraft { score: string; rationale: string }
interface IssueDraft { resolved: boolean; rationale: string }
type Draft = Record<string, CriterionDraft>;
type IssueDrafts = Record<string, IssueDraft>;

function criterionKey(questionId: string, criterionId: string) { return `${questionId}:${criterionId}`; }
function issueKey(questionId: string, issueIndex: number) { return `${questionId}:${issueIndex}`; }
function failure(error: unknown) { return error instanceof Error ? error.message : "Không thực hiện được thao tác"; }

function draftFrom(run: GradingRun, questions: Exam["questions"], review: GradeReview | null) {
  const draft: Draft = {};
  const saved = new Map(review?.questions.map((question) => [question.questionId, question]) ?? []);
  const resultRows = new Map(run.questions.map((question) => [question.questionId, question.result?.criteria ?? []]));
  for (const question of questions) {
    const reviewRows = new Map(saved.get(question.id)?.criteria.map((criterion) => [criterion.criterionId, criterion]) ?? []);
    const aiRows = new Map((resultRows.get(question.id) ?? []).map((criterion) => [criterion.criterionId, criterion]));
    for (const criterion of question.criteria ?? []) {
      const reviewed = reviewRows.get(criterion.id);
      const proposed = aiRows.get(criterion.id);
      draft[criterionKey(question.id, criterion.id)] = {
        score: reviewed?.finalScore ?? proposed?.score ?? "",
        rationale: reviewed?.rationale ?? "",
      };
    }
  }
  return draft;
}

function issuesFrom(run: GradingRun, review: GradeReview | null) {
  const draft: IssueDrafts = {};
  const saved = new Map(review?.issues.map((issue) => [issueKey(issue.questionId, issue.issueIndex), issue]) ?? []);
  for (const question of run.questions) {
    for (const [index] of (question.result?.issues ?? []).entries()) {
      const existing = saved.get(issueKey(question.questionId, index));
      draft[issueKey(question.questionId, index)] = { resolved: existing?.resolved ?? false, rationale: existing?.rationale ?? "" };
    }
  }
  return draft;
}

export default function GradeReviewEditor({ exam, submission, run, onDirtyChange, onFinalizedNavigateNext }: Props) {
  const [reviews, setReviews] = useState<GradeReview[]>([]);
  const [finalizations, setFinalizations] = useState<GradeFinalization[]>([]);
  const [draft, setDraft] = useState<Draft>({});
  const [issueDrafts, setIssueDrafts] = useState<IssueDrafts>({});
  const [baseline, setBaseline] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pendingSaveRefresh, setPendingSaveRefresh] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // The parent keys this editor by immutable run output, so a freshness-only
  // refresh must not replace an unsaved teacher draft.
  const commitLock = useRef(false);
  const saveIntent = useRef<{ payload: string; key: string } | null>(null);
  const pendingReview = useRef<{ draft: string; reviewId: string; revisionNumber: number } | null>(null);
  const finalizedDraft = useRef<{ draft: string; reviewId: string; revisionNumber: number } | null>(null);
  const knownReviewRevision = useRef(0);
  const initial = useRef({ run, questions: exam.questions });

  const latestReview = reviews[0] ?? null;
  const hasCurrentReview = Boolean(latestReview && !latestReview.isStale && latestReview.runOutputFingerprint === run.resultFingerprint);
  const currentDraft = useMemo(() => JSON.stringify({ draft, issueDrafts }), [draft, issueDrafts]);
  const dirty = Boolean(baseline) && baseline !== currentDraft;
  const readyToSave = !loading && !busy && !run.isStale && run.job.status !== "running" && Boolean(run.resultFingerprint);
  const validation = useMemo(() => {
    const errors: string[] = [];
    let total = 0n;
    let complete = true;
    for (const question of exam.questions) {
      const aiRows = run.questions.find((item) => item.questionId === question.id)?.result?.criteria ?? [];
      for (const criterion of question.criteria ?? []) {
        const value = draft[criterionKey(question.id, criterion.id)];
        const units = scoreUnits(value?.score.trim() ?? "");
        const max = scoreUnits(String(criterion.maxScore));
        if (units === null) {
          complete = false;
          if (value?.score.trim()) errors.push(`Câu ${question.number}, ${criterion.id}: nhập điểm không âm, tối đa 4 chữ số thập phân.`);
          continue;
        }
        if (max === null || units > max) errors.push(`Câu ${question.number}, ${criterion.id}: điểm vượt tối đa ${criterion.maxScore}.`);
        const ai = aiRows.find((item) => item.criterionId === criterion.id);
        if ((!ai || scoreUnits(ai.score) !== units) && !value?.rationale.trim()) errors.push(`Câu ${question.number}, ${criterion.id}: cần lý do sửa/chấm thủ công.`);
        total += units;
      }
    }
    for (const value of Object.values(issueDrafts)) {
      if (value.resolved && !value.rationale.trim()) errors.push("Cần ghi chú cho từng vấn đề đã xử lý.");
    }
    return { errors, total: complete ? scoreText(total) : null };
  }, [draft, issueDrafts, exam.questions, run.questions]);

  async function refreshReviews() {
    const [reviewHistory, finalizationHistory] = await Promise.all([
      api.gradeReviews(submission.id, run.id),
      api.gradeFinalizations(submission.id),
    ]);
    const orderedReviews = [...reviewHistory.data].sort((left, right) => right.revisionNumber - left.revisionNumber);
    knownReviewRevision.current = Math.max(knownReviewRevision.current, orderedReviews[0]?.revisionNumber ?? 0);
    finalizedDraft.current = null;
    pendingReview.current = null;
    setPendingSaveRefresh(false);
    setReviews(orderedReviews);
    setFinalizations(finalizationHistory.data);
    const initialDraft = draftFrom(run, exam.questions, orderedReviews[0] ?? null);
    const initialIssues = issuesFrom(run, orderedReviews[0] ?? null);
    setDraft(initialDraft);
    setIssueDrafts(initialIssues);
    setBaseline(JSON.stringify({ draft: initialDraft, issueDrafts: initialIssues }));
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    setNotice("");
    Promise.all([api.gradeReviews(submission.id, run.id), api.gradeFinalizations(submission.id)])
      .then(([reviewHistory, finalizationHistory]) => {
        if (!active) return;
        const orderedReviews = [...reviewHistory.data].sort((left, right) => right.revisionNumber - left.revisionNumber);
        knownReviewRevision.current = Math.max(knownReviewRevision.current, orderedReviews[0]?.revisionNumber ?? 0);
        finalizedDraft.current = null;
        setReviews(orderedReviews);
        setFinalizations(finalizationHistory.data);
        const initialDraft = draftFrom(initial.current.run, initial.current.questions, orderedReviews[0] ?? null);
        const initialIssues = issuesFrom(initial.current.run, orderedReviews[0] ?? null);
        setDraft(initialDraft);
        setIssueDrafts(initialIssues);
        setBaseline(JSON.stringify({ draft: initialDraft, issueDrafts: initialIssues }));
      })
      .catch((cause: unknown) => { if (active) setError(failure(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [submission.id, run.id, run.resultFingerprint]);

  useEffect(() => {
    onDirtyChange?.(dirty);
    return () => onDirtyChange?.(false);
  }, [dirty, onDirtyChange]);

  function body(): GradeReviewInput {
    return {
      submissionRevision: submission.revision,
      reviewRevision: Math.max(
        latestReview?.revisionNumber ?? 0,
        pendingReview.current?.revisionNumber ?? 0,
        knownReviewRevision.current,
      ),
      runOutputFingerprint: run.resultFingerprint,
      questions: exam.questions.map((question) => ({
        questionId: question.id,
        criteria: (question.criteria ?? []).map((criterion) => {
          const value = draft[criterionKey(question.id, criterion.id)] ?? { score: "", rationale: "" };
          return {
            criterionId: criterion.id,
            ...(value.score.trim() ? { score: value.score.trim() } : {}),
            rationale: value.rationale,
          };
        }),
      })),
      issues: run.questions.flatMap((question) => (question.result?.issues ?? []).map((_issue, issueIndex) => {
        const value = issueDrafts[issueKey(question.questionId, issueIndex)] ?? { resolved: false, rationale: "" };
        return { questionId: question.questionId, issueIndex, resolved: value.resolved, rationale: value.rationale };
      })),
    };
  }

  async function save() {
    const needsSaveHistoryRecovery = Boolean(pendingReview.current && pendingReview.current.draft === currentDraft);
    if (commitLock.current || !readyToSave || (!dirty && hasCurrentReview && !needsSaveHistoryRecovery) || validation.errors.length) return;
    setBusy(true); setError(""); setNotice("");
    if (needsSaveHistoryRecovery) {
      try {
        await refreshReviews();
        setNotice("Đã lưu một phiên bản duyệt điểm mới.");
      } catch (cause) {
        setPendingSaveRefresh(true);
        setError(`Đã lưu review; chưa tải được lịch sử mới. ${failure(cause)}`);
      } finally {
        setBusy(false);
      }
      return;
    }
    let saved = false;
    try {
      const input = body();
      const serialized = JSON.stringify(input);
      if (saveIntent.current?.payload !== serialized) saveIntent.current = { payload: serialized, key: crypto.randomUUID() };
      const result = await api.saveGradeReview(submission.id, run.id, input, saveIntent.current.key);
      saved = true;
      knownReviewRevision.current = Math.max(knownReviewRevision.current, result.revisionNumber);
      pendingReview.current = { draft: currentDraft, ...result };
      setPendingSaveRefresh(true);
      saveIntent.current = null;
      setBaseline(currentDraft);
      await refreshReviews();
      setNotice("Đã lưu một phiên bản duyệt điểm mới.");
    } catch (cause) {
      setError(`${saved ? "Đã lưu review; chưa tải được lịch sử mới. " : ""}${failure(cause)}`);
    } finally {
      setBusy(false);
    }
  }

  const finalizeIntentRef = useRef<{ payload: string; key: string } | null>(null);

  async function finalize(openNext = false) {
    if (!latestReview || latestReview.status !== "ready" || latestReview.isStale || !readyToSave || dirty) return;
    setBusy(true); setError(""); setNotice("");
    if (finalizedDraft.current && finalizedDraft.current.draft === currentDraft) {
      try {
        await refreshReviews();
        setNotice("Đã chốt điểm; bản chốt được lưu vào lịch sử.");
        if (openNext && onFinalizedNavigateNext) await onFinalizedNavigateNext();
      } catch (cause) {
        setError(`Đã chốt điểm; chưa tải được lịch sử mới. ${failure(cause)}`);
      } finally {
        setBusy(false);
      }
      return;
    }
    const payload = {
      submissionRevision: submission.revision,
      reviewId: latestReview.id,
      reviewRevision: latestReview.revisionNumber,
      runOutputFingerprint: run.resultFingerprint,
    };
    const serialized = JSON.stringify(payload);
    if (!finalizeIntentRef.current || finalizeIntentRef.current.payload !== serialized) {
      finalizeIntentRef.current = { payload: serialized, key: crypto.randomUUID() };
    }
    let finalized = false;
    try {
      await api.finalizeGrade(submission.id, run.id, payload, finalizeIntentRef.current.key);
      finalized = true;
      finalizeIntentRef.current = null;
      pendingReview.current = null;
      finalizedDraft.current = { draft: currentDraft, reviewId: latestReview.id, revisionNumber: latestReview.revisionNumber };
      knownReviewRevision.current = Math.max(knownReviewRevision.current, latestReview.revisionNumber);
      setBaseline(currentDraft);
      await refreshReviews();
      setNotice("Đã chốt điểm; bản chốt được lưu vào lịch sử.");
      if (openNext && onFinalizedNavigateNext) {
        await onFinalizedNavigateNext();
      }
    } catch (cause) {
      setError(`${finalized ? "Đã chốt điểm; chưa tải được lịch sử mới. " : ""}${failure(cause)}`);
    } finally {
      setBusy(false);
    }
  }

  const canFinalize = readyToSave && validation.total !== null && validation.errors.length === 0 && Object.values(issueDrafts).every(item => item.resolved);

  async function saveAndFinalize() {
    if (commitLock.current || !canFinalize) return;
    commitLock.current = true;
    setBusy(true); setError(""); setNotice("");
    if (finalizedDraft.current && finalizedDraft.current.draft === currentDraft) {
      try {
        await refreshReviews();
        setNotice("Đã chốt điểm; bản chốt được lưu vào lịch sử.");
      } catch (cause) {
        setError(`Đã chốt điểm; chưa tải được lịch sử mới. ${failure(cause)}`);
      } finally {
        commitLock.current = false; setBusy(false);
      }
      return;
    }
    let saved = false;
    let finalized = false;
    try {
      let review = pendingReview.current?.draft === currentDraft && pendingReview.current.revisionNumber >= knownReviewRevision.current ? pendingReview.current : null;
      if (!review && hasCurrentReview && !dirty && latestReview?.status === "ready") {
        review = { draft: currentDraft, reviewId: latestReview.id, revisionNumber: latestReview.revisionNumber };
      }
      if (!review) {
        const input = body();
        const serialized = JSON.stringify(input);
        if (saveIntent.current?.payload !== serialized) saveIntent.current = { payload: serialized, key: crypto.randomUUID() };
        const result = await api.saveGradeReview(submission.id, run.id, input, saveIntent.current.key);
        knownReviewRevision.current = Math.max(knownReviewRevision.current, result.revisionNumber);
        review = { draft: currentDraft, ...result };
        pendingReview.current = review;
        saveIntent.current = null;
      }
      saved = true;
      const payload = {
        submissionRevision: submission.revision,
        reviewId: review.reviewId,
        reviewRevision: review.revisionNumber,
        runOutputFingerprint: run.resultFingerprint,
      };
      const serialized = JSON.stringify(payload);
      if (finalizeIntentRef.current?.payload !== serialized) finalizeIntentRef.current = { payload: serialized, key: crypto.randomUUID() };
      await api.finalizeGrade(submission.id, run.id, payload, finalizeIntentRef.current.key);
      finalized = true;
      finalizeIntentRef.current = null;
      pendingReview.current = null;
      finalizedDraft.current = { draft: currentDraft, reviewId: review.reviewId, revisionNumber: review.revisionNumber };
      knownReviewRevision.current = Math.max(knownReviewRevision.current, review.revisionNumber);
      setBaseline(currentDraft);
      await refreshReviews();
      setNotice("Đã lưu và chốt điểm; bản chốt được lưu vào lịch sử.");
    } catch (cause) {
      setError(`${finalized ? "Đã chốt điểm; chưa tải được lịch sử mới. " : saved ? "Đã lưu review nhưng chưa xác nhận được việc chốt điểm. " : ""}${failure(cause)}`);
      // Keep the saved review and idempotency key when finalization is unconfirmed.
      // When finalized and history reload failed, finalizedDraft keeps recovery read-only.
    } finally {
      commitLock.current = false; setBusy(false);
    }
  }

  async function reload() {
    if (dirty && !window.confirm("Review có thay đổi chưa lưu. Tải bản mới nhất và bỏ nháp?")) return;
    setBusy(true); setError("");
    try { await refreshReviews(); pendingReview.current = null; finalizedDraft.current = null; saveIntent.current = null; finalizeIntentRef.current = null; }
    catch (cause) { setError(failure(cause)); }
    finally { setBusy(false); }
  }

  if (loading) return <p role="status" className="muted">Đang tải lịch sử duyệt và chốt điểm…</p>;

  return <section className="space-y-4 rounded-xl border border-blue-200 bg-blue-50/40 p-4" aria-labelledby="grade-review-title">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h3 id="grade-review-title" className="font-semibold">Duyệt và chốt điểm</h3><p className="muted text-sm">Điểm AI là đề xuất. Kiểm tra điểm và các vấn đề trước khi bấm Lưu và chốt điểm.</p></div>
      <div className="flex flex-wrap gap-2"><button className="btn-primary" disabled={!canFinalize} onClick={() => void saveAndFinalize()}>{busy ? "Đang xử lý…" : "Lưu và chốt điểm"}</button><details><summary className="btn cursor-pointer">Thao tác khác</summary><div className="mt-2 flex flex-wrap gap-2"><button className="btn" disabled={!readyToSave || (!dirty && hasCurrentReview && !pendingSaveRefresh) || validation.errors.length > 0} onClick={() => void save()}>{busy ? "Đang lưu…" : "Lưu review"}</button>
        <button className="btn-primary" disabled={!readyToSave || dirty || !latestReview || latestReview.status !== "ready" || latestReview.isStale || busy} onClick={() => void finalize(false)}>{busy ? "Đang xử lý…" : "Chốt điểm"}</button>
        {onFinalizedNavigateNext && (
          <button className="btn-primary" disabled={!readyToSave || dirty || !latestReview || latestReview.status !== "ready" || latestReview.isStale || busy} onClick={() => void finalize(true)}>
            {busy ? "Đang xử lý…" : "Chốt và mở bài tiếp theo"}
          </button>
        )}
      </div></details></div>
    </div>
    {error && <div role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800"><p>{error}</p><p>Đầu vào hoặc review có thể đã đổi ở cửa sổ khác. Tải lại để đối chiếu trước khi lưu tiếp.</p><button className="btn mt-2" disabled={busy} onClick={() => void reload()}>Tải review mới nhất</button></div>}
    {notice && <p role="status" className="rounded bg-emerald-50 p-2 text-sm text-emerald-900">{notice}</p>}
    <p className="text-sm">Tổng đang duyệt: <strong>{validation.total ?? "chưa đủ điểm"}</strong> / {exam.maxScore ?? "—"}{dirty && " · Có thay đổi chưa lưu"}</p>
    {!!validation.errors.length && <ul className="list-disc pl-5 text-sm text-amber-950" aria-label="Điểm cần kiểm tra">{[...new Set(validation.errors)].map((message) => <li key={message}>{message}</li>)}</ul>}
    {run.isStale && <p role="alert" className="rounded bg-amber-100 p-3 text-sm text-amber-950">Đầu vào grading đã đổi. Có thể xem run cũ, nhưng không lưu review hoặc chốt điểm.</p>}
    {latestReview && <div className="flex flex-wrap gap-3 rounded bg-white p-3 text-sm"><span>Review #{latestReview.revisionNumber}: <strong>{latestReview.status === "ready" ? "Sẵn sàng chốt" : "Còn thiếu hoặc cần xử lý"}</strong></span><span>AI: <strong>{latestReview.aiScore ?? "chưa đủ dữ liệu"}</strong></span><span>Review: <strong>{latestReview.finalScore ?? "chưa đủ điểm"}</strong> / {latestReview.maxScore}</span><span className="muted">{latestReview.actor} · {new Date(latestReview.createdAt).toLocaleString()}</span>{latestReview.isStale && <strong role="alert">Review cũ</strong>}</div>}
    <div className="space-y-3">
      {exam.questions.map((question) => {
        const runQuestion = run.questions.find((item) => item.questionId === question.id);
        return <fieldset key={question.id} className="space-y-3 rounded-lg border bg-white p-3">
          <legend className="px-1 font-medium">Câu {question.number} · AI {latestReview?.questions.find((item) => item.questionId === question.id)?.aiScore ?? runQuestion?.result?.totalScore ?? "—"} / {question.maxScore ?? "—"}</legend>
          {(question.criteria ?? []).map((criterion) => {
            const key = criterionKey(question.id, criterion.id);
            const value = draft[key] ?? { score: "", rationale: "" };
            const aiScore = runQuestion?.result?.criteria.find((item) => item.criterionId === criterion.id)?.score;
            return <div key={criterion.id} className="grid gap-2 border-b pb-3 last:border-0 sm:grid-cols-[minmax(0,1fr)_8rem]">
              <div><label className="font-medium" htmlFor={`grade-${question.id}-${criterion.id}`}>{criterion.description} <span className="muted">({criterion.id}, tối đa {criterion.maxScore})</span></label><p className="muted text-xs">AI đề xuất: {aiScore ?? "chưa có"}</p></div>
              <label className="text-sm" htmlFor={`grade-${question.id}-${criterion.id}`}>Điểm cuối
                <input id={`grade-${question.id}-${criterion.id}`} aria-label={`Điểm câu ${question.number}, ${criterion.id}`} inputMode="decimal" className="mt-1 w-full rounded border border-slate-300 p-2" value={value.score} disabled={!readyToSave} onChange={(event) => setDraft((current) => ({ ...current, [key]: { ...value, score: event.target.value } }))} />
              </label>
              <label className="text-sm sm:col-span-2">Lý do sửa hoặc chấm thủ công
                <textarea className="mt-1 min-h-16 w-full rounded border border-slate-300 p-2" value={value.rationale} disabled={!readyToSave} onChange={(event) => setDraft((current) => ({ ...current, [key]: { ...value, rationale: event.target.value } }))} placeholder={aiScore == null ? "Bắt buộc với điểm chấm thủ công" : "Bắt buộc khi đổi điểm AI"} />
              </label>
            </div>;
          })}
          {!!runQuestion?.result?.issues.length && <div className="space-y-2 rounded bg-amber-50 p-3 text-sm"><strong>Cần xử lý trước khi chốt</strong>{runQuestion.result.issues.map((issue, issueIndex) => {
            const key = issueKey(question.id, issueIndex);
            const value = issueDrafts[key] ?? { resolved: false, rationale: "" };
            return <div key={`${key}:${issue}`} className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]"><label className="flex items-start gap-2"><input type="checkbox" checked={value.resolved} disabled={!readyToSave} onChange={(event) => setIssueDrafts((current) => ({ ...current, [key]: { ...value, resolved: event.target.checked } }))} /><span>{issue}</span></label><label className="text-xs sm:col-span-2">Ghi chú xử lý<textarea className="mt-1 min-h-14 w-full rounded border border-amber-300 p-2" value={value.rationale} disabled={!readyToSave} onChange={(event) => setIssueDrafts((current) => ({ ...current, [key]: { ...value, rationale: event.target.value } }))} placeholder="Bắt buộc nếu đánh dấu đã xử lý" /></label></div>;
          })}</div>}
        </fieldset>;
      })}
    </div>
    <details><summary className="cursor-pointer">Chi tiết</summary><div className="grid gap-3 sm:grid-cols-2">
      <details className="rounded-lg border bg-white p-3 text-sm"><summary className="cursor-pointer font-medium">Lịch sử review ({reviews.length})</summary><ol className="mt-2 space-y-2">{reviews.map((item) => <li key={item.id} className="border-t pt-2"><details><summary className="cursor-pointer">#{item.revisionNumber} · {item.status} · AI {item.aiScore ?? "—"} · điểm review {item.finalScore ?? "chưa đủ"}{item.isStale && " · stale"}</summary><div className="muted text-xs">{item.actor} · {new Date(item.createdAt).toLocaleString()}</div>{item.questions.map((question) => <div key={question.questionId} className="mt-2"><strong>Câu {question.questionNumber}: {question.finalScore ?? "chưa đủ"} / {question.maxScore}</strong>{question.criteria.map((criterion) => <p key={criterion.criterionId} className="mt-1 break-words text-xs">{criterion.criterionId} · AI {criterion.aiScore ?? "—"} → {criterion.finalScore ?? "—"} · {criterion.origin}{criterion.rationale && ` · ${criterion.rationale}`}</p>)}</div>)}{item.issues.map((issue) => <p key={`${issue.questionId}:${issue.issueIndex}`} className="mt-1 break-words text-xs">{issue.issue} · {issue.resolved ? "đã xử lý" : "chưa xử lý"}{issue.rationale && ` · ${issue.rationale}`}</p>)}</details></li>)}</ol></details>
      <details className="rounded-lg border bg-white p-3 text-sm"><summary className="cursor-pointer font-medium">Lịch sử chốt điểm ({finalizations.length})</summary><ol className="mt-2 space-y-2">{finalizations.map((item) => <li key={item.id} className="border-t pt-2"><strong>{item.finalScore} / {item.maxScore}</strong> · AI {item.aiScore ?? "—"}{item.isCurrent ? " · hiện hành" : " · bản cũ"}{item.isStale && " · stale"}<div className="muted text-xs">{item.actor} · {new Date(item.createdAt).toLocaleString()} · SHA-256 {item.hash.slice(0, 16)}…</div></li>)}</ol></details>
    </div></details>
  </section>;
}
