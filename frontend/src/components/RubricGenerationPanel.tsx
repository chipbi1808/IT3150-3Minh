import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/examApi";
import DraftConflictBanner from "./DraftConflictBanner";
import ExamPreparationPanel from "./ExamPreparationPanel";
import { ErrorMessage } from "./Feedback";
import RubricDraftEditor from "./RubricDraftEditor";
import type { Exam, ExamMaterial, GeneratedRubric, GenerationQuestion, RubricGenerationRun } from "../types/web";
import { draftIssues, toUploadJson } from "../utils/rubricDraft";
import { usePreparationDraft, type PreparationInputMode } from "../hooks/usePreparationDraft";

const message = (cause: unknown) => cause instanceof Error ? cause.message : "Không thực hiện được thao tác";

const ERROR_HINTS: Record<string, string> = {
  GENERATED_QUESTIONS_CHANGED: "Mô hình trả về danh sách câu hỏi không khớp cấu trúc đầu vào. Hãy bấm \"Tạo rubric nháp\" để chạy lượt mới.",
  RUBRIC_CONFIG_CHANGED: "Cấu hình/prompt đã thay đổi so với lượt cũ. Hãy bấm \"Tạo rubric nháp\" để tạo lượt mới.",
  KNOWLEDGE_SNAPSHOT_STALE: "Tài liệu tham chiếu đã thay đổi sau khi lập chỉ mục. Hãy lập chỉ mục lại rồi tạo lượt sinh mới.",
};

export default function RubricGenerationPanel({ exam, materials, onPublished, onUnsyncedChange }: {
  exam: Exam;
  materials: ExamMaterial[];
  onPublished: () => Promise<void>;
  onUnsyncedChange?: (unsynced: boolean) => void;
}) {
  const preparation = usePreparationDraft(exam.id);
  const preparationLoad = preparation.load;
  const preparationSchedule = preparation.schedule;
  useEffect(() => {
    onUnsyncedChange?.(preparation.hasUnsynced);
    return () => onUnsyncedChange?.(false);
  }, [preparation.hasUnsynced, onUnsyncedChange]);
  useEffect(() => {
    if (!preparation.hasUnsynced) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [preparation.hasUnsynced]);
  const [questions, setQuestions] = useState<GenerationQuestion[]>([
    { id: "q1", number: 1, prompt: "", maxScore: exam.maxScore ?? 10, answer: "" },
  ]);
  const [preparationRunId, setPreparationRunId] = useState<string | null>(null);
  const [inputMode, setInputMode] = useState<PreparationInputMode>("paste");
  const generateLock = useRef(false);
  const [examText, setExamText] = useState("");
  const [answerText, setAnswerText] = useState("");
  const sourceRef = useRef({ examText, answerText });
  sourceRef.current = { examText, answerText };
  const [sourcePreviewError, setSourcePreviewError] = useState("");
  const [run, setRun] = useState<RubricGenerationRun | null>(null);
  const runRef = useRef<RubricGenerationRun | null>(null);
  runRef.current = run;
  const [draft, setDraft] = useState<GeneratedRubric | null>(null);
  const [jsonHasError, setJsonHasError] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [edited, setEdited] = useState(false);
  const editedRef = useRef(false);
  editedRef.current = edited;
  const [useReferences, setUseReferences] = useState(Boolean(exam.retrievalReady));
  const intent = useRef<{ body: string; key: string } | null>(null);
  const publication = useRef<{ body: string; key: string } | null>(null);
  const [changeVersion, setChangeVersion] = useState(0);
  const restored = useRef(false);
  const savedHasQuestionsRef = useRef(false);
  const questionsEditedInSessionRef = useRef(false);
  const markChanged = () => setChangeVersion((value) => value + 1);
  const retryIntent = useRef<{ body: string; key: string } | null>(null);

  useEffect(() => {
    setUseReferences(Boolean(exam.retrievalReady));
  }, [exam.retrievalReady]);

  useEffect(() => {
    let active = true;
    Promise.all([api.rubricGenerations(exam.id), preparationLoad()]).then(([history, saved]) => {
      if (!active) return;
      const latest = history.data[0];
      if (latest) { setRun(latest); setQuestions(latest.questions); setDraft(latest.result); }
      savedHasQuestionsRef.current = Boolean(saved?.questions?.length);
      if (saved?.questions?.length) setQuestions(saved.questions);
      setPreparationRunId(saved?.preparationRunId ?? null);
      setInputMode(saved?.inputMode ?? ((saved?.questions ?? latest?.questions)?.some(q => q.prompt.trim() && q.maxScore > 0) ? "questions" : "paste"));
      if (typeof saved?.examText === "string") setExamText(saved.examText);
      if (typeof saved?.answerText === "string") setAnswerText(saved.answerText);
      if (saved?.edited && saved.runId === latest?.id && saved.draft) {
        setDraft(saved.draft); setEdited(true);
      }
      restored.current = true;
    }).catch((cause: unknown) => { if (active) setError(message(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [exam.id, preparationLoad]);

  useEffect(() => {
    if (!restored.current || !changeVersion) return;
    preparationSchedule({ questions, draft, edited, runId: run?.id ?? null, examText, answerText, inputMode, preparationRunId });
    // Only explicit edits schedule a save; incoming provider results must not overwrite them.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [changeVersion, preparationSchedule]);

  useEffect(() => {
    if (!run || run.status !== "running") return;
    let active = true;
    let timer: number | undefined;
    async function poll() {
      try {
        const current = await api.rubricGeneration(exam.id, run!.id);
        if (!active) return;
        setRun(current);
        setError("");
        if (current.result) setDraft(current.result);
        if (current.status === "running") timer = window.setTimeout(() => void poll(), 1200);
      } catch (cause) {
        if (active) {
          setError(message(cause));
          timer = window.setTimeout(() => void poll(), 3000);
        }
      }
    }
    void poll();
    return () => { active = false; if (timer !== undefined) window.clearTimeout(timer); };
  }, [exam.id, run?.id, run?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!edited) return;
    const protect = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", protect);
    return () => window.removeEventListener("beforeunload", protect);
  }, [edited]);

  function keyFor(ref: typeof intent, body: string) {
    if (ref.current?.body !== body) ref.current = { body, key: crypto.randomUUID() };
    return ref.current!.key;
  }

  async function generate() {
    if (generateLock.current || waiting || !valid) return;
    if (edited && !window.confirm("Bản nháp có thay đổi chưa duyệt. Tạo bản nháp mới?")) return;
    generateLock.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      const payload = { questions, useReferences };
      const started = await api.generateRubric(exam.id, questions, keyFor(intent, JSON.stringify(payload)), useReferences);
      const current = await api.rubricGeneration(exam.id, started.generationRunId);
      intent.current = null;
      setRun(current); setEdited(false);
      setDraft(current.result);
    } catch (cause) { setError(message(cause)); }
    finally { generateLock.current = false; setBusy(false); }
  }

  async function retry() {
    if (!run) return;
    setBusy(true); setError("");
    try {
      await api.retryRubricGeneration(exam.id, run.id, keyFor(retryIntent, `${run.id}:${run.attemptNumber}`));
      const current = await api.rubricGeneration(exam.id, run.id);
      setRun(current);
      if (current.result) { setDraft(current.result); setEdited(false); }
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  }

  async function publish() {
    if (!run || !draft) return;
    setBusy(true); setError("");
    try {
      const payload = toUploadJson(draft);
      const file = new File([payload], "rubric-generated.json", { type: "application/json" });
      await api.uploadMaterial(
        exam.id,
        "rubric",
        file,
        keyFor(publication, `${run.id}:${payload}:${exam.rubricRevision ?? ""}`),
        published ? undefined : run.id,
      );
      setEdited(false);
      preparationSchedule({ questions, draft, edited: false, runId: run.id, examText, answerText, inputMode, preparationRunId });
      await preparation.flushNow();
      setNotice("Đã duyệt và lưu rubric chính thức.");
      await onPublished();
    } catch (cause) { setError(message(cause)); }
    finally { setBusy(false); }
  }

  function update(id: string, value: Partial<GenerationQuestion>) {
    questionsEditedInSessionRef.current = true;
    setQuestions((current) => current.map((q) => q.id === id ? { ...q, ...value } : q));
    markChanged();
  }

  async function loadTextFile(file: File | undefined, field: "examText" | "answerText") {
    if (!file) return;
    if (!/\.(txt|md)$/i.test(file.name) || file.size > 512 * 1024) {
      setSourcePreviewError("Chỉ nhận TXT hoặc Markdown tối đa 512 KiB; hãy dùng tab Tải tài liệu cho PDF/Word.");
      return;
    }
    const original = sourceRef.current[field];
    if (original && !window.confirm("Thay nội dung đang nhập bằng nội dung của tệp?")) return;
    try {
      const text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      if (!text.trim() || text.length > 200000) throw new Error("Tệp rỗng hoặc vượt quá 200.000 ký tự.");
      if (sourceRef.current[field] !== original) throw new Error("Nội dung đã thay đổi khi đọc tệp; hãy chọn lại tệp.");
      if (field === "examText") setExamText(text); else setAnswerText(text);
      setSourcePreviewError(""); markChanged();
    } catch (cause) {
      setSourcePreviewError(cause instanceof TypeError ? "Tệp cần dùng mã UTF-8 hợp lệ." : message(cause));
    }
  }

  const handleApplyQuestions = useCallback((next: GenerationQuestion[]) => {
    questionsEditedInSessionRef.current = true;
    setQuestions(next);
    markChanged();
  }, []);

  const handleRestorePrepQuestions = useCallback((next: GenerationQuestion[]) => {
    if (!restored.current || savedHasQuestionsRef.current || questionsEditedInSessionRef.current || !next.length) return;
    setQuestions(next);
  }, []);

  const handleRestoreCompletedRubric = useCallback(async (rubricGenerationRunId: string, parsedQuestions: GenerationQuestion[]) => {
    if (editedRef.current) return;
    if (runRef.current?.id === rubricGenerationRunId && runRef.current.result) return;
    const current = await api.rubricGeneration(exam.id, rubricGenerationRunId);
    if (editedRef.current) return;
    if (!savedHasQuestionsRef.current && !questionsEditedInSessionRef.current && parsedQuestions.length) {
      setQuestions(parsedQuestions);
    }
    setRun(current);
    setDraft(current.result);
    setEdited(false);
  }, [exam.id]);

  const handleRubricGenerated = useCallback(async (rubricGenerationRunId: string, parsedQuestions: GenerationQuestion[]) => {
    const current = await api.rubricGeneration(exam.id, rubricGenerationRunId);
    if (parsedQuestions.length) setQuestions(parsedQuestions);
    setRun(current);
    setEdited(false);
    setDraft(current.result);
    markChanged();
  }, [exam.id]);

  const handlePreparationRunChange = useCallback((id: string | null) => { setPreparationRunId(id); markChanged(); }, []);

  const examMax = exam.maxScore ?? 10;
  const issues = draft ? draftIssues(draft, examMax) : [];
  const total = questions.reduce((sum, q) => sum + q.maxScore, 0);
  const waiting = busy || loading || run?.status === "running";
  const valid = questions.length <= 100 && questions.every((q) => q.prompt.trim() && q.prompt.length <= 4000 && (q.answer?.length ?? 0) <= 4000 && Number.isFinite(q.maxScore) && q.maxScore > 0) &&
    Math.round(total * 10000) === Math.round(examMax * 10000);
  const published = materials.some((item) => item.generationRunId === run?.id);
  const referenceCount = materials.filter((item) => item.kind === "reference").length;
  const serializedDraft = draft ? toUploadJson(draft) : "";

  return <section className="panel space-y-4" aria-labelledby="rubric-generation-title">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 id="rubric-generation-title">Tạo rubric từ đề bằng LLM</h2>
        <p className="muted text-sm">Nhập đề và điểm từng câu. LLM đề xuất đáp án và rubric; bạn kiểm tra, sửa và duyệt trước khi chấm.</p>
      </div>
      <button
        type="button"
        className="btn shrink-0"
        aria-expanded={expanded}
        onClick={() => setExpanded((current) => !current)}
      >
        {expanded ? "Ẩn" : "Hiện"}
      </button>
    </div>
    {expanded && <>
    {preparation.status && <p role="status" className="text-sm text-slate-600">{preparation.status}</p>}
    <DraftConflictBanner
      hasConflict={Boolean(preparation.conflict)}
      hasUnsynced={preparation.hasUnsynced}
      localPreview={preparation.conflict?.localData.questions?.[0]?.prompt || preparation.conflict?.localData.examText}
      remotePreview={preparation.conflict?.remoteData?.questions?.[0]?.prompt || preparation.conflict?.remoteData?.examText}
      busy={busy}
      onKeepLocal={() => {
        void preparation.resolveConflict("keep_local");
      }}
      onUseRemote={() => {
        void preparation.resolveConflict("use_remote").then((remote) => {
          if (!remote) return;
          if (remote.questions?.length) {
            questionsEditedInSessionRef.current = true;
            setQuestions(remote.questions);
          }
          setExamText(remote.examText || "");
          setAnswerText(remote.answerText || "");
          setPreparationRunId(remote.preparationRunId ?? null);
          setInputMode(remote.inputMode ?? (remote.questions?.some(q => q.prompt.trim() && q.maxScore > 0) ? "questions" : "paste"));
          if (remote.draft) setDraft(remote.draft);
          setEdited(Boolean(remote.edited));
        });
      }}
      onClearLocal={() => preparation.clearLocal()}
    />
    <ErrorMessage message={error || sourcePreviewError} />
    {notice && <p role="status" className="text-emerald-800">{notice}</p>}
      <details className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm"><summary>Tùy chọn tham chiếu</summary>
        <label className="flex items-start gap-2 font-medium">
          <input
            type="checkbox"
            checked={useReferences}
            disabled={waiting || preparing || !exam.retrievalReady}
            onChange={(event) => setUseReferences(event.target.checked)}
            className="mt-1"
          />
          <span>Dùng tài liệu tham chiếu đã lập chỉ mục</span>
        </label>
        <p className="muted mt-1 text-xs">
          {exam.retrievalReady
            ? `Sẽ dùng ${referenceCount} tài liệu tham chiếu đã lập chỉ mục để gợi ý đáp án và căn cứ.`
            : referenceCount > 0
              ? `Đã tải ${referenceCount} tài liệu nhưng chưa lập chỉ mục hoặc tài liệu đã thay đổi.`
              : "Chưa có tài liệu tham chiếu đã lập chỉ mục."}
        </p>
      </details>
    <ExamPreparationPanel
      examId={exam.id}
      examMaxScore={examMax}
      examText={examText}
      answerText={answerText}
      questions={questions}
      useReferences={useReferences}
      disabled={waiting}
      onBusyChange={setPreparing}
      preparationRunId={preparationRunId}
      onPreparationRunChange={handlePreparationRunChange}
      inputMode={inputMode}
      onInputModeChange={(mode) => { if (mode !== inputMode) { setInputMode(mode); markChanged(); } }}
      onGenerateManual={generate}
      manualValid={valid}
      onChangeExamText={(text) => { setExamText(text); markChanged(); }}
      onChangeAnswerText={(text) => { setAnswerText(text); markChanged(); }}
      onLoadTextFile={loadTextFile}
      onApplyQuestions={handleApplyQuestions}
      onRestorePrepQuestions={handleRestorePrepQuestions}
      onRestoreCompletedRubric={handleRestoreCompletedRubric}
      onRubricGenerated={handleRubricGenerated}
    >
    <fieldset disabled={waiting || preparing} className="space-y-4">
      {questions.map((q) => <div key={q.id} className="space-y-3 rounded-lg border p-3">
        <div className="flex items-center justify-between"><strong>Câu {q.number}</strong>
          <button className="text-sm text-red-700 underline" disabled={questions.length === 1} onClick={() => { questionsEditedInSessionRef.current = true; setQuestions((items) => items.filter((item) => item.id !== q.id)); markChanged(); }}>Bỏ câu {q.number}</button></div>
        <label className="field">Đề câu {q.number}<textarea aria-label={`Đề câu ${q.number}`} rows={3} maxLength={4000} value={q.prompt} onChange={(event) => update(q.id, { prompt: event.target.value })} placeholder="Nhập văn bản, dùng $...$ cho công thức LaTeX" /></label>
        <label className="field">Điểm câu {q.number}<input type="number" min="0.0001" max="1000" step="0.0001" value={q.maxScore} onChange={(event) => update(q.id, { maxScore: Number(event.target.value) })} /></label>
        <label className="field">Đáp án có sẵn câu {q.number} (tùy chọn)<textarea aria-label={`Đáp án có sẵn câu ${q.number} (tùy chọn)`} rows={2} maxLength={4000} value={q.answer} onChange={(event) => update(q.id, { answer: event.target.value })} /></label>
      </div>)}

      <div className="flex flex-wrap items-center gap-3">
        <button className="btn" disabled={questions.length >= 100} onClick={() => {
          const number = Math.max(...questions.map((q) => q.number)) + 1;
          questionsEditedInSessionRef.current = true;
          setQuestions((items) => [...items, { id: `q${number}`, number, prompt: "", maxScore: 1, answer: "" }]);
          markChanged();
        }}>Thêm câu</button>
        <p className="text-sm">Tổng điểm: {Number(total.toFixed(4))} / {exam.maxScore ?? 10}</p>

      </div>
    </fieldset>
    </ExamPreparationPanel>
    {loading && <p role="status">Đang tải bản nháp gần nhất…</p>}
    {run?.status === "running" && <p role="status">{run.stage === "retrieving" ? "Đang truy xuất tài liệu tham chiếu…" : "Đang tạo đáp án và rubric…"}</p>}
    {run && run.status !== "complete" && run.status !== "running" && <div className="space-y-2 text-sm">
      <p role="alert">
        {run.status === "unknown_outcome" ? "Chưa rõ kết quả request trước. Chỉ thử lại khi bạn chủ động chọn." : "Chưa tạo được rubric."}
        {run.job.errorCode ? ` ${run.job.errorCode}${ERROR_HINTS[run.job.errorCode] ? ` — ${ERROR_HINTS[run.job.errorCode]}` : ""}` : ""}
      </p>
      <button className="btn" disabled={busy || preparing} onClick={() => void retry()}>Thử lại lượt sinh rubric</button>
    </div>}
    {run?.status === "complete" && draft && <div className="space-y-3 border-t pt-4">
      <p className="text-sm">
        {published && edited
          ? "Bản nháp đã chỉnh sửa sau khi duyệt. Kiểm tra tổng điểm và bấm \"Duyệt và dùng rubric\" để cập nhật rubric chính thức."
          : published
            ? "Rubric từ lượt sinh này đã được duyệt."
            : "Bản nháp chưa được dùng để chấm. Kiểm tra đáp án và cách chia điểm trước khi duyệt."}
      </p>
      {!!run.referenceNotes?.length && (
        <div role="status" className="space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          <p className="font-medium">Ghi chú tài liệu tham chiếu</p>
          <ul className="list-disc pl-5">
            {run.referenceNotes.map((note, idx) => (
              <li key={`${note.code}-${note.questionId ?? "all"}-${idx}`}>
                {note.detail} <span className="font-mono text-xs opacity-75">({note.code})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <RubricDraftEditor
        draft={draft}
        examMaxScore={examMax}
        backendIssues={run.validationIssues ?? []}
        usedReferences={Boolean(run.references?.requested)}
        referenceEvidence={run.referenceEvidence ?? {}}
        criterionEvidence={run.criterionEvidence ?? {}}
        disabled={waiting || preparing}
        onChange={(next) => { setDraft(next); setEdited(true); markChanged(); }}
        onJsonErrorChange={setJsonHasError}
      />
      <div className="flex flex-wrap gap-3">
        <details><summary>Chi tiết</summary><a className="btn" download="rubric-draft.json" href={`data:application/json;charset=utf-8,${encodeURIComponent(serializedDraft)}`}>Tải bản nháp JSON</a></details>
        <button className="btn-primary" disabled={waiting || preparing || (published && !edited) || jsonHasError || issues.length > 0} onClick={() => void publish()}>Duyệt và dùng rubric</button>
      </div>
    </div>}
    </>}
  </section>;
}
