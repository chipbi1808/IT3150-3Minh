import { useCallback, useEffect, useRef, useState } from "react";
import { CloudUpload, Files } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/examApi";
import { ErrorMessage } from "../components/Feedback";
import KnowledgePanel from "../components/KnowledgePanel";
import BatchProcessingPanel from "../components/BatchProcessingPanel";
import SubmissionList from "../components/SubmissionList";
import RubricGenerationPanel from "../components/RubricGenerationPanel";
import GradebookPanel from "../components/GradebookPanel";
import WorkflowSummary from "../components/WorkflowSummary";
import { useNavigationGuard } from "../hooks/usePreparationDraft";
import type { GradingMode, Exam, ExamMaterial } from "../types/web";

export default function ExamAndBatchPage() {
  const [params, setParams] = useSearchParams();
  const [exams, setExams] = useState<Exam[]>([]);
  const examId = params.get("exam") || "";
  const urlPage = Math.max(1, Number(params.get("page") || "1") || 1);
  const urlSearch = params.get("search") || "";
  const urlStatus = params.get("status") || "";
  const urlWorkflowFilter = params.get("workflowFilter") || "all";
  const [summaryRefreshKey, setSummaryRefreshKey] = useState(0);
  const [rubricUnsynced, setRubricUnsynced] = useState(false);
  useNavigationGuard(rubricUnsynced, "Nháp đề/rubric chưa đồng bộ xong lên server. Bạn muốn rời trang?");
  const updateListParams = useCallback(
    (next: { page?: number; search?: string; status?: string; workflowFilter?: string }, replace = false) => {
      const updated = new URLSearchParams(params);
      if (examId) updated.set("exam", examId);
      const nextPage = next.page ?? urlPage;
      const nextSearch = next.search ?? urlSearch;
      const nextStatus = next.status ?? urlStatus;
      const nextWf = next.workflowFilter ?? urlWorkflowFilter;
      if (nextPage > 1) updated.set("page", String(nextPage));
      else updated.delete("page");
      if (nextSearch) updated.set("search", nextSearch);
      else updated.delete("search");
      if (nextStatus) updated.set("status", nextStatus);
      else updated.delete("status");
      if (nextWf && nextWf !== "all") updated.set("workflowFilter", nextWf);
      else updated.delete("workflowFilter");
      setParams(updated, { replace });
    },
    [params, examId, urlPage, urlSearch, urlStatus, urlWorkflowFilter, setParams],
  );
  const [exam, setExam] = useState<Exam | null>(null);
  const [totalSubmissions, setTotalSubmissions] = useState(0);
  const [materials, setMaterials] = useState<ExamMaterial[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [maxScore, setMaxScore] = useState("10");
  const [passingScore, setPassingScore] = useState("5");
  const refreshRevision = useRef(0);

  const refresh = useCallback(async (identity: string, clear = false) => {
    const revision = ++refreshRevision.current;
    if (clear) {
      setExam(null);
      setTotalSubmissions(0);
      setMaterials([]);
    }
    if (!identity) {
      setError("");
      return;
    }
    try {
      const [examData, list, materialList] = await Promise.all([
        api.exam(identity),
        api.list(identity),
        api.materials(identity),
      ]);
      if (revision !== refreshRevision.current) return;
      setExam(examData);
      setTotalSubmissions(list.pagination.totalItems);
      setMaterials(materialList.data);
      setError("");
    } catch (cause) {
      if (revision !== refreshRevision.current) return;
      setError(cause instanceof Error ? cause.message : "Không tải được kỳ thi");
    }
  }, []);

  useEffect(() => {
    let active = true;
    api.exams().then(({ data }) => {
      if (!active) return;
      setExams(data);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "Không tải được kỳ thi");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    // A default is needed only while the URL has no selected exam.
    if (!examId && exams[0]) setParams({ exam: exams[0].id }, { replace: true });
  }, [examId, exams, setParams]);

  useEffect(() => {
    setConfirmingDelete(false);
    void refresh(examId, false);
    return () => { refreshRevision.current += 1; };
  }, [examId, refresh]);

  async function createExam(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const created = await api.createExam(
        { title, subject, maxScore: Number(maxScore), passingScore: Number(passingScore) },
        crypto.randomUUID(),
      );
      setExams((items) => [created, ...items]);
      setParams({ exam: created.id });
      setTitle("");
      setSubject("");
      setMaxScore("10");
      setPassingScore("5");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không tạo được kỳ thi");
    } finally { setBusy(false); }
  }

  async function changeMode(mode: GradingMode) {
    if (!exam || busy) return;
    setBusy(true);
    try {
      const updated = await api.setGradingMode(exam, mode);
      setExam(updated);
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không đổi được chế độ chấm");
    } finally { setBusy(false); }
  }

  async function deleteSelectedExam() {
    if (!exam || busy) return;
    setBusy(true);
    try {
      await api.deleteExam(exam.id);
      const remaining = exams.filter((item) => item.id !== exam.id);
      setExams(remaining);
      setConfirmingDelete(false);
      setError("");
      if (remaining[0]) setParams({ exam: remaining[0].id }, { replace: true });
      else setParams({}, { replace: true });
    } catch (cause) {
      const code = cause instanceof Error ? cause.message : "";
      if (code === "JOB_BUSY") {
        setError("Kỳ thi đang có tác vụ chạy nền, vui lòng đợi hoàn tất trước khi xoá.");
      } else {
        setError(code || "Không xoá được kỳ thi");
      }
    } finally { setBusy(false); }
  }

  async function addMaterial(file?: File) {
    if (!examId || !file || busy) return;
    setBusy(true);
    try {
      await api.uploadMaterial(examId, "reference", file, crypto.randomUUID());
      await refresh(examId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Không tải được tài liệu");
    } finally { setBusy(false); }
  }

  return (
    <div className="space-y-5">
      <section className="panel flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="eyebrow">Không gian chấm bài</p>
          <h1>{exam?.title || "Quản lý kỳ thi"}</h1>
          <p className="muted">Tạo kỳ thi, chuẩn bị tài liệu và duyệt văn bản đã hiệu chỉnh.</p>
        </div>
        {exam && <Link className="btn-primary" to={`/exams/${exam.id}/upload`}>Tải PDF bài thi</Link>}
      </section>
      <ErrorMessage message={error} />

      <div className="grid gap-5 lg:grid-cols-[minmax(220px,0.8fr)_minmax(0,2fr)]">
        <section className="panel space-y-4">
          <h2>Kỳ thi</h2>
          <label className="field">
            Đang chọn
            <select value={examId} disabled={busy} onChange={(event) => {
              const value = event.target.value;
              setParams(value ? { exam: value } : {});
            }}>
              {!exams.length && <option value="">Chưa có kỳ thi</option>}
              {exams.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          </label>
          {exam && <div className="rounded-lg bg-slate-50 p-3 text-sm space-y-2">
            <div>
              <p><strong>Môn:</strong> {exam.subject || "Chưa nhập"}</p>
              <p><strong>Thang điểm:</strong> {exam.maxScore ?? 10} · Đạt: {exam.passingScore ?? 5}</p>
              <p><strong>Bài làm:</strong> {totalSubmissions}</p>
            </div>
            {!confirmingDelete ? (
              <button
                type="button"
                className="w-full rounded border border-red-300 px-3 py-1.5 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
                disabled={busy}
                onClick={() => setConfirmingDelete(true)}
              >
                Xoá kỳ thi
              </button>
            ) : (
              <div className="space-y-2 rounded border border-red-200 bg-red-50 p-2.5 text-xs text-red-900">
                <p>
                  Xoá vĩnh viễn kỳ thi <strong>{exam.title}</strong> và {totalSubmissions} bài làm liên quan?
                </p>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className="flex-1 rounded bg-red-600 px-2.5 py-1.5 font-medium text-white hover:bg-red-700 disabled:opacity-50"
                    disabled={busy}
                    onClick={() => void deleteSelectedExam()}
                  >
                    {busy ? "Đang xoá…" : "Xác nhận xoá"}
                  </button>
                  <button
                    type="button"
                    className="flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
                    disabled={busy}
                    onClick={() => setConfirmingDelete(false)}
                  >
                    Huỷ
                  </button>
                </div>
              </div>
            )}
          </div>}
          {exam && <label className="field">Chế độ chấm
            <select aria-label="Chế độ chấm" value={exam.gradingMode || "rag"} disabled={busy} onChange={(event) => void changeMode(event.target.value as GradingMode)}>
              <option value="rag">Có RAG — dùng tài liệu tham khảo</option>
              <option value="rubric_only">Không RAG — dùng rubric và đáp án</option>
            </select>
            <span className="muted text-xs">Áp dụng cho cả kỳ thi. Đổi chế độ cần chấm lại để chốt kết quả mới.</span>
          </label>}
          <form onSubmit={(event) => void createExam(event)} className="space-y-3 border-t pt-4">
            <h3 className="font-semibold">Tạo kỳ thi mới</h3>
            <label className="field">Tên kỳ thi<input required maxLength={160} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
            <label className="field">Môn học<input required maxLength={160} value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
            <div className="grid grid-cols-2 gap-3"><label className="field">Thang điểm<input required type="number" min="0.1" max="1000" step="0.1" value={maxScore} onChange={(event) => setMaxScore(event.target.value)} /></label><label className="field">Điểm đạt<input required type="number" min="0" max="1000" step="0.1" value={passingScore} onChange={(event) => setPassingScore(event.target.value)} /></label></div>
            <button className="btn w-full" disabled={busy}>{busy ? "Đang lưu…" : "Tạo kỳ thi"}</button>
          </form>
        </section>

        {exam && (() => {
          const isRag = exam.gradingMode !== "rubric_only";
          return (
            <section className="panel space-y-5" aria-labelledby="exam-materials-title">
              <div>
                <h2 id="exam-materials-title">Tài liệu tham chiếu (Knowledge Base)</h2>
                <p className="muted mt-1 text-sm">Quản lý nguồn kiến thức phục vụ truy xuất RAG khi chấm bài.</p>
              </div>
              <div
                className="space-y-3 rounded-xl border border-slate-200 p-4"
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => {
                  event.preventDefault();
                  void addMaterial(event.dataTransfer.files?.[0]);
                }}
              >
                <h3 className="text-sm font-semibold">Tải tài liệu</h3>
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg py-6 text-center transition hover:bg-slate-50">
                  <CloudUpload className="mb-2 h-7 w-7 text-slate-500" aria-hidden="true" />
                  <span className="text-sm font-medium text-slate-900">Chọn PDF, TXT hoặc Markdown</span>
                  <span className="muted mt-1 text-xs">Tối đa 30 MiB mỗi tài liệu</span>
                  <input
                    type="file"
                    accept=".pdf,.txt,.md"
                    aria-label="Tài liệu tham chiếu cho RAG"
                    className="sr-only"
                    disabled={busy}
                    onChange={(event) => { void addMaterial(event.target.files?.[0]); event.currentTarget.value = ""; }}
                  />
                </label>
                <p className="muted text-xs">Có thể tải nhiều tài liệu tham khảo.</p>
              </div>
              {isRag ? (
                <KnowledgePanel exam={exam} materials={materials} embedded />
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold">Danh sách tài liệu</h3>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                      {materials.length} tài liệu
                    </span>
                  </div>
                  {!materials.length ? (
                    <div className="rounded-xl border border-slate-200 p-6 text-center">
                      <Files className="mx-auto mb-2 h-5 w-5 text-slate-400" aria-hidden="true" />
                      <p className="muted text-sm">Chưa có tài liệu nào.</p>
                    </div>
                  ) : (
                    <ul className="divide-y rounded-xl border border-slate-200">
                      {materials.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
                        <span><strong>{item.filename}</strong><span className="muted"> · {item.kind === "rubric" ? "Rubric đã kiểm tra" : "Tài liệu tham chiếu"}</span></span>
                        <a className="text-blue-700 underline" href={item.downloadUrl}>Tải xuống</a>
                      </li>)}
                    </ul>
                  )}
                </div>
              )}
            </section>
          );
        })()}
      </div>

      {exam && (
        <WorkflowSummary
          examId={exam.id}
          activeFilter={urlWorkflowFilter}
          refreshKey={summaryRefreshKey}
          onSelectFilter={(filter) => updateListParams({ workflowFilter: filter, page: 1 })}
        />
      )}

      {exam && <RubricGenerationPanel key={`rubric-${exam.id}`} exam={exam} materials={materials} onPublished={() => refresh(exam.id)} onUnsyncedChange={setRubricUnsynced} />}

      {exam && (
        <BatchProcessingPanel
          key={`batch-${exam.id}`}
          examId={exam.id}
          totalSubmissions={totalSubmissions}
          onBatchUpdated={() => {
            setSummaryRefreshKey((value) => value + 1);
            void refresh(exam.id);
          }}
        />
      )}

      {exam && (
        <SubmissionList
          key={`submissions-${exam.id}`}
          examId={exam.id}
          page={urlPage}
          search={urlSearch}
          status={urlStatus}
          workflowFilter={urlWorkflowFilter}
          refreshKey={summaryRefreshKey}
          onQueryChange={updateListParams}
          onRefresh={() => setSummaryRefreshKey((value) => value + 1)}
        />
      )}

      {exam && (
        <GradebookPanel
          key={`gradebook-${exam.id}`}
          examId={exam.id}
          search={urlSearch}
          workflowFilter={urlWorkflowFilter}
          refreshKey={summaryRefreshKey}
        />
      )}
    </div>
  );
}
