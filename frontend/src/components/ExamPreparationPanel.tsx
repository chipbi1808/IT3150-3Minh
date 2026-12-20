import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { examPreparationApi } from "../api/examPreparation";
import type { GenerationQuestion, PreparationRun, PreparationSource } from "../types/web";
import { splitExamText } from "../utils/examText";
import { groupPreparationIssuesByQuestion } from "../utils/workflowMessages";
import { useWorkflowConfig } from "../hooks/useWorkflowConfig";
import type { PreparationInputMode } from "../hooks/usePreparationDraft";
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
  onRestorePrepQuestions,
  onRestoreCompletedRubric,
  onRubricGenerated,
  inputMode, onInputModeChange, onGenerateManual, manualValid, children, onBusyChange, preparationRunId, onPreparationRunChange,
}: {
  preparationRunId: string | null;
  onPreparationRunChange: (id: string | null) => void;
  onBusyChange: (busy: boolean) => void;
  inputMode: PreparationInputMode;
  onInputModeChange: (mode: PreparationInputMode) => void;
  onGenerateManual: () => Promise<void>;
  manualValid: boolean;
  children: ReactNode;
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
  onRestorePrepQuestions?: (next: GenerationQuestion[]) => void;
  onRestoreCompletedRubric?: (rubricGenerationRunId: string, parsedQuestions: GenerationQuestion[]) => Promise<void>;
  onRubricGenerated: (rubricGenerationRunId: string, parsedQuestions: GenerationQuestion[]) => Promise<void>;
}) {
  const tab = inputMode;
  const { flags, error: configError } = useWorkflowConfig();
  const operationLock = useRef(false);
  const intent = useRef<{ payload: string; key: string } | null>(null);
  const pendingGetRunId = useRef<string | null>(null);
  const pendingGetPayload = useRef<string | null>(null);
  const pendingRubricRecovery = useRef<{
    rubricGenerationRunId: string;
    questions: GenerationQuestion[];
    payload: string;
  } | null>(null);
  const [pendingRubricFailed, setPendingRubricFailed] = useState(false);
  const clearPendingIntent = useCallback(() => {
    intent.current = null;
    pendingGetRunId.current = null;
    pendingGetPayload.current = null;
    pendingRubricRecovery.current = null;
    setPendingRubricFailed(false);
  }, []);
  const payloadFromRun = useCallback((run: PreparationRun) => JSON.stringify({
    sourceIds: run.sourceIds ?? [],
    examText: run.examText ?? "",
    answerText: run.answerText ?? "",
    autoGenerateRubric: run.autoGenerateRubric ?? true,
    useReferences: Boolean(run.useReferences),
  }), []);
  const restoredRun = useRef<string | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [applyingResult, setApplyingResult] = useState(false);
  const [restoreFailed, setRestoreFailed] = useState(false);
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  const [showQuestions, setShowQuestions] = useState(inputMode === "questions");
  const [sources, setSources] = useState<PreparationSource[]>([]);
  const [uploadRole, setUploadRole] = useState<"exam" | "answer" | "combined">("exam");
  const [prepRun, setPrepRun] = useState<PreparationRun | null>(null);
  const [importIssues, setImportIssues] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    onBusyChange(busy || restoring || applyingResult || prepRun?.status === "running");
  }, [busy, restoring, applyingResult, prepRun?.status, onBusyChange]);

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
    async (updated: PreparationRun, payload?: string) => {
      if (updated.status === "running") return;
      const mapped: GenerationQuestion[] = updated.questions.map((q) => ({
        id: q.id,
        number: q.number,
        prompt: q.prompt,
        maxScore: q.maxScore ?? 0,
        answer: q.answer || "",
      }));
      if (mapped.length) onApplyQuestions(mapped);
      if (updated.status === "needs_structure_review") setShowQuestions(true);
      if (updated.status === "complete" && updated.rubricGenerationRunId) {
        intent.current = null;
        pendingGetRunId.current = null;
        pendingGetPayload.current = null;
        pendingRubricRecovery.current = {
          rubricGenerationRunId: updated.rubricGenerationRunId,
          questions: mapped,
          payload: payload ?? payloadFromRun(updated),
        };
        try {
          await onRubricGenerated(updated.rubricGenerationRunId, mapped);
          clearPendingIntent();
        } catch (cause) {
          setPendingRubricFailed(true);
          throw cause;
        }
        return;
      }
      clearPendingIntent();
    },
    [clearPendingIntent, onApplyQuestions, onRubricGenerated, payloadFromRun],
  );

  useEffect(() => {
    if (!preparationRunId || restoredRun.current === preparationRunId) return;
    let active = true;
    setRestoring(true);
    setRestoreFailed(false);
    setError("");
    examPreparationApi.getPreparationRun(examId, preparationRunId).then(async (result) => {
      if (!active) return;
      restoredRun.current = preparationRunId;
      setPrepRun(result);
      if (result.status === "needs_structure_review") setShowQuestions(true);
      // Restore only fills questions as fallback when no saved draft questions exist
      // and the user has not edited them in the current session.
      const mapped: GenerationQuestion[] = result.questions.map((q) => ({
        id: q.id,
        number: q.number,
        prompt: q.prompt,
        maxScore: q.maxScore ?? 0,
        answer: q.answer || "",
      }));
      if (mapped.length) onRestorePrepQuestions?.(mapped);
      if (result.status === "complete" && result.rubricGenerationRunId) {
        intent.current = null;
        pendingGetRunId.current = null;
        pendingGetPayload.current = null;
        pendingRubricRecovery.current = {
          rubricGenerationRunId: result.rubricGenerationRunId,
          questions: mapped,
          payload: payloadFromRun(result),
        };
        try {
          if (onRestoreCompletedRubric) {
            await onRestoreCompletedRubric(result.rubricGenerationRunId, mapped);
          }
          clearPendingIntent();
        } catch (cause) {
          if (active) {
            setPendingRubricFailed(true);
            setError(cause instanceof Error ? cause.message : "Không tải được rubric của lượt đã hoàn tất.");
          }
        }
      } else if (result.status !== "running") {
        clearPendingIntent();
      }
    }).catch((cause: unknown) => {
      if (active) {
        setRestoreFailed(true);
        setError(cause instanceof Error ? cause.message : "Không tải được lượt phân tích.");
      }
    }).finally(() => {
      if (active) setRestoring(false);
    });
    return () => { active = false; };
  }, [examId, preparationRunId, restoreAttempt, clearPendingIntent, onRestorePrepQuestions, onRestoreCompletedRubric, payloadFromRun]);

  useEffect(() => {
    if (!prepRun || prepRun.status !== "running") return;
    let active = true;
    const timer = window.setTimeout(() => {
      examPreparationApi
        .getPreparationRun(examId, prepRun.id)
        .then(async (updated) => {
          if (!active) return;
          if (updated.status !== "running") {
            setApplyingResult(true);
            try {
              await applyPrepResult(updated, pendingGetPayload.current ?? undefined);
            } catch (cause) {
              if (active) setError(cause instanceof Error ? cause.message : "Không tải được rubric vừa tạo.");
            } finally {
              if (active) {
                setPrepRun(updated);
                setApplyingResult(false);
              }
            }
          } else {
            setPrepRun(updated);
          }
        })
        .catch((cause: unknown) => {
          if (active) { setError(cause instanceof Error ? cause.message : "Không đọc được tiến trình phân tích đề."); setPrepRun(current => current ? { ...current } : current); }
        });
    }, 600);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [examId, prepRun, applyPrepResult]);

  async function handleFileUpload(file?: File) {
    if (!file || busy || disabled || !flags?.WORKFLOW_DOCUMENT_IMPORT_ENABLED) return;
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

  async function retryPendingRubricLoad() {
    const pendingRubric = pendingRubricRecovery.current;
    if (!pendingRubric || operationLock.current || busy || restoring || applyingResult || disabled) return;
    operationLock.current = true;
    setBusy(true);
    setError("");
    try {
      await onRubricGenerated(pendingRubric.rubricGenerationRunId, pendingRubric.questions);
      clearPendingIntent();
    } catch (cause) {
      setPendingRubricFailed(true);
      setError(cause instanceof Error ? cause.message : "Không tải được rubric vừa tạo.");
    } finally {
      operationLock.current = false;
      setBusy(false);
    }
  }

  async function runAnalyzeAndGenerate() {
    if (operationLock.current || busy || restoring || applyingResult || disabled || prepRun?.status === "running") return;
    if (inputMode === "questions") { clearPendingIntent(); setImportIssues([]); setPrepRun(null); onPreparationRunChange(null); await onGenerateManual(); return; }
    if (inputMode === "paste") {
      const parsed = splitExamText(examText, answerText);
      setImportIssues(parsed.issues);
      if (parsed.issues.length) {
        if (parsed.questions.length) onApplyQuestions(parsed.questions);
        setShowQuestions(true);
        return;
      }
      onApplyQuestions(parsed.questions);
    }
    const body = {
      sourceIds: inputMode === "upload" ? sources.map(s => s.id) : [],
      examText: inputMode === "paste" ? examText : "",
      answerText: inputMode === "paste" ? answerText : "",
      autoGenerateRubric: true,
      useReferences,
    };
    const payload = JSON.stringify(body);
    const pendingRubric = pendingRubricRecovery.current;
    if (pendingRubric) {
      if (pendingRubric.payload === payload) {
        await retryPendingRubricLoad();
        return;
      }
      // Inputs changed: discard recovery for the old run so the new inputs are analyzed fresh.
      pendingRubricRecovery.current = null;
      setPendingRubricFailed(false);
    }
    const retryGetOnly = Boolean(pendingGetRunId.current && pendingGetPayload.current === payload);
    if (!retryGetOnly && prepRun?.status === "unknown_outcome") {
      if (!window.confirm("Lượt phân tích trước chưa rõ kết quả và thao tác mới có thể phát sinh thêm lượt xử lý. Bạn có muốn tạo lượt mới không?")) {
        return;
      }
    }
    operationLock.current = true;
    setBusy(true);
    setError("");
    try {
      let targetRunId = retryGetOnly ? pendingGetRunId.current! : "";
      if (!targetRunId) {
        if (intent.current?.payload !== payload) intent.current = { payload, key: crypto.randomUUID() };
        const started = await examPreparationApi.startPreparationRun(examId, body, intent.current.key);
        targetRunId = started.preparationRunId;
        intent.current = null;
        pendingGetRunId.current = targetRunId;
        pendingGetPayload.current = payload;
        restoredRun.current = targetRunId;
        onPreparationRunChange(targetRunId);
      }
      const initial = await examPreparationApi.getPreparationRun(examId, targetRunId);
      pendingGetRunId.current = null;
      pendingGetPayload.current = null;
      setPrepRun(initial);
      if (initial.status !== "running") {
        await applyPrepResult(initial, payload);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không khởi động được phân tích đề.");
    } finally {
      operationLock.current = false;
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

  const hasInputs = inputMode === "questions" ? manualValid : inputMode === "paste" ? Boolean(examText.trim()) : Boolean(sources.length);
  const working = busy || restoring || applyingResult || disabled || prepRun?.status === "running";
  const totalScore = questions.reduce((sum, q) => sum + (Number.isFinite(q.maxScore) ? q.maxScore : 0), 0);

  return (
    <section className="rounded-lg border border-slate-200 p-3">
      <h3 className="font-semibold">Đề và đáp án</h3>
      <div className="mt-3 space-y-4">
        <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2" role="tablist" aria-label="Cách nhập đề và đáp án">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "paste"}
            className={`rounded px-3 py-1.5 text-sm ${tab === "paste" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
            disabled={working} onClick={() => onInputModeChange("paste")}
          >
            Dán văn bản
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "upload"}
            className={`rounded px-3 py-1.5 text-sm ${tab === "upload" ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-700"}`}
            disabled={working || !flags?.WORKFLOW_DOCUMENT_IMPORT_ENABLED} onClick={() => onInputModeChange("upload")}
          >
            Tải tài liệu (PDF / Word / TXT / MD)
          </button>
          <button type="button" role="tab" aria-selected={tab === "questions"} disabled={working} className="btn" onClick={() => { if (preparationRunId) onPreparationRunChange(null); onInputModeChange("questions"); setShowQuestions(true); }}>Chỉnh từng câu</button>
        </div>

        <ErrorMessage message={configError || error} />
        {restoreFailed && preparationRunId && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <button
              type="button"
              className="btn"
              disabled={working}
              onClick={() => setRestoreAttempt((count) => count + 1)}
            >
              Thử lại tải lượt phân tích
            </button>
          </div>
        )}
        {pendingRubricFailed && pendingRubricRecovery.current && (
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <button
              type="button"
              className="btn"
              disabled={working}
              onClick={() => void retryPendingRubricLoad()}
            >
              Thử lại tải rubric
            </button>
          </div>
        )}

        <fieldset disabled={working}>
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
              <textarea aria-label="Toàn bộ đề" rows={5} value={examText} onChange={(event) => onChangeExamText(event.target.value)} />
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
              <textarea aria-label="Toàn bộ đáp án (tùy chọn)" rows={4} value={answerText} onChange={(event) => onChangeAnswerText(event.target.value)} />
            </label>
          </div>
        ) : tab === "upload" ? (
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
                  disabled={working}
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
        ) : null}
        </fieldset>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn-primary"
            disabled={working || !hasInputs || !flags || (inputMode === "upload" && !flags.WORKFLOW_DOCUMENT_IMPORT_ENABLED)}
            onClick={() => void runAnalyzeAndGenerate()}
          >
            {prepRun?.status === "running" ? "Đang phân tích và tạo rubric…" : "Tạo rubric nháp"}
          </button>
        </div>

        {!!importIssues.length && (
          <ul role="status" className="list-disc pl-5 text-sm text-amber-900">
            <li>Cần kiểm tra cấu trúc câu hỏi trước khi tạo rubric nháp</li>
            {importIssues.map((issue) => (
              <li key={issue}>{issue}</li>
            ))}
          </ul>
        )}

        {prepRun?.status === "failed" && (
          <div role="alert" className="space-y-1 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-900">
            <p className="font-semibold">Phân tích đề hoặc tạo rubric thất bại.</p>
            {prepRun.errorCode && <p className="font-mono text-xs">{prepRun.errorCode}</p>}
            <p className="text-xs">Kiểm tra lỗi trước khi bấm “Tạo rubric nháp” để thử lượt mới.</p>
          </div>
        )}

        {prepRun?.status === "unknown_outcome" && (
          <div role="alert" className="space-y-1 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950">
            <p className="font-semibold">Chưa rõ kết quả lượt phân tích trước (unknown_outcome).</p>
            {prepRun.errorCode && <p className="font-mono text-xs">{prepRun.errorCode}</p>}
            <p className="text-xs">Hệ thống không tự gọi lại LLM. Nếu bấm “Tạo rubric nháp”, bạn sẽ được yêu cầu xác nhận trước khi tạo lượt mới.</p>
          </div>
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

            </div>
          </div>
        )}

        <details open={showQuestions || inputMode === "questions"} onToggle={event => { if (inputMode !== "questions") setShowQuestions(event.currentTarget.open); }}><summary>Chỉnh từng câu</summary>
          {inputMode !== "questions" && <p className="muted text-sm">Sửa nội dung gốc ở trên hoặc chọn tab “Chỉnh từng câu” để tạo từ các câu đã sửa. Đáp án chưa gắn cần được đối chiếu với nội dung gốc.</p>}
          <div aria-label="Nội dung chỉnh từng câu" aria-disabled={working}>{children}</div>
        <fieldset disabled={working}>{questions.length > 0 && (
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
        </fieldset></details>
      </div>
    </section>
  );
}
