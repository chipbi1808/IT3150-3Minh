import { useEffect, useMemo, useRef, useState } from "react";
import { utf16OffsetToCodePoint } from "../api/examApi";
import { mappingProposalApi } from "../api/mappingProposals";
import { usePersistentDraft } from "../hooks/usePreparationDraft";
import DraftConflictBanner from "./DraftConflictBanner";
import type {
  AnswerSetList,
  AnswerSetQuestionInput,
  Exam,
  MappingProposal,
  Snapshot,
  Submission,
} from "../types/web";

interface DraftSpan {
  start: number;
  end: number;
  text: string;
}
interface DraftQuestion {
  questionId: string;
  selectorKind: "spans" | "whole_document" | "no_answer";
  spans: DraftSpan[];
  noAnswer: boolean;
  overlapConfirmed: boolean;
}
interface MappingBackup {
  snapshotId: string;
  rubricRevision: string | null;
  answerSetRevision: string;
  mapping: DraftQuestion[];
  dirty: boolean;
}
interface Selection {
  start: number;
  end: number;
  text: string;
}
interface Props {
  exam: Exam;
  submission: Submission;
  snapshot: Snapshot;
  answerSets: AnswerSetList | null;
  approved: boolean;
  saving: boolean;
  proposalEnabled?: boolean;
  onSave: (questions: AnswerSetQuestionInput[]) => Promise<void>;
  onDirtyChange?: (dirty: boolean) => void;
  onOpenPage?: (pageNumber: number) => void;
}

function initialDraft(exam: Exam, list: AnswerSetList | null, snapshot: Snapshot) {
  const current = list?.data.find((item) => item.id === list.currentRevisionId);
  if (current) {
    return exam.questions.map((question): DraftQuestion => {
      const saved = current.questions.find((item) => item.questionId === question.id);
      return {
        questionId: question.id,
        selectorKind: saved?.selectorKind ?? "spans",
        spans: saved?.spans.map(({ start, end, text }) => ({ start, end, text })) ?? [],
        noAnswer: saved?.noAnswer ?? false,
        overlapConfirmed: saved?.overlapConfirmed ?? false,
      };
    });
  }
  const legacy = list?.legacyWholeDocument;
  return exam.questions.map((question): DraftQuestion => ({
    questionId: question.id,
    selectorKind: legacy?.questionId === question.id ? "whole_document" : "spans",
    spans: legacy?.questionId === question.id && snapshot.markdown
      ? [{ start: 0, end: Array.from(snapshot.markdown).length, text: snapshot.markdown }]
      : [],
    noAnswer: false,
    overlapConfirmed: false,
  }));
}

export default function AnswerMappingPanel({
  exam,
  submission,
  snapshot,
  answerSets,
  approved,
  saving,
  onSave,
  onDirtyChange,
  onOpenPage,
  proposalEnabled = true,
}: Props) {
  const markdown = snapshot.markdown ?? "";
  const mappingPersistence = usePersistentDraft<MappingBackup>(
    `/api/v1/submissions/${encodeURIComponent(submission.id)}/review-draft`,
    `submission-mapping:${submission.id}`,
  );
  const loadMapping = mappingPersistence.load;
  const saveMapping = mappingPersistence.schedule;
  const [mappingLoaded, setMappingLoaded] = useState(false);
  const [proposal, setProposal] = useState<MappingProposal | null>(null);
  const [proposing, setProposing] = useState(false);
  const previouslyDirty = useRef(false);
  const currentRevisionKey = answerSets?.currentRevisionId ?? answerSets?.legacyWholeDocument?.id ?? "empty";
  const context = useRef({ exam, answerSets, snapshot });
  context.current = { exam, answerSets, snapshot };
  const [draft, setDraft] = useState<DraftQuestion[]>(() => initialDraft(exam, answerSets, snapshot));
  const [questionId, setQuestionId] = useState(exam.questions[0]?.id ?? "");
  const [selection, setSelection] = useState<Selection | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const current = context.current;
    setDraft(initialDraft(current.exam, current.answerSets, current.snapshot));
    setSelection(null);
    setMessage("");
  }, [exam.id, exam.rubricRevision, snapshot.id, currentRevisionKey]);

  useEffect(() => {
    let active = true;
    setMappingLoaded(false);
    loadMapping().then((saved) => {
      if (!active || !saved) return;
      if (saved.snapshotId === snapshot.id && saved.rubricRevision === exam.rubricRevision &&
          saved.answerSetRevision === currentRevisionKey && saved.dirty !== false && Array.isArray(saved.mapping)) {
        setDraft(saved.mapping);
      } else {
        setMessage("Có nháp phân đoạn thuộc phiên bản cũ; hãy kiểm tra lại trước khi gán.");
      }
    }).catch(() => { if (active) setMessage("Không tải được nháp phân đoạn; hãy kiểm tra kết nối."); })
      .finally(() => { if (active) setMappingLoaded(true); });
    return () => { active = false; };
  }, [loadMapping, snapshot.id, exam.rubricRevision, currentRevisionKey]);

  useEffect(() => {
    let active = true;
    mappingProposalApi
      .list(submission.id, snapshot.contentHash)
      .then((res) => {
        if (active) setProposal(res.latest);
      })
      .catch(() => {
        /* proposal optional */
      });
    return () => {
      active = false;
    };
  }, [submission.id, snapshot.contentHash, exam.rubricRevision]);

  const checkedCount = draft.filter(
    (item) => item.noAnswer || item.selectorKind === "whole_document" || item.spans.length > 0,
  ).length;

  const unassignedPreview = useMemo(() => {
    const covered = draft
      .flatMap((item) => item.spans.map((span) => [span.start, span.end] as const))
      .sort((a, b) => a[0] - b[0]);
    const points = Array.from(markdown);
    const gaps: { start: number; end: number; text: string }[] = [];
    let cursor = 0;
    for (const [start, end] of covered) {
      if (start > cursor) {
        gaps.push({ start: cursor, end: start, text: points.slice(cursor, start).join("") });
      }
      cursor = Math.max(cursor, end);
    }
    if (cursor < points.length) {
      gaps.push({ start: cursor, end: points.length, text: points.slice(cursor).join("") });
    }
    return gaps.filter((gap) => gap.text.trim().length > 0);
  }, [draft, markdown]);

  async function requestProposal(useLlm = false) {
    if (!proposalEnabled || !approved || !exam.rubricRevision || proposing) return;
    setProposing(true);
    setMessage("");
    try {
      const created = await mappingProposalApi.propose(
        submission.id,
        {
          documentSnapshotId: snapshot.id,
          rubricRevisionId: exam.rubricRevision,
          useLlm,
        },
        crypto.randomUUID(),
      );
      setProposal(created);
      setDraft((current) =>
        current.map((item) => {
          const proposed = created.questions.find((q) => q.questionId === item.questionId);
          if (!proposed || proposed.status !== "proposed" || !proposed.spans.length) {
            return item;
          }
          return {
            ...item,
            selectorKind: "spans",
            noAnswer: false,
            overlapConfirmed: false,
            spans: proposed.spans.map(({ start, end, text }) => ({ start, end, text })),
          };
        }),
      );
      const unresolvedCount = created.questions.filter((q) => q.status === "unresolved").length;
      setMessage(
        unresolvedCount > 0
          ? `Đã điền gợi ý cho ${created.questions.length - unresolvedCount}/${created.questions.length} câu; còn ${unresolvedCount} câu chưa rõ cần bạn kiểm tra hoặc gán tay.`
          : `Đã điền gợi ý gán cho ${created.questions.length}/${created.questions.length} câu. Hãy kiểm tra trước khi lưu.`,
      );
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "Không tạo được gợi ý gán câu.");
    } finally {
      setProposing(false);
    }
  }

  const firstQuestionId = exam.questions[0]?.id ?? "";
  const selectedQuestionExists = exam.questions.some((question) => question.id === questionId);
  useEffect(() => {
    if (!selectedQuestionExists) {
      setQuestionId(firstQuestionId);
    }
  }, [selectedQuestionExists, firstQuestionId, questionId]);

  const hasChanges = JSON.stringify(draft) !== JSON.stringify(initialDraft(exam, answerSets, snapshot));
  useEffect(() => {
    if (!mappingLoaded || (!hasChanges && !previouslyDirty.current)) return;
    previouslyDirty.current = hasChanges;
    saveMapping(
      {
        snapshotId: snapshot.id,
        rubricRevision: exam.rubricRevision ?? null,
        answerSetRevision: currentRevisionKey,
        mapping: draft,
        dirty: hasChanges,
      },
      {
        documentSnapshotId: snapshot.id,
        documentContentHash: snapshot.contentHash,
        rubricRevisionId: exam.rubricRevision ?? null,
        rubricRevisionHash: exam.rubricRevisionHash ?? null,
        answerSetRevisionId: answerSets?.currentRevisionId ?? null,
      },
    );
  }, [mappingLoaded, hasChanges, saveMapping, snapshot.id, snapshot.contentHash, exam.rubricRevision, exam.rubricRevisionHash, answerSets?.currentRevisionId, currentRevisionKey, draft]);

  useEffect(() => {
    onDirtyChange?.(hasChanges || mappingPersistence.hasUnsynced);
    return () => onDirtyChange?.(false);
  }, [hasChanges, mappingPersistence.hasUnsynced, onDirtyChange]);

  const active = draft.find((item) => item.questionId === questionId);
  const overlappingQuestionIds = useMemo(() => {
    const overlaps = new Set<string>();
    const ranges = draft.flatMap((item) => item.spans.map((span) => ({
      questionId: item.questionId,
      start: span.start,
      end: span.end,
    })));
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
  const incomplete = draft.some((item) => !item.noAnswer && item.selectorKind !== "whole_document" && item.spans.length === 0);
  const unconfirmedOverlap = draft.some((item) => overlappingQuestionIds.has(item.questionId) && !item.overlapConfirmed);
  const currentRevision = answerSets?.data.find((item) => item.id === answerSets.currentRevisionId);

  function captureSelection(event: React.SyntheticEvent<HTMLTextAreaElement>) {
    const field = event.currentTarget;
    const start = field.selectionStart;
    const end = field.selectionEnd;
    if (start === end) {
      setSelection(null);
      return;
    }
    const codePointStart = utf16OffsetToCodePoint(markdown, start, "start");
    const codePointEnd = utf16OffsetToCodePoint(markdown, end, "end");
    const points = Array.from(markdown);
    setSelection({ start: codePointStart, end: codePointEnd, text: points.slice(codePointStart, codePointEnd).join("") });
  }

  function addSelection() {
    if (!active || !selection) return;
    const existingSpans = active.selectorKind === "whole_document" ? [] : active.spans;
    const intersects = existingSpans.some((span) => selection.start < span.end && span.start < selection.end);
    if (intersects) {
      setMessage("Đoạn mới chồng lên đoạn đã gán trong cùng câu. Hãy bỏ một đoạn hoặc chọn lại.");
      return;
    }
    setDraft((items) => items.map((item) => item.questionId === questionId
      ? {
          ...item,
          selectorKind: "spans",
          noAnswer: false,
          overlapConfirmed: false,
          spans: [...existingSpans, selection].sort((left, right) => left.start - right.start),
        }
      : item));
    setSelection(null);
    setMessage("");
  }

  function markNoAnswer(id: string) {
    setDraft((items) => items.map((item) => item.questionId === id
      ? { ...item, selectorKind: "no_answer", noAnswer: true, spans: [], overlapConfirmed: false }
      : item));
  }

  function useWholeDocument() {
    if (exam.questions.length !== 1) return;
    setDraft((items) => items.map((item) => item.questionId === questionId
      ? {
          ...item,
          selectorKind: "whole_document",
          noAnswer: false,
          spans: [{ start: 0, end: Array.from(markdown).length, text: markdown }],
          overlapConfirmed: false,
        }
      : item));
  }

  function confirmOverlap(id: string, checked: boolean) {
    setDraft((items) => items.map((item) => item.questionId === id
      ? { ...item, overlapConfirmed: checked }
      : item));
  }

  async function save() {
    if (!approved || !exam.rubricRevision || incomplete || unconfirmedOverlap || saving) return;
    const questions: AnswerSetQuestionInput[] = draft.map((item) => ({
      questionId: item.questionId,
      ...(item.selectorKind === "whole_document" ? { selectorKind: "whole_document" as const } : {}),
      spans: item.noAnswer || item.selectorKind === "whole_document"
        ? []
        : item.spans.map(({ start, end }) => ({ start, end })),
      noAnswer: item.noAnswer,
      overlapConfirmed: overlappingQuestionIds.has(item.questionId) && item.overlapConfirmed,
    }));
    await onSave(questions);
    mappingPersistence.clearLocal();
  }

  return (
    <section className="panel space-y-4" aria-labelledby="answer-mapping-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">Bước 4 / Gán câu</p>
          <h2 id="answer-mapping-title">Phân đoạn bài làm theo rubric</h2>
          <p className="muted mt-1 text-sm">Chọn trên Markdown đã duyệt. Vị trí lưu theo Unicode code point của snapshot, không theo preview HTML.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-800">
            Đã kiểm tra {checkedCount}/{exam.questions.length} câu
          </span>
          {proposalEnabled && <button
            type="button"
            className="btn text-xs"
            disabled={!approved || !exam.rubricRevision || proposing || !mappingLoaded}
            onClick={() => void requestProposal(false)}
          >
            {proposing ? "Đang gợi ý…" : "Gợi ý gán câu tự động"}
          </button>}
          {currentRevision && <span className="rounded-full bg-emerald-50 px-3 py-1 text-sm text-emerald-800">Đã lưu mapping r{currentRevision.revisionNumber}</span>}
        </div>
      </div>

      {proposal?.stale && (
        <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950">
          Văn bản hoặc rubric đã thay đổi — đề xuất gán câu trước đó không còn hiệu lực. Hãy bấm “Gợi ý gán câu tự động” để tạo đề xuất mới hoặc gán thủ công.
        </p>
      )}

      {!approved && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Cần duyệt văn bản hiện tại trước khi gán câu.</p>}
      {!exam.rubricRevision && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Kỳ thi chưa có rubric revision hợp lệ.</p>}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(280px,0.8fr)]">
        <div className="space-y-2">
          <label className="field" htmlFor="approved-answer-text">Văn bản đã duyệt
            <textarea
              id="approved-answer-text"
              aria-label="Văn bản đã duyệt để gán câu"
              className="min-h-72 w-full resize-y rounded-lg border border-slate-300 p-3 font-mono text-sm leading-6"
              value={markdown}
              readOnly
              onSelect={captureSelection}
            />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <label className="field min-w-48 flex-1" htmlFor="answer-mapping-question">Câu đang gán
              <select id="answer-mapping-question" value={questionId} onChange={(event) => setQuestionId(event.target.value)}>
                {exam.questions.map((question) => <option key={question.id} value={question.id}>Câu {question.number}: {question.prompt}</option>)}
              </select>
            </label>
            <button className="btn" disabled={!selection || !approved || !mappingLoaded} onClick={addSelection}>Thêm đoạn đã chọn</button>
          </div>
          {selection && <p aria-live="polite" className="rounded bg-blue-50 p-2 text-xs text-blue-900">Đoạn sẽ gán: “{selection.text.slice(0, 140)}{selection.text.length > 140 ? "…" : ""}” · [{selection.start}, {selection.end})</p>}
          {unassignedPreview.length > 0 && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
              <strong className="block">Phần văn bản chưa gán ({unassignedPreview.length} đoạn):</strong>
              <ul className="mt-1 space-y-1">
                {unassignedPreview.slice(0, 5).map((gap) => (
                  <li key={`${gap.start}-${gap.end}`} className="font-mono">
                    [{gap.start}, {gap.end}): {gap.text.slice(0, 120)}{gap.text.length > 120 ? "…" : ""}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="space-y-3">
          {exam.questions.map((question) => {
            const item = draft.find((candidate) => candidate.questionId === question.id);
            if (!item) return null;
            const overlapping = overlappingQuestionIds.has(question.id);
            return (
              <article key={question.id} className="rounded-xl border p-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div><h3 className="font-semibold">Câu {question.number}</h3><p className="muted text-sm">{question.prompt}</p></div>
                  <span className="text-xs text-slate-500">{item.noAnswer ? "Đã xác nhận bỏ trống" : item.selectorKind === "whole_document" ? "Toàn bộ văn bản" : `${item.spans.length} đoạn`}</span>
                </div>
                <ul className="mt-2 space-y-2">
                  {item.spans.map((span, index) => {
                    const propSpan = proposal?.questions
                      .find((q) => q.questionId === question.id)
                      ?.spans.find((s) => s.start === span.start && s.end === span.end);
                    return (
                      <li key={`${span.start}-${span.end}`} className="flex items-start gap-2 rounded bg-slate-50 p-2 text-xs">
                        <span className="min-w-0 flex-1">[{span.start}, {span.end}) · {span.text.slice(0, 180)}{span.text.length > 180 ? "…" : ""}</span>
                        {propSpan?.page && onOpenPage && (
                          <button type="button" className="text-blue-700 underline" onClick={() => onOpenPage(propSpan.page!)}>
                            Trang {propSpan.page}
                          </button>
                        )}
                        <button className="text-red-700 underline" disabled={!approved || !mappingLoaded} aria-label={`Bỏ đoạn ${index + 1} của câu ${question.number}`} onClick={() => setDraft((items) => items.map((candidate) => candidate.questionId === question.id
                          ? { ...candidate, selectorKind: "spans", spans: candidate.spans.filter((_, spanIndex) => spanIndex !== index) }
                          : candidate))}>Bỏ</button>
                      </li>
                    );
                  })}
                </ul>
                {item.noAnswer && <p className="mt-2 rounded bg-slate-50 p-2 text-sm">Người chấm đã xác nhận câu này không có bài làm; đề xuất 0 điểm sẽ không cần gọi model.</p>}
                {overlapping && <label className="mt-3 flex items-start gap-2 rounded bg-amber-50 p-2 text-sm text-amber-950">
                  <input type="checkbox" checked={item.overlapConfirmed} disabled={!approved || !mappingLoaded} onChange={(event) => confirmOverlap(question.id, event.target.checked)} />
                  <span>Các đoạn của câu này chồng với câu khác; xác nhận dùng chung đoạn.</span>
                </label>}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn" disabled={!approved || !mappingLoaded} onClick={() => markNoAnswer(question.id)}>Xác nhận không có bài làm</button>
                  {exam.questions.length === 1 && <button className="btn" disabled={!approved || !mappingLoaded} onClick={useWholeDocument}>Dùng toàn bộ văn bản</button>}
                </div>
              </article>
            );
          })}
        </div>
      </div>

      {mappingPersistence.status && <p role="status" className="text-sm text-slate-600">{mappingPersistence.status === "Đã tự lưu" ? "Đã tự lưu phân đoạn" : mappingPersistence.status}</p>}
      <DraftConflictBanner
        hasConflict={Boolean(mappingPersistence.conflict)}
        hasUnsynced={mappingPersistence.hasUnsynced}
        busy={saving}
        onKeepLocal={() => { void mappingPersistence.resolveConflict("keep_local"); }}
        onUseRemote={() => {
          void mappingPersistence.resolveConflict("use_remote").then((remote) => {
            if (remote?.mapping && Array.isArray(remote.mapping)) {
              setDraft(remote.mapping);
            }
          });
        }}
        onClearLocal={() => mappingPersistence.clearLocal()}
      />
      {message && <p role="alert" className="rounded bg-amber-50 p-2 text-sm text-amber-900">{message}</p>}
      {incomplete && <p role="status" className="text-sm text-amber-900">Mỗi câu cần ít nhất một đoạn hoặc được xác nhận không có bài làm.</p>}
      {unconfirmedOverlap && <p role="status" className="text-sm text-amber-900">Xác nhận overlap ở tất cả câu dùng chung đoạn trước khi lưu.</p>}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3">
        <p className="muted text-xs">Bài {submission.studentId} · snapshot {snapshot.id.slice(0, 8)} · {snapshot.contentHash.slice(0, 12)}…</p>
        <button className="btn-primary" disabled={!approved || !mappingLoaded || !exam.rubricRevision || incomplete || unconfirmedOverlap || saving} onClick={() => void save()}>
          {saving ? "Đang lưu…" : "Lưu mapping revision"}
        </button>
      </div>
    </section>
  );
}
