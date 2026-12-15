export function ErrorMessage({ message }: { message: string }) {
  return message ? (
    <div
      role="alert"
      className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
    >
      {message}
    </div>
  ) : null;
}
export function Status({ value }: { value: string }) {
  const labels: Record<string, string> = {
    UPLOADED: "Đã tải bài",
    complete: "Hoàn tất",
    OCR_PROCESSING: "Đang OCR",
    OCR_PARTIAL: "OCR chưa đủ trang",
    OCR_NEEDS_REVIEW: "Chờ duyệt văn bản",
    OCR_APPROVED: "Đã duyệt",
    pending: "Chờ chạy",
    running: "Đang xử lý",
    succeeded: "Thành công",
    failed: "Lỗi",
    unknown_outcome: "Chưa rõ kết quả",
    blocked: "Đang bị chặn",
    interrupted: "Đã gián đoạn",
    partial: "Hoàn tất một phần",
    needs_review: "Cần giảng viên xem lại",
    noEvidence: "Không có dẫn chứng",
    completed: "Đã tìm dẫn chứng",
    noAnswer: "Đã xác nhận không có bài làm",
    not_started: "Chưa chạy",
  };
  return (
    <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium">
      {labels[value] || value}
    </span>
  );
}
