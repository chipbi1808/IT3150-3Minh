import { Link } from "react-router-dom";
export default function GradingReviewPage() {
  return (
    <section className="panel">
      <h1>Chấm điểm chưa được nối</h1>
      <p className="muted my-4">
        Demo hiện hỗ trợ OCR và duyệt văn bản. RAG và engine chấm điểm sẽ được
        triển khai sau.
      </p>
      <Link className="btn" to="/">
        Về danh sách bài
      </Link>
    </section>
  );
}
