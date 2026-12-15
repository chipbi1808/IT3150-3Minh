export interface RestorationReviewItem {
  page: number;
  text: string;
  reason: string;
}

interface RestorationReviewPanelProps {
  items?: RestorationReviewItem[];
  pageNumbers: readonly number[];
  onOpenPage: (pageNumber: number) => void;
}

export default function RestorationReviewPanel({ items = [], pageNumbers, onOpenPage }: RestorationReviewPanelProps) {
  return (
    <details open className="rounded-lg border border-amber-200 bg-amber-50/60 p-3">
      <summary className="cursor-pointer list-inside font-medium text-amber-950">
        Đoạn cần đối chiếu với ảnh ({items.length})
      </summary>
      <p className="mb-3 mt-2 text-xs text-slate-600">
        Ghi chú của LLM trên bản khôi phục ban đầu. Sửa nội dung không tự cập nhật ghi chú này.
      </p>
      {items.length === 0 ? (
        <p role="status" className="text-sm text-slate-700">LLM không đánh dấu đoạn cần xem lại.</p>
      ) : (
        <ul className="max-h-56 space-y-3 overflow-y-auto pr-1">
          {items.map((item, index) => {
            const pageExists = pageNumbers.includes(item.page);
            return (
              <li key={`${item.page}-${index}`} className="rounded-md border border-amber-100 bg-white p-3">
                <p className="text-xs font-semibold text-slate-700">Trang {item.page}</p>
                <p className="mt-1 whitespace-pre-wrap break-words rounded border bg-slate-50 p-2 text-sm">{item.text}</p>
                <p className="mt-2 whitespace-pre-wrap break-words text-sm text-slate-700">{item.reason}</p>
                <button
                  type="button"
                  className="btn mt-2"
                  disabled={!pageExists}
                  onClick={() => onOpenPage(item.page)}
                >
                  {pageExists ? `Xem trang ${item.page}` : `Không tìm thấy trang ${item.page}`}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </details>
  );
}
