import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/examApi";
import { ErrorMessage } from "../components/Feedback";
export default function ImagePrepPage() {
  const navigate = useNavigate();
  const [files, setFiles] = useState<File[]>([]);
  const [urls, setUrls] = useState<string[]>([]);
  const [studentId, setStudentId] = useState("");
  const [studentName, setStudentName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const intent = useRef(crypto.randomUUID());
  useEffect(() => {
    const values = files.map((file) => URL.createObjectURL(file));
    setUrls(values);
    return () => values.forEach(URL.revokeObjectURL);
  }, [files]);
  function choose(selected: File[]) {
    intent.current = crypto.randomUUID();
    if (
      selected.length > 20 ||
      selected.some(
        (file) =>
          !["image/png", "image/jpeg"].includes(file.type) ||
          file.size > 15 * 1024 * 1024,
      ) ||
      selected.reduce((n, f) => n + f.size, 0) > 60 * 1024 * 1024
    ) {
      setError("Chọn tối đa 20 ảnh PNG/JPEG, mỗi ảnh ≤15 MiB và tổng ≤60 MiB.");
      return;
    }
    setFiles(selected);
    setError("");
  }
  function move(index: number, delta: number) {
    const next = [...files];
    [next[index], next[index + delta]] = [next[index + delta], next[index]];
    choose(next);
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const data = new FormData();
    data.set(
      "metadata",
      JSON.stringify({ examId: "exam-demo", studentId, studentName }),
    );
    files.forEach((file) => data.append("images", file));
    try {
      const sub = await api.upload(data, intent.current);
      navigate(`/ocr/${sub.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload không thành công");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={(event) => void submit(event)} className="space-y-5">
      <section className="panel">
        <p className="eyebrow">Bước 1 / Tải ảnh</p>
        <h1>Chuẩn bị bài làm</h1>
        <p className="muted">
          Ảnh gốc được giữ nguyên. Sắp xếp các trang theo thứ tự đọc trước khi
          lưu.
        </p>
      </section>
      <ErrorMessage message={error} />
      <div className="grid gap-5 lg:grid-cols-[1fr_2fr]">
        <section className="panel space-y-4">
          <h2>Thông tin bài làm</h2>
          <label className="field">
            Mã sinh viên
            <input
              required
              maxLength={80}
              value={studentId}
              onChange={(e) => {
                setStudentId(e.target.value);
                intent.current = crypto.randomUUID();
              }}
            />
          </label>
          <label className="field">
            Họ tên
            <input
              required
              maxLength={160}
              value={studentName}
              onChange={(e) => {
                setStudentName(e.target.value);
                intent.current = crypto.randomUUID();
              }}
            />
          </label>
          <label className="field">
            Ảnh PNG/JPEG
            <input
              type="file"
              multiple
              accept="image/png,image/jpeg"
              disabled={busy}
              onChange={(e) => choose(Array.from(e.target.files || []))}
            />
          </label>
          <p className="muted text-xs">
            Tối đa 15 MiB và 20 triệu pixel/ảnh. Demo không cắt/xoay thủ công.
          </p>
          <button
            type="submit"
            className="btn-primary w-full"
            disabled={busy || !files.length}
          >
            {busy ? "Đang lưu ảnh…" : "Lưu ảnh & mở OCR"}
          </button>
        </section>
        <section className="panel">
          <h2 className="mb-4">Thứ tự trang · {files.length} ảnh</h2>
          {!files.length && (
            <div className="rounded-lg border-2 border-dashed p-12 text-center text-slate-400">
              Chọn ảnh để xem trước
            </div>
          )}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {files.map((file, index) => (
              <article
                key={`${index}:${file.name}`}
                className="rounded-lg border p-3"
              >
                <img
                  className="h-48 w-full bg-slate-100 object-contain"
                  src={urls[index]}
                  alt={`Trang ${index + 1}`}
                />
                <p className="mt-2 truncate text-sm">
                  {index + 1}. {file.name}
                </p>
                <div className="mt-2 flex gap-2">
                  <button
                    type="button"
                    className="btn"
                    aria-label={`Đưa trang ${index + 1} lên`}
                    disabled={busy || index === 0}
                    onClick={() => move(index, -1)}
                  >
                    ↑ Lên
                  </button>
                  <button
                    type="button"
                    className="btn"
                    aria-label={`Đưa trang ${index + 1} xuống`}
                    disabled={busy || index === files.length - 1}
                    onClick={() => move(index, 1)}
                  >
                    ↓ Xuống
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>
      </div>
    </form>
  );
}
