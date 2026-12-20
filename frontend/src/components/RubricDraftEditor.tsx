import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type {
  GeneratedCriterion,
  GeneratedRubric,
  GeneratedRubricQuestion,
  ReferenceEvidenceItem,
  RubricIssue,
} from "../types/web";
import {
  draftIssues,
  formatScore,
  nextCriterionId,
  parseDraftJson,
  questionDeltaUnits,
  questionTotalUnits,
  toUploadJson,
} from "../utils/rubricDraft";

const MarkdownPreview = lazy(() => import("./MarkdownPreview"));

function locatorText(item: ReferenceEvidenceItem) {
  if (item.locator.kind === "pdfPage") {
    return `Trang ${item.locator.page}${item.locator.section ? ` · ${item.locator.section}` : ""}`;
  }
  return item.locator.section || "Mục tài liệu";
}

export default function RubricDraftEditor({
  draft,
  examMaxScore,
  backendIssues,
  usedReferences = false,
  referenceEvidence = {},
  criterionEvidence = {},
  disabled,
  onChange,
  onJsonErrorChange,
}: {
  draft: GeneratedRubric;
  examMaxScore: number;
  backendIssues: RubricIssue[];
  usedReferences?: boolean;
  referenceEvidence?: Record<string, ReferenceEvidenceItem[]>;
  criterionEvidence?: Record<string, Record<string, string[]>>;
  disabled: boolean;
  onChange: (next: GeneratedRubric) => void;
  onJsonErrorChange?: (hasError: boolean) => void;
}) {
  const [previewMap, setPreviewMap] = useState<Record<string, boolean>>({});
  const [criteriaOpenMap, setCriteriaOpenMap] = useState<Record<string, boolean>>({});
  const [jsonInput, setJsonInput] = useState(() => toUploadJson(draft));
  const [jsonError, setJsonError] = useState("");
  const fromJsonEdit = useRef(false);

  useEffect(() => {
    if (fromJsonEdit.current) {
      fromJsonEdit.current = false;
      return;
    }
    setJsonInput(toUploadJson(draft));
    setJsonError("");
    onJsonErrorChange?.(false);
  }, [draft, onJsonErrorChange]);

  function removeQuestion(questionId: string) {
    onChange({
      questions: draft.questions.filter((q) => q.id !== questionId),
    });
  }

  function updateQuestion(questionId: string, updater: (q: GeneratedRubricQuestion) => GeneratedRubricQuestion) {
    onChange({
      questions: draft.questions.map((q) => (q.id === questionId ? updater(q) : q)),
    });
  }

  function updateCriterion(
    questionId: string,
    index: number,
    patch: Partial<GeneratedCriterion>,
  ) {
    updateQuestion(questionId, (q) => ({
      ...q,
      criteria: q.criteria.map((c, idx) => (idx === index ? { ...c, ...patch } : c)),
    }));
  }

  function removeCriterion(questionId: string, index: number) {
    updateQuestion(questionId, (q) => ({
      ...q,
      criteria: q.criteria.filter((_, idx) => idx !== index),
    }));
  }

  function addCriterion(questionId: string) {
    updateQuestion(questionId, (q) => {
      const delta = questionDeltaUnits(q);
      const suggested = delta !== null && delta < 0 ? Number((-delta / 10_000).toFixed(4)) : 1;
      return {
        ...q,
        criteria: [...q.criteria, { id: nextCriterionId(q), description: "", maxScore: suggested }],
      };
    });
  }

  function handleJsonChange(text: string) {
    setJsonInput(text);
    const parsed = parseDraftJson(text);
    if (parsed.draft) {
      setJsonError("");
      onJsonErrorChange?.(false);
      fromJsonEdit.current = true;
      onChange(parsed.draft);
    } else {
      setJsonError(parsed.error);
      onJsonErrorChange?.(true);
    }
  }

  const issues = draftIssues(draft, examMaxScore);
  const hadBackendIssues = backendIssues.length > 0 && issues.length > 0;

  return (
    <div className="space-y-4">
      {issues.length > 0 && (
        <div role="alert" className="space-y-1 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900">
          <p className="font-semibold">
            {hadBackendIssues
              ? "Bản nháp LLM có điểm chưa hợp lệ — chỉnh trực tiếp bên dưới trước khi duyệt:"
              : "Cần sửa các mục sau trước khi duyệt:"}
          </p>
          <ul className="list-disc pl-5">
            {issues.map((issue, idx) => (
              <li key={`${issue.code}-${issue.questionId ?? "all"}-${issue.criterionId ?? idx}`}>
                {issue.detail} <span className="font-mono text-xs opacity-75">({issue.code})</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {draft.questions.map((q) => {
        const delta = questionDeltaUnits(q);
        const totalUnits = questionTotalUnits(q);
        const qIssues = issues.filter((issue) => issue.questionId === q.id);
        const balanced = delta === 0 && qIssues.length === 0;
        const previewOpen = Boolean(previewMap[q.id]);
        const criteriaOpen = Boolean(criteriaOpenMap[q.id]);

        return (
          <article key={q.id} className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <h3 className="font-semibold">
                  Câu {q.number} <span className="muted text-xs font-normal">({q.id} · tối đa {q.maxScore} điểm)</span>
                </h3>
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                    balanced
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-red-200 bg-red-50 text-red-900"
                  }`}
                >
                  {delta === null
                    ? "Điểm không hợp lệ"
                    : delta === 0
                      ? `Khớp ${q.maxScore} điểm`
                      : delta < 0
                        ? `Thiếu ${formatScore(-delta)} điểm`
                        : `Dư ${formatScore(delta)} điểm`}
                </span>
                <button
                  type="button"
                  className="text-xs text-red-700 underline disabled:opacity-50"
                  disabled={disabled || draft.questions.length <= 1}
                  aria-label={`Xóa câu ${q.number}`}
                  onClick={() => removeQuestion(q.id)}
                >
                  Xóa câu {q.number}
                </button>
              </div>
            </div>

            <div className="rounded bg-slate-50 p-3 text-sm text-slate-700 whitespace-pre-wrap break-words">
              {q.prompt}
            </div>

            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="text-sm font-medium" htmlFor={`draft-answer-${q.id}`}>
                  Đáp án chuẩn câu {q.number}
                </label>
                <button
                  type="button"
                  className="text-xs text-blue-700 underline"
                  onClick={() => setPreviewMap((prev) => ({ ...prev, [q.id]: !prev[q.id] }))}
                >
                  {previewOpen ? "Ẩn xem trước" : "Xem trước công thức"}
                </button>
              </div>
              <textarea
                id={`draft-answer-${q.id}`}
                rows={4}
                maxLength={4000}
                disabled={disabled}
                value={q.answer}
                onChange={(event) => updateQuestion(q.id, (cur) => ({ ...cur, answer: event.target.value }))}
                className="w-full rounded-lg border border-slate-300 p-2.5 text-sm"
              />
              {previewOpen && (
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
                  <Suspense fallback={<p className="muted">Đang hiển thị công thức…</p>}>
                    <MarkdownPreview markdown={q.answer || "(Chưa có đáp án)"} />
                  </Suspense>
                </div>
              )}
            </div>

            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  className="btn text-xs"
                  aria-expanded={criteriaOpen}
                  onClick={() => setCriteriaOpenMap((prev) => ({ ...prev, [q.id]: !prev[q.id] }))}
                >
                  {criteriaOpen ? `Ẩn tiêu chí chấm (${q.criteria.length})` : `Hiện tiêu chí chấm (${q.criteria.length})`}
                </button>
                {criteriaOpen && (
                  <button
                    type="button"
                    className="btn text-xs"
                    disabled={disabled || q.criteria.length >= 100}
                    onClick={() => addCriterion(q.id)}
                  >
                    + Thêm tiêu chí
                  </button>
                )}
              </div>

              {criteriaOpen && (
                <div className="space-y-2">
                  {q.criteria.map((c, idx) => {
                    const evidenceIds = criterionEvidence[q.id]?.[c.id] ?? [];
                    const questionRefs = referenceEvidence[q.id] ?? [];
                    const evidenceItems = evidenceIds
                      .map((chunkId) => questionRefs.find((item) => item.chunkId === chunkId))
                      .filter((item): item is ReferenceEvidenceItem => Boolean(item));
                    return (
                    <div
                      key={`${q.id}-crit-${idx}`}
                      className="space-y-2 rounded-lg border border-slate-200 bg-slate-50/70 p-2.5"
                    >
                      <div className="grid gap-2 sm:grid-cols-[110px_minmax(0,1fr)_110px_auto] sm:items-start">
                        <div className="min-w-0">
                          <label className="block text-xs text-slate-500">Mã</label>
                          <input
                            aria-label={`Mã tiêu chí ${idx + 1} câu ${q.number}`}
                            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono text-xs"
                            disabled={disabled}
                            value={c.id}
                            maxLength={80}
                            onChange={(event) => updateCriterion(q.id, idx, { id: event.target.value })}
                          />
                        </div>
                        <div className="min-w-0">
                          <label className="block text-xs text-slate-500">Mô tả tiêu chí</label>
                          <textarea
                            aria-label={`Mô tả tiêu chí ${idx + 1} câu ${q.number}`}
                            rows={2}
                            maxLength={4000}
                            disabled={disabled}
                            value={c.description}
                            onChange={(event) => updateCriterion(q.id, idx, { description: event.target.value })}
                            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                          />
                        </div>
                        <div className="min-w-0">
                          <label className="block text-xs text-slate-500">Điểm</label>
                          <input
                            aria-label={`Điểm tiêu chí ${idx + 1} câu ${q.number}`}
                            type="number"
                            step="0.0001"
                            min="0"
                            max={examMaxScore}
                            disabled={disabled}
                            value={Number.isFinite(c.maxScore) ? c.maxScore : ""}
                            onChange={(event) => {
                              const raw = event.target.value;
                              updateCriterion(q.id, idx, {
                                maxScore: raw === "" ? Number.NaN : Number(raw),
                              });
                            }}
                            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                          />
                        </div>
                        <div className="flex items-end sm:pt-4">
                          <button
                            type="button"
                            aria-label={`Xóa tiêu chí ${c.id || idx + 1} câu ${q.number}`}
                            disabled={disabled}
                            onClick={() => removeCriterion(q.id, idx)}
                            className="text-xs text-red-700 underline"
                          >
                            Xóa
                          </button>
                        </div>
                      </div>
                      {usedReferences && (
                        evidenceItems.length > 0 ? (
                          <details className="rounded border border-slate-200 bg-white p-2 text-xs">
                            <summary className="cursor-pointer font-medium text-blue-800">
                              Căn cứ ({evidenceItems.length})
                            </summary>
                            <div className="mt-2 space-y-2">
                              {evidenceItems.map((item) => (
                                <div key={item.chunkId} className="space-y-1 border-l-2 border-blue-300 pl-2">
                                  <p>
                                    <strong>{item.sourceName}</strong> · {locatorText(item)}
                                  </p>
                                  <p className="text-slate-700">{item.snippet}</p>
                                  <a
                                    className="text-blue-700 underline"
                                    href={item.downloadUrl}
                                    target="_blank"
                                    rel="noreferrer"
                                  >
                                    Mở tài liệu
                                  </a>
                                </div>
                              ))}
                            </div>
                          </details>
                        ) : (
                          <p className="text-xs text-slate-500">Không dựa trên tài liệu</p>
                        )
                      )}
                    </div>
                  );})}
                </div>
              )}
            </div>

            <div
              className={`flex flex-wrap items-center justify-between gap-2 rounded border px-3 py-2 text-xs font-medium ${
                balanced
                  ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                  : "border-red-200 bg-red-50 text-red-900"
              }`}
            >
              <span>
                Tổng điểm tiêu chí câu {q.number}: {formatScore(totalUnits)} / {q.maxScore}
              </span>
              {!balanced && delta !== null && delta !== 0 && (
                <span>{delta < 0 ? `Còn thiếu ${formatScore(-delta)} điểm` : `Đang dư ${formatScore(delta)} điểm`}</span>
              )}
            </div>
          </article>
        );
      })}

      <details className="rounded-lg border border-slate-200 p-3">
        <summary className="cursor-pointer text-sm font-medium">Chỉnh JSON nâng cao</summary>
        <div className="mt-3 space-y-2">
          {jsonError && (
            <p role="alert" className="rounded bg-red-50 p-2 text-xs text-red-800">
              {jsonError}
            </p>
          )}
          <label className="field">
            Rubric JSON đề xuất
            <textarea
              aria-label="Rubric JSON đề xuất"
              className="font-mono text-xs"
              rows={12}
              value={jsonInput}
              disabled={disabled}
              onChange={(event) => handleJsonChange(event.target.value)}
            />
          </label>
        </div>
      </details>
    </div>
  );
}
