import { useCallback, useEffect, useState } from "react";
import { examPreparationApi } from "../api/examPreparation";
import type { GenerationQuestion, PreparationRun, PreparationSource } from "../types/web";
import { splitExamText } from "../utils/examText";
import { groupPreparationIssuesByQuestion } from "../utils/workflowMessages";
import { ErrorMessage } from "./Feedback";

export default function ExamPreparationPanel({
  examId,
  examMaxScore,
  examText,
  answerText,
  questions,
  useReferences,
  disabled,
  onChangeExamText,
  onChangeAnswerText,
  onLoadTextFile,
  onApplyQuestions,
  onRubricGenerated,
}: {
  examId: string;
  examMaxScore: number;
  examText: string;
  answerText: string;
  questions: GenerationQuestion[];
  useReferences: boolean;
  disabled: boolean;
  onChangeExamText: (text: string) => void;
  onChangeAnswerText: (text: string) => void;
  onLoadTextFile: (file: File | undefined, field: "examText" | "answerText") => Promise<void>;
  onApplyQuestions: (next: GenerationQuestion[]) => void;
  onRubricGenerated: (rubricGenerationRunId: string, parsedQuestions: GenerationQuestion[]) => Promise<void>;
}) {
  const [tab, setTab] = useState<"paste" | "upload">("paste");
  const [sources, setSources] = useState<PreparationSource[]>([]);
  const [uploadRole, setUploadRole] = useState<"exam" | "answer" | "combined">("exam");
  const [prepRun, setPrepRun] = useState<PreparationRun | null>(null);
  const [importIssues, setImportIssues] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    examPreparationApi
      .listSources(examId)
      .then((res) => {
        if (active) setSources(res.data);
      })
      .catch(() => {
        /* ignore initial load error */
      });
    return () => {
      active = false;
    };
  }, [examId]);

  const applyPrepResult = useCallback(
    async (updated: PreparationRun) => {
      if (updated.status === "running") return;
      const mapped: GenerationQuestion[] = updated.questions.map((q) => ({
        id: q.id,
        number: q.number,
        prompt: q.prompt,
        maxScore: q.maxScore ?? 0,
        answer: q.answer || "",
      }));
      if (mapped.length) onApplyQuestions(mapped);
      if (updated.status === "complete" && updated.rubricGenerationRunId) {
        await onRubricGenerated(updated.rubricGenerationRunId, mapped);
      }
    },
    [onApplyQuestions, onRubricGenerated],
  );

  useEffect(() => {
    if (!prepRun || prepRun.status !== "running") return;
    let active = true;
    const timer = window.setTimeout(() => {
      examPreparationApi
        .getPreparationRun(examId, prepRun.id)
        .then(async (updated) => {
          if (!active) return;
          if (updated.status !== "running") {
            await applyPrepResult(updated);
          }
          if (active) setPrepRun(updated);
        })
        .catch((cause: unknown) => {
          if (active) setError(cause instanceof Error ? cause.message : "Không đọc được tiến trình phân tích đề.");
        });
    }, 600);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [examId, prepRun, applyPrepResult]);

  async function handleFileUpload(file?: File) {
    if (!file || busy) return;
    setBusy(true);
    setError("");
    try {
      const created = await examPreparationApi.uploadSource(examId, uploadRole, file, crypto.randomUUID());
      setSources((cur) => [created, ...cur.filter((item) => item.id !== created.id)]);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không trích xuất được tài liệu.");
    } finally {
      setBusy(false);
    }
  }

  async function removeSource(sourceId: string) {
    if (busy) return;
    setBusy(true);
    try {
      await examPreparationApi.deleteSource(examId, sourceId);
      setSources((cur) => cur.filter((s) => s.id !== sourceId));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không xóa được tệp nguồn.");
    } finally {
      setBusy(false);
    }
  }

  async function runAnalyzeAndGenerate(useEditedQuestions = false) {
    if (busy || disabled) return;
    setBusy(true);
    setError("");
    try {
      const started = await examPreparationApi.startPreparationRun(
        examId,
        {
          sourceIds: sources.map((s) => s.id),
          examText,
          answerText,
          ...(useEditedQuestions
            ? {
                questions: questions.map((q) => ({
                  id: q.id,
                  number: q.number,
                  prompt: q.prompt,
                  maxScore: q.maxScore > 0 ? q.maxScore : null,
                  answer: q.answer,
                })),
              }
            : {}),
          autoGenerateRubric: true,
          useReferences,
        },
        crypto.randomUUID(),
      );
      const initial = await examPreparationApi.getPreparationRun(examId, started.preparationRunId);
      setPrepRun(initial);
      if (initial.status !== "running") {
        await applyPrepResult(initial);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không khởi động được phân tích đề.");
    } finally {
      setBusy(false);
    }
  }

  function splitQuestion(index: number) {
    const target = questions[index];
    const parts = target.prompt.split(/\n{2,}/).filter((p) => p.trim());
    if (parts.length < 2) {
      const lines = target.prompt.split("\n").filter((p) => p.trim());
      if (lines.length < 2) return;
      const mid = Math.ceil(lines.length / 2);
      parts.splice(0, parts.length, lines.slice(0, mid).join("\n"), lines.slice(mid).join("\n"));
    }
    const next = [
      ...questions.slice(0, index),
      { ...target, prompt: parts[0] },
      { id: `q${questions.length + 1}_split`, number: target.number + 1, prompt: parts.slice(1).join("\n\n"), maxScore: 0, answer: "" },
      ...questions.slice(index + 1),
    ].map((q, i) => ({ ...q, number: i + 1 }));
    onApplyQuestions(next);
  }

  function mergeWithNext(index: number) {
    if (index + 1 >= questions.length) return;
    const current = questions[index];
    const nextItem = questions[index + 1];
    const merged: GenerationQuestion = {
      ...current,
      prompt: `${current.prompt}\n${nextItem.prompt}`.trim(),
      answer: [current.answer, nextItem.answer].filter(Boolean).join("\n"),
      maxScore: Number((current.maxScore + nextItem.maxScore).toFixed(4)),
    };
    const next = [...questions.slice(0, index), merged, ...questions.slice(index + 2)].map((q, i) => ({ ...q, number: i + 1 }));
    onApplyQuestions(next);
  }

  function moveQuestion(index: number, delta: -1 | 1) {
    const target = index + delta;
    if (target < 0 || target >= questions.length) return;
    const copy = [...questions];
    [copy[index], copy[target]] = [copy[target], copy[index]];
    onApplyQuestions(copy.map((q, i) => ({ ...q, number: i + 1 })));
  }

  const hasInputs = Boolean(examText.trim() || sources.length);
  const totalScore = questions.reduce((sum, q) => sum + (Number.isFinite(q.maxScore) ? q.maxScore : 0), 0);

  return (
    <details className="rounded-lg border border-slate-200 p-3">
      <summary className="cursor-pointer font-semibold">Dán toàn bộ đề và đáp án</summary>
      <div className="mt-3 space-y-4">
        <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2" role="tablist" aria-label="Cách nhập đề và đáp án">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "paste"}
            className={`rounded px-3 py-1.5 text-sm ${tab === "paste" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
            onClick={() => setTab("paste")}
          >
            Dán văn bản
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "upload"}
            className={`rounded px-3 py-1.5 text-sm ${tab === "upload" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
            onClick={() => setTab("upload")}
          >
            Tải tài liệu (PDF / Word / TXT / MD)
          </button>
        </div>

        <ErrorMessage message={error} />

        {tab === "paste" ? (
          <div className="space-y-3">
            <p className="muted text-sm">
              Ghi mỗi câu trên dòng mới, ví dụ “Câu 1 (2 điểm): …”. Hãy kiểm tra các câu và điểm sau khi tách.
            </p>
            <label className="field">
              Tệp đề (TXT hoặc Markdown)
              <input
                type="file"
                accept=".txt,.md,text/plain,text/markdown"
                onChange={(event) => {
                  void onLoadTextFile(event.target.files?.[0], "examText");
                  event.currentTarget.value = "";
                }}
              />
            </label>
            <label className="field">
              Toàn bộ đề
              <textarea rows={5} value={examText} onChange={(event) => onChangeExamText(event.target.value)} />
            </label>
            <label className="field">
              Tệp đáp án (TXT hoặc Markdown)
              <input
                type="file"
                accept=".txt,.md,text/plain,text/markdown"
                onChange={(event) => {
                  void onLoadTextFile(event.target.files?.[0], "answerText");
                  event.currentTarget.value = "";
                }}
              />
            </label>
            <label className="field">
              Toàn bộ đáp án (tùy chọn)
              <textarea rows={4} value={answerText} onChange={(event) => onChangeAnswerText(event.target.value)} />
            </label>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-end gap-3">
              <label className="field text-sm">
                Vai trò tài liệu
                <select value={uploadRole} onChange={(e) => setUploadRole(e.target.value as "exam" | "answer" | "combined")}>
                  <option value="exam">Đề thi</option>
                  <option value="answer">Đáp án / hướng dẫn</option>
                  <option value="combined">Đề và đáp án chung file</option>
                </select>
              </label>
              <label className="field flex-1 text-sm">
                Chọn tài liệu đề / đáp án (.pdf, .docx, .txt, .md)
                <input
                  type="file"
                  accept=".pdf,.docx,.txt,.md"
                  disabled={busy || disabled}
                  onChange={(event) => {
                    void handleFileUpload(event.target.files?.[0]);
                    event.currentTarget.value = "";
                  }}
                />
              </label>
            </div>
            <p className="muted text-xs">
              Hỗ trợ PDF có text, Word (.docx), TXT và Markdown (tối đa 30 MiB, 100 trang). PDF scan hoặc ảnh thuần sẽ được cảnh báo để đối chiếu.
            </p>
            {sources.length > 0 && (
              <ul className="space-y-2">
                {sources.map((src) => (
                  <li key={src.id} className="rounded-lg border bg-slate-50 p-3 text-xs space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <strong>
                        {src.filename} ({src.role === "exam" ? "Đề" : src.role === "answer" ? "Đáp án" : "Chung"}) · {src.pageCount} trang
                      </strong>
                      <button type="button" className="text-red-700 underline" disabled={busy} onClick={() => void removeSource(src.id)}>
                        Xóa nguồn
                      </button>
                    </div>
                    {src.warnings.map((w) => (
                      <p key={w.code} role="status" className="rounded bg-amber-50 p-2 text-amber-950">
                        {w.detail} ({w.code})
                      </p>
                    ))}
                    <details>
                      <summary className="cursor-pointer text-blue-700 underline">Xem trước nội dung trích xuất</summary>
                      <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap rounded bg-white p-2 font-mono">{src.text}</pre>
                    </details>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn"
            disabled={busy || disabled || !examText.trim()}
            onClick={() => {
              const result = splitExamText(examText, answerText);
              setImportIssues(result.issues);
              if (!result.questions.length) return;
              if (questions.some((q) => q.prompt.trim()) && !window.confirm("Thay danh sách câu hiện tại bằng nội dung vừa tách?")) return;
              onApplyQuestions(result.questions);
            }}
          >
            Tách thành từng câu
          </button>
          <button
            type="button"
            className="btn-primary"
            disabled={busy || disabled || !hasInputs}
            onClick={() => void runAnalyzeAndGenerate(false)}
          >
            {prepRun?.status === "running" ? "Đang phân tích và tạo rubric…" : "Phân tích và tạo rubric nháp"}
          </button>
        </div>

        {!!importIssues.length && (
          <ul role="status" className="list-disc pl-5 text-sm text-amber-900">
            {importIssues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        )}

        {prepRun?.status === "needs_structure_review" && (
          <div role="status" className="space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <p className="font-semibold">Cần kiểm tra cấu trúc câu hỏi trước khi tạo rubric nháp</p>
            <ul className="list-disc pl-5 text-xs space-y-1">
              {groupPreparationIssuesByQuestion(prepRun.issues).map((group) => (
                <li key={group.scope}>
                  <strong>{group.scope}:</strong> {group.items.join(" · ")}
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="text-xs">Tổng điểm hiện tại: {Number(totalScore.toFixed(4))} / {examMaxScore}</span>
              <button type="button" className="btn-primary text-xs" disabled={busy || disabled} onClick={() => void runAnalyzeAndGenerate(true)}>
                Tiếp tục tạo rubric nháp
              </button>
            </div>
          </div>
        )}

        {questions.length > 0 && (
          <div className="flex flex-wrap gap-2 text-xs text-slate-600">
            <span>Thao tác nhanh danh sách câu:</span>
            {questions.map((q, idx) => (
              <span key={q.id} className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5">
                Câu {q.number}
                <button type="button" className="underline" onClick={() => splitQuestion(idx)}>Tách</button>
                {idx + 1 < questions.length && <button type="button" className="underline" onClick={() => mergeWithNext(idx)}>Gộp</button>}
                {idx > 0 && <button type="button" className="underline" onClick={() => moveQuestion(idx, -1)}>↑</button>}
                {idx + 1 < questions.length && <button type="button" className="underline" onClick={() => moveQuestion(idx, 1)}>↓</button>}
              </span>
            ))}
          </div>
        )}
      </div>
    </details>
  );
}
