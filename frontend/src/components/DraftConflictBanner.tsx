interface Props {
  hasConflict: boolean;
  hasUnsynced: boolean;
  localPreview?: string;
  remotePreview?: string;
  busy?: boolean;
  onKeepLocal: () => void;
  onUseRemote: () => void;
  onClearLocal?: () => void;
}

export default function DraftConflictBanner({
  hasConflict,
  hasUnsynced,
  localPreview,
  remotePreview,
  busy = false,
  onKeepLocal,
  onUseRemote,
  onClearLocal,
}: Props) {
  if (!hasConflict && !hasUnsynced) return null;
  if (!hasConflict) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-950">
        <span>Đang có bản nháp cục bộ chưa đồng bộ xong lên server.</span>
        {onClearLocal && (
          <button type="button" className="underline" disabled={busy} onClick={onClearLocal}>
            Xóa bản cục bộ
          </button>
        )}
      </div>
    );
  }
  return (
    <div role="alert" className="space-y-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-950">
      <p className="font-semibold">Phát hiện xung đột bản nháp với tab hoặc phiên khác</p>
      <p className="text-xs">
        Nội dung trên server đã thay đổi trước khi bạn lưu. Chọn giữ bản đang sửa trong tab này hoặc tải lại bản mới nhất từ server.
      </p>
      {(localPreview !== undefined || remotePreview !== undefined) && (
        <div className="grid gap-2 md:grid-cols-2 text-xs">
          {localPreview !== undefined && (
            <div className="rounded border border-red-200 bg-white p-2">
              <strong className="block text-slate-700">Bản của bạn (cục bộ):</strong>
              <p className="mt-1 line-clamp-3 whitespace-pre-wrap font-mono text-slate-800">{localPreview || "—"}</p>
            </div>
          )}
          {remotePreview !== undefined && (
            <div className="rounded border border-red-200 bg-white p-2">
              <strong className="block text-slate-700">Bản trên server:</strong>
              <p className="mt-1 line-clamp-3 whitespace-pre-wrap font-mono text-slate-800">{remotePreview || "—"}</p>
            </div>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary text-xs" disabled={busy} onClick={onKeepLocal}>
          Giữ bản của tôi (lưu đè)
        </button>
        <button type="button" className="btn text-xs" disabled={busy} onClick={onUseRemote}>
          Tải bản trên server
        </button>
      </div>
    </div>
  );
}
