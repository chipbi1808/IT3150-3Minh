import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { utf16OffsetToCodePoint } from "../api/examApi";
import { mappingProposalApi } from "../api/mappingProposals";
import { workflowApi } from "../api/workflows";
import type {
  AnswerSetList,
  Snapshot,
  AnswerSetQuestionInput,
  Exam,
  MappingProposal,
  ReviewAndGradeResponse,
  Run,
  Submission,
} from "../types/web";
import { ErrorMessage } from "./Feedback";

interface DraftSpan {
  start: number;
  end: number;
  text: string;
  page?: number;
}

interface QuestionDraft {
  questionId: string;
  spans: DraftSpan[];
  noAnswer: boolean;
  overlapConfirmed: boolean;
}

function emptyDraftFor(questions: Exam["questions"]): QuestionDraft[] {
  return questions.map((q) => ({ questionId: q.id, spans: [], noAnswer: false, overlapConfirmed: false }));
}

export default function SubmissionReviewPanel({
  exam,
  submission,
  run,
  markdown,
  disabled,
  onCommitted,
  onOpenPage,
  answerSets, snapshot, proposalEnabled = true, onDirtyChange, onSubmittingChange,
}: {
  answerSets?: AnswerSetList | null;
  snapshot?: Snapshot | null;
  proposalEnabled?: boolean;
  onDirtyChange?: (dirty: boolean) => void;
  onSubmittingChange?: (busy: boolean) => void;
  exam: Exam;
  submission: Submission;
  run: Run;
  markdown: string;
  disabled: boolean;
  onCommitted: (res: ReviewAndGradeResponse) => void;
  onOpenPage?: (pageNumber: number) => void;
}) {
  const [draft, setDraft] = useState<QuestionDraft[]>(() => emptyDraftFor(exam.questions));
  const [questionId, setQuestionId] = useState(exam.questions[0]?.id ?? "");
  const [selection, setSelection] = useState<DraftSpan | null>(null);
  const [proposal, setProposal] = useState<MappingProposal | null>(null);
  const [proposalMarkdown, setProposalMarkdown] = useState("");
  const [proposing, setProposing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const contextKey = JSON.stringify([submission.id, run.id, exam.rubricRevision, markdown]);
  const liveContext = useRef(contextKey);
  liveContext.current = contextKey;
  const previousContext = useRef(contextKey);
  const contextGeneration = useRef(0);
  const attemptedGeneration = useRef<number | null>(null);
  const proposalLock = useRef(false);
  const proposalRequestId = useRef(0);
  const submitLock = useRef(false);
  const touchedQuestions = useRef(new Set<string>());
  const [touchedVersion, setTouchedVersion] = useState(0);
  const savedDraft = useRef("");
  const [baseline, setBaseline] = useState(() => JSON.stringify(emptyDraftFor(exam.questions)));
  const awaitingServerMapping = Boolean(submission.currentDocumentSnapshotId && (!snapshot || !answerSets));
  const markTouched = (qId: string) => {
    touchedQuestions.current.add(qId);
    setTouchedVersion((v) => v + 1);
  };
  useEffect(() => {
    const hasTouchedWhileWaiting = awaitingServerMapping && touchedQuestions.current.size > 0;
    const isDirty = hasTouchedWhileWaiting || (Boolean(baseline) && baseline !== JSON.stringify(draft));
    onDirtyChange?.(isDirty);
    return () => onDirtyChange?.(false);
  }, [draft, baseline, awaitingServerMapping, touchedVersion, onDirtyChange]);
  const intentRef = useRef<{ payloadHash: string; key: string } | null>(null);

  useEffect(() => {
    setDraft((prev) =>
      exam.questions.map((q) => {
        const existing = prev.find((item) => item.questionId === q.id);
        return existing ?? { questionId: q.id, spans: [], noAnswer: false, overlapConfirmed: false };
      }),
    );
    if (!exam.questions.some((q) => q.id === questionId)) {
      setQuestionId(exam.questions[0]?.id ?? "");
    }
  }, [exam.questions, questionId]);

  const textChangedAfterProposal = Boolean(proposal && proposalMarkdown !== markdown);

  useLayoutEffect(() => {
    if (previousContext.current === contextKey) return;
    previousContext.current = contextKey;
    contextGeneration.current += 1;
    attemptedGeneration.current = null;
    touchedQuestions.current.clear();
    setTouchedVersion(0);
    const resetDraft = emptyDraftFor(exam.questions);
    setDraft(resetDraft);
    setSelection(null);
    setProposal(null);
    setProposalMarkdown("");
    setError("");
    setNotice("");
    savedDraft.current = "";
    setBaseline(JSON.stringify(resetDraft));
    // A changed source invalidates every offset and every no-answer decision.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextKey]);

  const overlappingIds = useMemo(() => {
    const overlaps = new Set<string>();
    const ranges = draft.flatMap((item) =>
      item.spans.map((span) => ({ questionId: item.questionId, start: span.start, end: span.end })),
    );
    for (let i = 0; i < ranges.length; i += 1) {
      for (let j = i + 1; j < ranges.length; j += 1) {
        const left = ranges[i];
        const right = ranges[j];
        if (left.questionId !== right.questionId && left.start < right.end && right.start < left.end) {
          overlaps.add(left.questionId);
          overlaps.add(right.questionId);
        }
      }
    }
    return overlaps;
  }, [draft]);

  const checkedCount = draft.filter((item) => item.noAnswer || item.spans.length > 0).length;
  const incompleteQuestions = exam.questions.filter((q) => {
    const item = draft.find((d) => d.questionId === q.id);
    return !item || (!item.noAnswer && item.spans.length === 0);
  });
  const unconfirmedOverlap = draft.some((item) => overlappingIds.has(item.questionId) && !item.overlapConfirmed);
  const ragBlocked = exam.gradingMode !== "rubric_only" && !exam.retrievalReady;

  function captureSelection(event: React.SyntheticEvent<HTMLTextAreaElement>) {
    const field = event.currentTarget;
    if (field.selectionStart === field.selectionEnd) {
      setSelection(null);
      return;
    }
    const start = utf16OffsetToCodePoint(markdown, field.selectionStart, "start");
    const end = utf16OffsetToCodePoint(markdown, field.selectionEnd, "end");
    const text = Array.from(markdown).slice(start, end).join("");
    setSelection({ start, end, text });
  }

  function addSelection() {
    if (!selection) return;
    const current = draft.find((item) => item.questionId === questionId);
    if (!current || current.spans.some((span) => selection.start < span.end && span.start < selection.end)) return;
    markTouched(questionId);
    setDraft((items) =>
      items.map((item) => {
        if (item.questionId !== questionId) return item;
        return {
          ...item,
          noAnswer: false,
          overlapConfirmed: false,
          spans: [...item.spans, selection].sort((a, b) => a.start - b.start),
        };
      }),
    );
    setSelection(null);
  }

  async function runProposal() {
    if (!proposalEnabled || !exam.rubricRevision || !markdown.trim() || proposalLock.current) return;
    const requestContext = contextKey;
    const generation = contextGeneration.current;
    const reqId = ++proposalRequestId.current;
    const draftAtRequest = new Map(draft.map(item => [item.questionId, item]));
    proposalLock.current = true;
    attemptedGeneration.current = generation;
    setProposing(true); setError(""); setNotice("");
    try {
      const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(markdown));
      const hash = Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
      const history = await mappingProposalApi.list(submission.id, hash);
      const existing = history.data.find(item => !item.stale && item.sourceHash === hash && item.rubricRevisionId === exam.rubricRevision);
      const res = existing ?? await mappingProposalApi.propose(
        submission.id,
        { markdown, rubricRevisionId: exam.rubricRevision, useLlm: false },
        `auto-map:${exam.rubricRevision}:${hash}`,
      );
      if (liveContext.current !== requestContext || contextGeneration.current !== generation) return;
      setProposal(res); setProposalMarkdown(markdown);
      setDraft(current => exam.questions.map(q => {
        const item = current.find(d => d.questionId === q.id);
        if (touchedQuestions.current.has(q.id) && item) return item;
        if (item !== draftAtRequest.get(q.id) && item) return item;
        const found = res.questions.find(row => row.questionId === q.id);
        return { questionId: q.id, spans: found?.status === "proposed" ? found.spans : [], noAnswer: false, overlapConfirmed: false };
      }));
      const unresolved = res.questions.filter(q => q.status === "unresolved").length;
      setNotice(unresolved ? `Đã gợi ý ${res.questions.length - unresolved}/${res.questions.length} câu; ${unresolved} câu chưa rõ cần bạn gán hoặc xác nhận.` : `Đã gợi ý đủ ${res.questions.length}/${res.questions.length} câu. Hãy kiểm tra và bấm “Duyệt và chấm”.`);
    } catch (cause) {
      if (liveContext.current === requestContext && contextGeneration.current === generation) {
        setError(cause instanceof Error ? cause.message : "Không gợi ý được gán câu.");
      }
    } finally {
      if (proposalRequestId.current === reqId) {
        proposalLock.current = false;
        setProposing(false);
      }
    }
  }

  const proposeRef = useRef(runProposal);
  proposeRef.current = runProposal;
  useEffect(() => {
    // Wait for the current mapping fetch before creating a proposal.
    if (submission.currentDocumentSnapshotId && (!snapshot || !answerSets)) return;
    const current = answerSets?.data.find(item => item.id === answerSets.currentRevisionId);
    if (current && snapshot?.markdown === markdown && current.documentSnapshotId === snapshot.id && current.documentContentHash === snapshot.contentHash && current.rubricRevisionId === exam.rubricRevision) {
      if (savedDraft.current !== current.id) {
        savedDraft.current = current.id;
        const restored = exam.questions.map(q => {
          const item = current.questions.find(row => row.questionId === q.id);
          return { questionId: q.id, spans: item?.spans ?? [], noAnswer: item?.noAnswer ?? false, overlapConfirmed: item?.overlapConfirmed ?? false };
        });
        setDraft(previous => restored.map(item => touchedQuestions.current.has(item.questionId)
          ? previous.find(draftItem => draftItem.questionId === item.questionId) ?? item
          : item));
        setBaseline(JSON.stringify(restored));
      }
      return;
    }
    if (!baseline) setBaseline(JSON.stringify(exam.questions.map(q => ({ questionId: q.id, spans: [], noAnswer: false, overlapConfirmed: false }))));
    if (!proposalEnabled || !exam.rubricRevision || !markdown.trim() || attemptedGeneration.current === contextGeneration.current || proposalLock.current) return;
    const timer = window.setTimeout(() => {
      void proposeRef.current();
    }, 500);
    return () => window.clearTimeout(timer);
    // Source identity rather than polling object identities controls automatic work.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextKey, proposalEnabled, snapshot, answerSets, proposing]);

  async function submit(startGrading: boolean) {
    if (
      disabled ||
      submitting || submitLock.current ||
      !exam.rubricRevision ||
      !run.restoration.sha256 ||
      !markdown.trim() ||
      incompleteQuestions.length > 0 ||
      unconfirmedOverlap ||
      (startGrading && ragBlocked)
    ) {
      return;
    }
    const questions: AnswerSetQuestionInput[] = draft.map((item) => ({
      questionId: item.questionId,
      spans: item.noAnswer ? [] : item.spans.map(({ start, end }) => ({ start, end })),
      noAnswer: item.noAnswer,
      overlapConfirmed: overlappingIds.has(item.questionId) && item.overlapConfirmed,
    }));
    const body = {
      submissionRevision: submission.revision,
      runId: run.id,
      reviewRevision: run.review?.revision ?? 0,
      sourceHash: run.restoration.sha256,
      markdown,
      rubricRevisionId: exam.rubricRevision,
      questions,
      startGrading,
    };
    const payloadHash = JSON.stringify(body);
    if (!intentRef.current || intentRef.current.payloadHash !== payloadHash) {
      intentRef.current = { payloadHash, key: crypto.randomUUID() };
    }
    submitLock.current = true;
    onSubmittingChange?.(true);
    setSubmitting(true);
    setError("");
    setNotice("");
    try {
      const response = await workflowApi.reviewAndGrade(submission.id, body, intentRef.current.key);
      intentRef.current = null;
      setNotice(
        startGrading
          ? "Đã lưu Bản đã duyệt, Gán câu và khởi tạo Lượt chấm trên máy chủ."
          : "Đã lưu Bản đã duyệt và Gán câu.",
      );
      touchedQuestions.current.clear();
      setTouchedVersion(0);
      setBaseline(JSON.stringify(draft));
      onDirtyChange?.(false);
      onCommitted(response);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không thực hiện được lệnh duyệt và chấm.");
    } finally {
      submitLock.current = false;
      onSubmittingChange?.(false);
      setSubmitting(false);
    }
  }

  return (
    <section className="panel space-y-4 border-blue-200 bg-blue-50/30" aria-labelledby="unified-review-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">Duyệt và chấm trong một bước</p>
          <h2 id="unified-review-title">Kiểm tra Gán câu và chấm bài</h2>
          <p className="muted text-sm">
            Dùng trực tiếp văn bản đang hiển thị để tạo Bản đã duyệt và Gán câu; không cần lưu rời rạc.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-800">
            Đã kiểm tra {checkedCount}/{exam.questions.length} câu
          </span>
          {proposalEnabled && <button
            type="button"
            className="btn text-xs"
            disabled={disabled || proposing || !exam.rubricRevision || !markdown.trim()}
            onClick={() => void runProposal()}
          >
            {proposing ? "Đang gợi ý…" : "Gợi ý lại gán câu"}
          </button>}
        </div>
      </div>

      <ErrorMessage message={error} />
      {notice && (
        <p role="status" aria-live="polite" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}
      {textChangedAfterProposal && (
        <p role="status" className="rounded-lg bg-amber-50 p-3 text-xs text-amber-950">
          Văn bản vừa thay đổi sau khi gợi ý; hãy kiểm tra gợi ý mới hoặc chọn đoạn thủ công.
        </p>
      )}

      <fieldset disabled={disabled || submitting}><div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-2">
          <label className="field text-xs">
            Chọn đoạn từ văn bản hiện tại (chỉ đọc để bôi đen)
            <textarea
              aria-label="Văn bản kiểm tra để gán câu nhanh"
              rows={6}
              readOnly
              value={markdown}
              onSelect={captureSelection}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white p-2 font-mono text-xs"
            />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Câu gán nhanh"
              className="rounded border bg-white px-2 py-1 text-xs"
              value={questionId}
              onChange={(e) => setQuestionId(e.target.value)}
            >
              {exam.questions.map((q) => (
                <option key={q.id} value={q.id}>
                  Câu {q.number}
                </option>
              ))}
            </select>
            <button type="button" className="btn text-xs" disabled={!selection} onClick={addSelection}>
              Gán đoạn đã chọn
            </button>
          </div>
        </div>

        <div className="space-y-2">
          {exam.questions.map((q) => {
            const item = draft.find((d) => d.questionId === q.id);
            const overlapping = overlappingIds.has(q.id);
            return (
              <div key={q.id} className="rounded-lg border bg-white p-2.5 text-xs space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <strong>
                    Câu {q.number}: {q.prompt.slice(0, 60)}
                  </strong>
                  <span className="muted">
                    {item?.noAnswer ? "Không có bài làm" : `${item?.spans.length ?? 0} đoạn`}
                  </span>
                </div>
                {item?.spans.map((span, idx) => (
                  <div key={`${span.start}-${span.end}`} className="flex items-center justify-between gap-2 rounded bg-slate-50 px-2 py-1">
                    <span className="truncate" title={`Vị trí ${span.start}–${span.end}`}>
                      {span.text.slice(0, 80)}
                    </span>
                    <div className="flex items-center gap-2 shrink-0">
                      {span.page && onOpenPage && (
                        <button type="button" className="text-blue-700 underline" onClick={() => onOpenPage(span.page!)}>
                          Trang {span.page}
                        </button>
                      )}
                      <button
                        type="button"
                        className="text-red-700 underline"
                        onClick={() => { markTouched(q.id);
                          setDraft((cur) =>
                            cur.map((d) =>
                              d.questionId === q.id
                                ? { ...d, spans: d.spans.filter((_, i) => i !== idx) }
                                : d,
                            ),
                          );
                        }}
                      >
                        Bỏ
                      </button>
                    </div>
                  </div>
                ))}
                {overlapping && (
                  <label className="flex items-center gap-2 text-amber-900">
                    <input
                      type="checkbox"
                      checked={Boolean(item?.overlapConfirmed)}
                      onChange={(e) => { markTouched(q.id);
                        setDraft((cur) =>
                          cur.map((d) =>
                            d.questionId === q.id ? { ...d, overlapConfirmed: e.target.checked } : d,
                          ),
                        );
                      }}
                    />
                    <span>Xác nhận dùng chung đoạn chồng lấn</span>
                  </label>
                )}
                <button
                  type="button"
                  className="text-xs underline text-slate-700"
                  onClick={() => { markTouched(q.id);
                    setDraft((cur) =>
                      cur.map((d) =>
                        d.questionId === q.id ? { ...d, noAnswer: !d.noAnswer, spans: [] } : d,
                      ),
                    );
                  }}
                >
                  {item?.noAnswer ? "Hủy đánh dấu bỏ trống" : "Đánh dấu câu bỏ trống"}
                </button>
              </div>
            );
          })}
        </div>
      </div>

      </fieldset>
      {incompleteQuestions.length > 0 && (
        <p role="status" className="text-xs text-amber-900">
          Cần kiểm tra/gán thêm: {incompleteQuestions.map((q) => `Câu ${q.number}`).join(", ")}.
        </p>
      )}
      {ragBlocked && (
        <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-950">
          <span>
            Kỳ thi đang ở chế độ RAG nhưng tài liệu tham chiếu chưa được lập chỉ mục. Hãy lập chỉ mục ở trang kỳ thi hoặc chuyển sang chế độ Không RAG.
          </span>
          <Link className="underline font-medium" to={`/?exam=${encodeURIComponent(exam.id)}`}>
            Mở cài đặt kỳ thi
          </Link>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-end gap-2 border-t pt-3">
        <details><summary className="btn cursor-pointer">Thao tác khác</summary><button
          type="button"
          className="btn"
          disabled={disabled || submitting || !exam.rubricRevision || incompleteQuestions.length > 0 || unconfirmedOverlap}
          onClick={() => void submit(false)}
        >
          Lưu Bản đã duyệt & Gán câu
        </button></details>
        <button
          type="button"
          className="btn-primary"
          disabled={disabled || submitting || !exam.rubricRevision || incompleteQuestions.length > 0 || unconfirmedOverlap || ragBlocked}
          onClick={() => void submit(true)}
        >
          {submitting ? "Đang gửi lệnh…" : "Duyệt và chấm"}
        </button>
      </div>
    </section>
  );
}
