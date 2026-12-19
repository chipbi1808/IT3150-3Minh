import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { utf16OffsetToCodePoint } from "../api/examApi";
import { mappingProposalApi } from "../api/mappingProposals";
import { workflowApi } from "../api/workflows";
import type {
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

export default function SubmissionReviewPanel({
  exam,
  submission,
  run,
  markdown,
  disabled,
  onCommitted,
  onOpenPage,
}: {
  exam: Exam;
  submission: Submission;
  run: Run;
  markdown: string;
  disabled: boolean;
  onCommitted: (res: ReviewAndGradeResponse) => void;
  onOpenPage?: (pageNumber: number) => void;
}) {
  const [draft, setDraft] = useState<QuestionDraft[]>(() =>
    exam.questions.map((q) => ({ questionId: q.id, spans: [], noAnswer: false, overlapConfirmed: false })),
  );
  const [questionId, setQuestionId] = useState(exam.questions[0]?.id ?? "");
  const [selection, setSelection] = useState<DraftSpan | null>(null);
  const [proposal, setProposal] = useState<MappingProposal | null>(null);
  const [proposalMarkdown, setProposalMarkdown] = useState("");
  const [proposing, setProposing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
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

  useEffect(() => {
    // Never silently shift offsets when source text is edited.
    if (textChangedAfterProposal) {
      setDraft((items) =>
        items.map((item) => ({
          ...item,
          spans: item.spans.filter(
            (span) => Array.from(markdown).slice(span.start, span.end).join("") === span.text,
          ),
        })),
      );
    }
  }, [markdown, textChangedAfterProposal]);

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
    setDraft((items) =>
      items.map((item) => {
        if (item.questionId !== questionId) return item;
        const intersects = item.spans.some((s) => selection.start < s.end && s.start < selection.end);
        if (intersects) return item;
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
    if (!exam.rubricRevision || !markdown.trim() || proposing) return;
    const draftAtRequest = new Map(draft.map((item) => [item.questionId, item]));
    setProposing(true);
    setError("");
    setNotice("");
    try {
      const res = await mappingProposalApi.propose(
        submission.id,
        { markdown, rubricRevisionId: exam.rubricRevision, useLlm: false },
        crypto.randomUUID(),
      );
      setProposal(res);
      setProposalMarkdown(markdown);
      setDraft((current) =>
        exam.questions.map((q) => {
          const currentItem = current.find((item) => item.questionId === q.id);
          if (currentItem && currentItem !== draftAtRequest.get(q.id)) return currentItem;
          const found = res.questions.find((item) => item.questionId === q.id);
          return {
            questionId: q.id,
            spans: found?.status === "proposed" ? found.spans : [],
            noAnswer: false,
            overlapConfirmed: false,
          };
        }),
      );
      const unresolved = res.questions.filter((q) => q.status === "unresolved").length;
      setNotice(
        unresolved > 0
          ? `Đã gợi ý ${res.questions.length - unresolved}/${res.questions.length} câu; ${unresolved} câu chưa rõ cần bạn gán hoặc xác nhận.`
          : `Đã gợi ý đủ ${res.questions.length}/${res.questions.length} câu. Hãy kiểm tra và bấm “Duyệt và chấm”.`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không gợi ý được gán câu.");
    } finally {
      setProposing(false);
    }
  }

  async function submit(startGrading: boolean) {
    if (
      disabled ||
      submitting ||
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
      onCommitted(response);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không thực hiện được lệnh duyệt và chấm.");
    } finally {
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
          <button
            type="button"
            className="btn text-xs"
            disabled={disabled || proposing || !exam.rubricRevision || !markdown.trim()}
            onClick={() => void runProposal()}
          >
            {proposing ? "Đang gợi ý…" : "Gợi ý gán câu trên văn bản"}
          </button>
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
          Văn bản vừa thay đổi sau khi gợi ý; hãy bấm “Gợi ý gán câu trên văn bản” lại hoặc chọn đoạn thủ công.
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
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
                    <span className="truncate font-mono">
                      [{span.start}, {span.end}) {span.text.slice(0, 80)}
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
                        onClick={() =>
                          setDraft((cur) =>
                            cur.map((d) =>
                              d.questionId === q.id
                                ? { ...d, spans: d.spans.filter((_, i) => i !== idx) }
                                : d,
                            ),
                          )
                        }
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
                      onChange={(e) =>
                        setDraft((cur) =>
                          cur.map((d) =>
                            d.questionId === q.id ? { ...d, overlapConfirmed: e.target.checked } : d,
                          ),
                        )
                      }
                    />
                    <span>Xác nhận dùng chung đoạn chồng lấn</span>
                  </label>
                )}
                <button
                  type="button"
                  className="text-xs underline text-slate-700"
                  onClick={() =>
                    setDraft((cur) =>
                      cur.map((d) =>
                        d.questionId === q.id ? { ...d, noAnswer: !d.noAnswer, spans: [] } : d,
                      ),
                    )
                  }
                >
                  {item?.noAnswer ? "Hủy đánh dấu bỏ trống" : "Đánh dấu câu bỏ trống"}
                </button>
              </div>
            );
          })}
        </div>
      </div>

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
        <button
          type="button"
          className="btn"
          disabled={disabled || submitting || !exam.rubricRevision || incompleteQuestions.length > 0 || unconfirmedOverlap}
          onClick={() => void submit(false)}
        >
          Lưu Bản đã duyệt & Gán câu
        </button>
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
