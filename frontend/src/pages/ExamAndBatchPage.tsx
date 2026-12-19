import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/examApi";
import { ErrorMessage, Status } from "../components/Feedback";
import KnowledgePanel from "../components/KnowledgePanel";
import type { Exam, ExamMaterial, Submission } from "../types/web";

export default function ExamAndBatchPage() {
  const [params, setParams] = useSearchParams();
  const [exams, setExams] = useState<Exam[]>([]);
  const examId = params.get("exam") || "";
  const [exam, setExam] = useState<Exam | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [materials, setMaterials] = useState<ExamMaterial[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [maxScore, setMaxScore] = useState("10");
  const [passingScore, setPassingScore] = useState("5");
  const refreshRevision = useRef(0);
  const rubricTemplate = JSON.stringify(
    {
      questions: [
        {
          number: 1,
          prompt: "Nội dung câu hỏi",
          maxScore: exam?.maxScore ?? 10,
          criteria: [{ id: "q1-c1", description: "Tiêu chí chấm", maxScore: exam?.maxScore ?? 10 }],
        },
      ],
    },
    null,
    2,
  );

  const refresh = useCallback(async (identity: string) => {
    if (!identity) return;
    const revision = ++refreshRevision.current;
    setExam(null);
    setSubmissions([]);
    setMaterials([]);
    try {
      const [examData, list, materialList] = await Promise.all([
        api.exam(identity),
        api.list(identity),
        api.materials(identity),
      ]);
      if (revision !== refreshRevision.current) return;
      setExam(examData);
      setSubmissions(list.data);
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
    void refresh(examId);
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

  async function addMaterial(kind: "reference" | "rubric", file?: File) {
    if (!examId || !file || busy) return;
    setBusy(true);
    try {
      await api.uploadMaterial(examId, kind, file, crypto.randomUUID());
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
          {exam && <div className="rounded-lg bg-slate-50 p-3 text-sm">
            <p><strong>Môn:</strong> {exam.subject || "Chưa nhập"}</p>
            <p><strong>Thang điểm:</strong> {exam.maxScore ?? 10} · Đạt: {exam.passingScore ?? 5}</p>
            <p><strong>Bài làm:</strong> {submissions.length}</p>
          </div>}
          <form onSubmit={(event) => void createExam(event)} className="space-y-3 border-t pt-4">
            <h3 className="font-semibold">Tạo kỳ thi mới</h3>
            <label className="field">Tên kỳ thi<input required maxLength={160} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
            <label className="field">Môn học<input required maxLength={160} value={subject} onChange={(event) => setSubject(event.target.value)} /></label>
            <div className="grid grid-cols-2 gap-3"><label className="field">Thang điểm<input required type="number" min="0.1" max="1000" step="0.1" value={maxScore} onChange={(event) => setMaxScore(event.target.value)} /></label><label className="field">Điểm đạt<input required type="number" min="0" max="1000" step="0.1" value={passingScore} onChange={(event) => setPassingScore(event.target.value)} /></label></div>
            <button className="btn w-full" disabled={busy}>{busy ? "Đang lưu…" : "Tạo kỳ thi"}</button>
          </form>
        </section>

        {exam && <section className="panel space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><h2>Tài liệu kỳ thi</h2><p className="muted mt-1 text-sm">Quản lý tài liệu tham chiếu và rubric cho kỳ thi.</p></div>
            <a className="text-sm text-blue-700 underline" href={`data:application/json;charset=utf-8,${encodeURIComponent(rubricTemplate)}`} download="rubric-template.json">Tải mẫu rubric JSON</a>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <label className="field rounded-lg border p-4">Tài liệu tham chiếu cho RAG
              <input type="file" accept=".pdf,.txt,.md" disabled={busy} onChange={(event) => { void addMaterial("reference", event.target.files?.[0]); event.currentTarget.value = ""; }} />
              <span className="muted text-xs">PDF, TXT hoặc Markdown · tối đa 30 MiB · lập chỉ mục riêng sau khi tải</span>
            </label>
            <label className="field rounded-lg border p-4">Rubric chấm điểm
              <input type="file" accept="application/json,.json" disabled={busy} onChange={(event) => { void addMaterial("rubric", event.target.files?.[0]); event.currentTarget.value = ""; }} />
              <span className="muted text-xs">JSON theo mẫu · tổng điểm tiêu chí phải bằng thang điểm kỳ thi</span>
            </label>
          </div>
          <ul className="divide-y rounded-lg border">
            {!materials.length && <li className="p-3 text-sm muted">Chưa có tài liệu.</li>}
            {materials.map((item) => <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
              <span><strong>{item.filename}</strong><span className="muted"> · {item.kind === "rubric" ? "Rubric đã kiểm tra" : "Tài liệu tham chiếu"}</span></span>
              <a className="text-blue-700 underline" href={item.downloadUrl}>Tải xuống</a>
            </li>)}
          </ul>
        </section>}
      </div>

      {exam && <KnowledgePanel exam={exam} materials={materials} />}

      {exam && <section className="panel space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div><h2>Danh sách sinh viên</h2><p className="muted text-sm">Mỗi PDF được nhận diện thành một bài theo MSSV trong tên tệp.</p></div>
          <button className="btn" onClick={() => void refresh(exam.id)}>Làm mới</button>
        </div>
        {!submissions.length ? <p className="muted">Chưa có bài làm trong kỳ thi này.</p> :
          <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr className="border-b text-slate-500"><th>Sinh viên</th><th>Trang</th><th>Trạng thái</th><th /></tr></thead><tbody>
            {submissions.map((sub) => <tr key={sub.id} className="border-b last:border-0"><td><strong>{sub.studentName || sub.studentId}</strong><div className="muted">{sub.studentId}</div></td><td>{sub.pages.length}</td><td><Status value={sub.status} /></td><td><Link className="text-blue-700 underline" to={`/exams/${exam.id}/submissions/${sub.id}`}>Mở bài làm</Link></td></tr>)}
          </tbody></table></div>}
      </section>}
    </div>
  );
}
