import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/examApi";
import { ErrorMessage } from "../components/Feedback";
import type { Exam, Submission } from "../types/web";

interface PdfEntry {
  id: string;
  file: File;
  studentId: string;
  studentName: string;
  intent: string;
  status: string;
  completed?: boolean;
}

export default function PdfUploadPage() {
  const { examId = "" } = useParams();
  const [exam, setExam] = useState<Exam | null>(null);
  const [existing, setExisting] = useState<Submission[]>([]);
  const [entries, setEntries] = useState<PdfEntry[]>([]);
  const [uploaded, setUploaded] = useState<Submission[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.exam(examId), api.list(examId, 1, 100)]).then(([value, list]) => {
      if (!active) return;
      setExam(value);
      setExisting(list.data);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "Không tải được kỳ thi");
    });
    return () => { active = false; };
  }, [examId]);

  function selectFiles(files: File[]) {
    setEntries([]);
    setUploaded([]);
    setError("");
    if (files.length > 20 || files.reduce((sum, file) => sum + file.size, 0) > 60 * 1024 * 1024) {
      setError("Chọn tối đa 20 PDF, tổng dung lượng không quá 60 MiB.");
      return;
    }
    if (files.some((file) => file.size > 30 * 1024 * 1024 || !file.name.toLowerCase().endsWith(".pdf"))) {
      setError("Mỗi file phải là PDF và không vượt quá 30 MiB.");
      return;
    }
    setEntries(files.map((file) => ({
      id: crypto.randomUUID(),
      file,
      studentId: file.name.replace(/\.pdf$/i, "").trim(),
      studentName: "",
      intent: crypto.randomUUID(),
      status: "Chờ tải lên",
    })));
  }

  const conflicts = useMemo(() => {
    const seen = new Set<string>();
    const values = new Set<string>();
    for (const row of entries) {
      if (row.completed) continue;
      const id = row.studentId.trim();
      if (!id) { values.add(row.id); continue; }
      if (existing.some((sub) => sub.studentId === id) || seen.has(id)) values.add(row.id);
      seen.add(id);
    }
    return values;
  }, [entries, existing]);

  function editEntry(id: string, field: "studentId" | "studentName", value: string) {
    setEntries((rows) => rows.map((row) => row.id === id ? { ...row, [field]: value, intent: crypto.randomUUID() } : row));
  }

  async function uploadAll() {
    const pending = entries.filter((row) => !row.completed);
    if (busy || !pending.length || conflicts.size) return;
    setBusy(true);
    setError("");
    const results: Submission[] = [];
    for (const row of pending) {
      setEntries((items) => items.map((item) => item.id === row.id ? { ...item, status: "Đang chuyển trang PDF" } : item));
      try {
        const submission = await api.uploadPdf(examId, row.file, row.studentId.trim(), row.studentName.trim(), row.intent);
        results.push(submission);
        setEntries((items) => items.map((item) => item.id === row.id ? { ...item, completed: true, status: `Đã tạo bài · ${submission.pages.length} trang` } : item));
      } catch (cause) {
        const message = cause instanceof Error ? cause.message : "Lỗi tải PDF";
        setEntries((items) => items.map((item) => item.id === row.id ? { ...item, status: `Lỗi · ${message}` } : item));
      }
    }
    setUploaded((items) => [...items, ...results]);
    setExisting((items) => [...results, ...items]);
    if (results.length < pending.length) setError("Một số PDF chưa tải được. Xem trạng thái từng file; bài thành công đã được giữ lại.");
    setBusy(false);
  }

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <section className="panel flex flex-wrap items-center justify-between gap-3">
        <div><p className="eyebrow">{exam?.title || "Kỳ thi"}</p><h1>Tải bài làm PDF</h1><p className="muted">Mỗi PDF là một bài. MSSV được lấy từ tên file và có thể sửa trước khi tải.</p></div>
        <Link className="btn" to="/">Quay lại kỳ thi</Link>
      </section>
      <ErrorMessage message={error} />
      <section className="panel space-y-4">
        <label className="field">Chọn các bài PDF<input type="file" accept="application/pdf,.pdf" multiple disabled={busy} onChange={(event) => selectFiles(Array.from(event.target.files || []))} /></label>
        <p className="muted text-sm">Tối đa 20 file mỗi đợt, 30 MiB mỗi PDF và 20 trang. PDF gốc được giữ lại; mỗi trang được chuyển thành ảnh theo thứ tự.</p>
        {!!entries.length && <div className="overflow-x-auto"><table className="w-full min-w-[660px] text-left text-sm"><thead><tr className="border-b text-slate-500"><th>File</th><th>MSSV</th><th>Họ tên (tùy chọn)</th><th>Trang</th><th>Trạng thái</th></tr></thead><tbody>
          {entries.map((row) => <tr key={row.id} className="border-b last:border-0"><td><strong>{row.file.name}</strong><div className="muted">{(row.file.size / 1024 / 1024).toFixed(1)} MiB</div></td><td><input aria-label={`MSSV của ${row.file.name}`} className="w-32 rounded border p-2" value={row.studentId} disabled={busy || row.completed} onChange={(event) => editEntry(row.id, "studentId", event.target.value)} />{conflicts.has(row.id) && <p className="mt-1 text-xs text-red-700">MSSV trùng hoặc đang để trống</p>}</td><td><input aria-label={`Họ tên của ${row.file.name}`} className="w-40 rounded border p-2" value={row.studentName} disabled={busy || row.completed} onChange={(event) => editEntry(row.id, "studentName", event.target.value)} /></td><td>{row.status.includes("Đã tạo bài") ? row.status.split("·")[1] : "Kiểm tra khi tải"}</td><td>{row.status}</td></tr>)}
        </tbody></table></div>}
        <button className="btn-primary" disabled={busy || !exam || !entries.some((row) => !row.completed) || conflicts.size > 0} onClick={() => void uploadAll()}>{busy ? "Đang xử lý từng PDF…" : `Tạo ${entries.filter((row) => !row.completed).length || ""} bài làm`}</button>
      </section>
      {!!uploaded.length && <section className="panel space-y-3"><h2>Bài đã sẵn sàng</h2><ul className="divide-y">{uploaded.map((sub) => <li key={sub.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><span><strong>{sub.studentName}</strong> · {sub.studentId} · {sub.pages.length} trang</span><Link className="text-blue-700 underline" to={`/exams/${examId}/submissions/${sub.id}`}>Mở bài và chạy OCR</Link></li>)}</ul></section>}
    </div>
  );
}
