import { useEffect, useMemo, useRef, useState } from "react";
import { utf16OffsetToCodePoint } from "../api/examApi";
import type {
  AnswerSetList,
  AnswerSetQuestionInput,
  Exam,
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
  onSave: (questions: AnswerSetQuestionInput[]) => Promise<void>;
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
}: Props) {
  const markdown = snapshot.markdown ?? "";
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

  const firstQuestionId = exam.questions[0]?.id ?? "";
  const selectedQuestionExists = exam.questions.some((question) => question.id === questionId);
  useEffect(() => {
    if (!selectedQuestionExists) {
      setQuestionId(firstQuestionId);
    }
  }, [selectedQuestionExists, firstQuestionId, questionId]);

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
  }

  return (
    <section className="panel space-y-4" aria-labelledby="answer-mapping-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="eyebrow">Bước 4 / Gán câu</p>
          <h2 id="answer-mapping-title">Phân đoạn bài làm theo rubric</h2>
          <p className="muted mt-1 text-sm">Chọn trên Markdown đã duyệt. Vị trí lưu theo Unicode code point của snapshot, không theo preview HTML.</p>
        </div>
        {currentRevision && <span className="rounded-full bg-emerald-50 px-3 py-1 text-sm text-emerald-800">Đã lưu mapping r{currentRevision.revisionNumber}</span>}
      </div>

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
            <button className="btn" disabled={!selection || !approved} onClick={addSelection}>Thêm đoạn đã chọn</button>
          </div>
          {selection && <p aria-live="polite" className="rounded bg-blue-50 p-2 text-xs text-blue-900">Đoạn sẽ gán: “{selection.text.slice(0, 140)}{selection.text.length > 140 ? "…" : ""}” · [{selection.start}, {selection.end})</p>}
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
                  {item.spans.map((span, index) => <li key={`${span.start}-${span.end}`} className="flex items-start gap-2 rounded bg-slate-50 p-2 text-xs">
                    <span className="min-w-0 flex-1">[{span.start}, {span.end}) · {span.text.slice(0, 180)}{span.text.length > 180 ? "…" : ""}</span>
                    <button className="text-red-700 underline" disabled={!approved} aria-label={`Bỏ đoạn ${index + 1} của câu ${question.number}`} onClick={() => setDraft((items) => items.map((candidate) => candidate.questionId === question.id
                      ? { ...candidate, selectorKind: "spans", spans: candidate.spans.filter((_, spanIndex) => spanIndex !== index) }
                      : candidate))}>Bỏ</button>
                  </li>)}
                </ul>
                {item.noAnswer && <p className="mt-2 rounded bg-slate-50 p-2 text-sm">Người chấm đã xác nhận câu này không có bài làm; đề xuất 0 điểm sẽ không cần gọi model.</p>}
                {overlapping && <label className="mt-3 flex items-start gap-2 rounded bg-amber-50 p-2 text-sm text-amber-950">
                  <input type="checkbox" checked={item.overlapConfirmed} disabled={!approved} onChange={(event) => confirmOverlap(question.id, event.target.checked)} />
                  <span>Các đoạn của câu này chồng với câu khác; xác nhận dùng chung đoạn.</span>
                </label>}
                <div className="mt-3 flex flex-wrap gap-2">
                  <button className="btn" disabled={!approved} onClick={() => markNoAnswer(question.id)}>Xác nhận không có bài làm</button>
                  {exam.questions.length === 1 && <button className="btn" disabled={!approved} onClick={useWholeDocument}>Dùng toàn bộ văn bản</button>}
                </div>
              </article>
            );
          })}
        </div>
      </div>

      {message && <p role="alert" className="rounded bg-amber-50 p-2 text-sm text-amber-900">{message}</p>}
      {incomplete && <p role="status" className="text-sm text-amber-900">Mỗi câu cần ít nhất một đoạn hoặc được xác nhận không có bài làm.</p>}
      {unconfirmedOverlap && <p role="status" className="text-sm text-amber-900">Xác nhận overlap ở tất cả câu dùng chung đoạn trước khi lưu.</p>}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3">
        <p className="muted text-xs">Bài {submission.studentId} · snapshot {snapshot.id.slice(0, 8)} · {snapshot.contentHash.slice(0, 12)}…</p>
        <button className="btn-primary" disabled={!approved || !exam.rubricRevision || incomplete || unconfirmedOverlap || saving} onClick={() => void save()}>
          {saving ? "Đang lưu…" : "Lưu mapping revision"}
        </button>
      </div>
    </section>
  );
}
