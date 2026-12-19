import { useCallback, useEffect, useRef, useState } from "react";
import { Database, Files } from "lucide-react";
import { api } from "../api/examApi";
import { ErrorMessage } from "./Feedback";
import type { Exam, ExamMaterial, KnowledgeSnapshot } from "../types/web";

type Props = {
  exam: Exam;
  materials: ExamMaterial[];
  embedded?: boolean;
};

function delay(milliseconds: number) {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}

function formatBytes(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

function shortHash(value: string) {
  return `${value.slice(0, 12)}…${value.slice(-8)}`;
}

function snapshotLabel(snapshot: KnowledgeSnapshot, isCurrent: boolean) {
  if (snapshot.job.status === "running") return "Đang lập chỉ mục";
  if (snapshot.status === "ready" && isCurrent) return "Sẵn sàng";
  if (snapshot.status === "ready") return "Bản cũ · không dùng cho chấm mới";
  if (snapshot.status === "failed") return "Thất bại";
  if (snapshot.status === "interrupted") return "Đã gián đoạn · cần thử lại";
  return "Đang chuẩn bị";
}

export default function KnowledgePanel({ exam, materials, embedded = false }: Props) {
  const [snapshots, setSnapshots] = useState<KnowledgeSnapshot[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const requestRevision = useRef(0);
  const activeExamId = useRef(exam.id);
  activeExamId.current = exam.id;

  const references = materials.filter((item) => item.kind === "reference");
  const sourceKey = references.map((item) => `${item.id}:${item.sha256}`).join("|");

  const refresh = useCallback(async () => {
    const revision = ++requestRevision.current;
    setRefreshing(true);
    setError("");
    try {
      const result = await api.knowledgeSnapshots(exam.id);
      if (revision !== requestRevision.current || activeExamId.current !== exam.id) return;
      setSnapshots(result.data);
    } catch (cause) {
      if (revision === requestRevision.current && activeExamId.current === exam.id) {
        setError(cause instanceof Error ? cause.message : "Không tải được trạng thái index");
      }
    } finally {
      if (revision === requestRevision.current && activeExamId.current === exam.id) {
        setRefreshing(false);
      }
    }
  }, [exam.id]);

  useEffect(() => {
    void refresh();
    return () => {
      requestRevision.current += 1;
    };
  }, [refresh, sourceKey]);

  function updateSnapshot(snapshot: KnowledgeSnapshot) {
    setSnapshots((current) =>
      [snapshot, ...current.filter((item) => item.id !== snapshot.id)]
        .sort((left, right) => right.createdAt.localeCompare(left.createdAt))
        .slice(0, 100),
    );
  }

  async function poll(examId: string, snapshotId: string, revision: number) {
    for (let attempt = 0; attempt < 600; attempt += 1) {
      if (requestRevision.current !== revision || activeExamId.current !== examId) return;
      const snapshot = await api.knowledgeSnapshot(examId, snapshotId);
      if (requestRevision.current !== revision || activeExamId.current !== examId) return;
      updateSnapshot(snapshot);
      if (snapshot.job.status !== "running") return;
      await delay(500);
    }
    throw new Error("INDEX_POLL_TIMEOUT");
  }

  async function startBuild(retryOf?: string) {
    if (!exam.id || !references.length || busy) return;
    const revision = ++requestRevision.current;
    setBusy(true);
    setError("");
    try {
      const started = retryOf
        ? await api.retryKnowledgeSnapshot(exam.id, retryOf, crypto.randomUUID())
        : await api.buildKnowledgeSnapshot(exam.id, crypto.randomUUID());
      if (requestRevision.current !== revision || activeExamId.current !== exam.id) return;
      await poll(exam.id, started.snapshotId, revision);
    } catch (cause) {
      if (requestRevision.current === revision && activeExamId.current === exam.id) {
        setError(cause instanceof Error ? cause.message : "Không lập được chỉ mục tài liệu");
      }
    } finally {
      if (requestRevision.current === revision && activeExamId.current === exam.id) {
        setBusy(false);
      }
    }
  }

  const currentSnapshot = snapshots.find((item) => item.id === exam.currentKnowledgeSnapshotId);
  const latestSnapshot = snapshots[0];
  const ready = Boolean(
    exam.retrievalReady && currentSnapshot?.status === "ready" &&
    currentSnapshot.manifestHash === exam.currentKnowledgeManifestHash,
  );
  const documentsByHash = new Map(
    (currentSnapshot?.indexedManifest?.documents || []).map((document) => [document.sha256, document]),
  );
  const sourcePinsMatch = (snapshot: KnowledgeSnapshot) => {
    const expected = references.map((item) => `${item.id}:${item.sha256}`).sort();
    const pinned = snapshot.manifest.sources.map((item) => `${item.materialId}:${item.sha256}`).sort();
    return expected.length === pinned.length && expected.every((item, index) => item === pinned[index]);
  };
  const currentPins = new Set(
    (currentSnapshot?.manifest.sources || []).map((source) => `${source.materialId}:${source.sha256}`),
  );
  const hasRunning = snapshots.some((snapshot) => snapshot.job.status === "running");
  const rubrics = materials.filter((item) => item.kind === "rubric");
  const totalMaterials = references.length + rubrics.length;
  const indexedDocsCount = ready ? (currentSnapshot?.indexedManifest?.documents.length || 0) : 0;
  const indexedChunksCount = ready ? (currentSnapshot?.indexedManifest?.chunks || 0) : 0;

  const statusBadge = hasRunning
    ? { label: "Đang lập chỉ mục", cls: "bg-blue-50 text-blue-700" }
    : ready
      ? { label: "Sẵn sàng", cls: "bg-emerald-50 text-emerald-700" }
      : latestSnapshot?.status === "failed"
        ? { label: "Thất bại", cls: "bg-red-50 text-red-700" }
        : { label: "Chưa sẵn sàng", cls: "bg-orange-50 text-orange-700" };

  if (embedded) {
    return (
      <div className="min-w-0 space-y-5" aria-labelledby="knowledge-panel-title">
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Danh sách tài liệu</h3>
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
              {totalMaterials} tài liệu
            </span>
          </div>
          {!totalMaterials ? (
            <div className="rounded-xl border border-slate-200 p-6 text-center">
              <Files className="mx-auto mb-2 h-5 w-5 text-slate-400" aria-hidden="true" />
              <p className="muted text-sm">Chưa có tài liệu nào.</p>
            </div>
          ) : (
            <ul className="divide-y rounded-xl border border-slate-200">
              {references.map((material) => {
                const indexed = ready && currentPins.has(`${material.id}:${material.sha256}`);
                const document = indexed ? documentsByHash.get(material.sha256) : undefined;
                return (
                  <li key={material.id} className="flex min-w-0 flex-wrap items-center justify-between gap-3 p-3 text-sm">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong className="break-all">{material.filename}</strong>
                        <span className={`rounded-full px-2 py-0.5 text-xs ${indexed ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>
                          {indexed ? "Đã index" : "Chờ lập chỉ mục"}
                        </span>
                      </div>
                      <p className="muted mt-1 break-all text-xs" title={material.sha256}>
                        Phiên bản {material.id.slice(0, 8)} · SHA-256 {shortHash(material.sha256)} · {formatBytes(material.size)}
                        {document ? ` · ${document.chunks} chunks${document.pages ? ` · ${document.pages} trang` : ""}` : ""}
                      </p>
                    </div>
                    <a className="shrink-0 text-blue-700 underline" href={material.downloadUrl}>
                      Mở đúng bản nguồn
                    </a>
                  </li>
                );
              })}
              {rubrics.map((item) => (
                <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
                  <span>
                    <strong>{item.filename}</strong>
                    <span className="muted"> · Rubric đã kiểm tra</span>
                  </span>
                  <a className="text-blue-700 underline" href={item.downloadUrl}>Tải xuống</a>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-4 border-t border-slate-200 pt-4">
          <div className="flex items-center justify-between gap-2">
            <h3 id="knowledge-panel-title" className="text-sm font-semibold">Trạng thái Knowledge Base</h3>
            <button
              type="button"
              className="text-xs text-slate-500 underline hover:text-slate-800 disabled:opacity-50"
              disabled={refreshing || busy}
              onClick={() => void refresh()}
            >
              {refreshing ? "Đang cập nhật…" : "Cập nhật trạng thái"}
            </button>
          </div>
          <ErrorMessage message={error} />

          <div className="space-y-2.5 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span className="muted">Trạng thái</span>
              <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${statusBadge.cls}`}>
                {statusBadge.label}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="muted">Số tài liệu đã index</span>
              <span className="font-semibold text-slate-900">{indexedDocsCount}</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="muted">Số chunks</span>
              <span className="font-semibold text-slate-900">{indexedChunksCount}</span>
            </div>
          </div>

          <div className="space-y-2">
            <button
              type="button"
              className="btn-primary w-full gap-2"
              disabled={!references.length || busy || hasRunning}
              onClick={() => void startBuild()}
            >
              <Database className="h-4 w-4" aria-hidden="true" />
              {busy ? "Đang lập chỉ mục…" : "Lập chỉ mục tài liệu"}
            </button>
            <p className="muted text-xs">
              {!references.length
                ? "Cần có tài liệu trước khi lập chỉ mục."
                : hasRunning
                  ? "Đang xử lý một generation. Trạng thái cập nhật sau khi hoàn tất."
                  : latestSnapshot?.status === "failed"
                    ? "Lập chỉ mục thất bại. Xem lỗi theo nguồn trong lịch sử bên dưới rồi thử lại."
                    : ready
                      ? "Knowledge Base đã sẵn sàng cho truy xuất RAG."
                      : currentSnapshot || exam.currentKnowledgeSnapshotId
                        ? "Bộ tài liệu đã thay đổi. Cần lập chỉ mục lại trước khi chấm mới."
                        : "Tài liệu đã lưu nhưng chưa lập chỉ mục."}
            </p>
          </div>

          {snapshots.length > 0 && (
            <details className="rounded-lg border border-slate-200 p-3">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                Lịch sử generation ({snapshots.length})
              </summary>
              <ul className="mt-3 divide-y">
                {snapshots.map((snapshot) => {
                  const isCurrent = ready && snapshot.id === exam.currentKnowledgeSnapshotId;
                  return (
                    <li key={snapshot.id} className="space-y-2 py-3 text-sm">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <strong>Generation {snapshot.generationId ? shortHash(snapshot.generationId) : snapshot.id.slice(0, 8)}</strong>
                          <span className="muted"> · {new Date(snapshot.createdAt).toLocaleString()}</span>
                        </div>
                        <span className="rounded-full border px-2 py-1 text-xs">{snapshotLabel(snapshot, isCurrent)}</span>
                      </div>
                      <p className="muted break-all text-xs" title={snapshot.manifestHash}>
                        Manifest {shortHash(snapshot.manifestHash)} · {snapshot.manifest.sources.length} nguồn
                        {snapshot.indexedManifest ? ` · ${snapshot.indexedManifest.chunks} chunks` : ""}
                      </p>
                      {snapshot.sourceErrors.length > 0 && <ul className="space-y-1 rounded bg-red-50 p-2 text-xs text-red-800">
                        {snapshot.sourceErrors.map((item) => {
                          const sourceName = materials.find((material) => material.id === item.materialId)?.filename || item.materialId;
                          return <li key={`${item.materialId}:${item.errorCode}`}><strong>{sourceName}:</strong> {item.errorCode}</li>;
                        })}
                      </ul>}
                      {snapshot.job.errorCode && <p className="text-xs text-red-800">Mã lỗi generation: {snapshot.job.errorCode}</p>}
                      {(snapshot.status === "failed" || snapshot.status === "interrupted") && (
                        sourcePinsMatch(snapshot) ? (
                          <button className="btn" disabled={busy || hasRunning} onClick={() => void startBuild(snapshot.id)}>
                            Thử lại bằng generation mới
                          </button>
                        ) : <p className="text-xs muted">Bộ nguồn đã đổi; dùng nút lập chỉ mục để tạo generation theo nguồn hiện tại.</p>
                      )}
                    </li>
                  );
                })}
              </ul>
            </details>
          )}
        </div>
      </div>
    );
  }

  return (
    <section className="panel min-w-0 space-y-4" aria-labelledby="knowledge-panel-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="knowledge-panel-title">Chỉ mục tài liệu tham khảo</h2>
          <p className="muted mt-1 text-sm">
            Tạo generation theo yêu cầu. Tải PDF và chạy OCR vẫn dùng được khi tài liệu chưa index.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className="btn" disabled={refreshing || busy} onClick={() => void refresh()}>
            {refreshing ? "Đang cập nhật…" : "Cập nhật trạng thái"}
          </button>
          <button
            className="btn-primary"
            disabled={!references.length || busy || hasRunning}
            onClick={() => void startBuild()}
          >
            {busy ? "Đang lập chỉ mục…" : "Lập chỉ mục tài liệu"}
          </button>
        </div>
      </div>
      <ErrorMessage message={error} />

      {!references.length ? (
        <p className="rounded-lg border border-dashed p-3 text-sm muted">
          Chưa có tài liệu tham khảo. Hãy tải TXT, Markdown hoặc PDF có lớp văn bản ở phần Tài liệu kỳ thi.
        </p>
      ) : !ready ? (
        <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
          {hasRunning
            ? "Đang xử lý một generation. Trạng thái cập nhật sau khi thao tác lập chỉ mục hoàn tất hoặc khi bạn bấm cập nhật."
            : latestSnapshot?.status === "failed"
              ? "Lập chỉ mục thất bại. Xem lỗi theo nguồn bên dưới rồi thử lại bằng generation mới."
              : currentSnapshot || exam.currentKnowledgeSnapshotId
                ? "Bộ tài liệu đã thay đổi. Generation cũ vẫn được lưu nhưng không dùng cho chấm mới cho đến khi lập chỉ mục lại."
                : "Tài liệu đã lưu nhưng chưa có generation sẵn sàng. Chưa thể truy xuất evidence từ bộ tài liệu này."}
        </p>
      ) : (
        <p className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-900">
          Generation hiện hành đã sẵn sàng · {currentSnapshot?.indexedManifest?.documents.length || 0} nguồn · {currentSnapshot?.indexedManifest?.chunks || 0} chunks.
        </p>
      )}

      <div className="space-y-2">
        <h3 className="text-sm font-semibold">Bộ tài liệu hiện tại</h3>
        <ul className="divide-y rounded-lg border">
          {references.map((material) => {
            const indexed = ready && currentPins.has(`${material.id}:${material.sha256}`);
            const document = indexed ? documentsByHash.get(material.sha256) : undefined;
            return (
              <li key={material.id} className="flex min-w-0 flex-wrap items-center justify-between gap-3 p-3 text-sm">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <strong className="break-all">{material.filename}</strong>
                    <span className={`rounded-full px-2 py-0.5 text-xs ${indexed ? "bg-emerald-100 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>
                      {indexed ? "Đã index" : "Chờ lập chỉ mục"}
                    </span>
                  </div>
                  <p className="muted mt-1 break-all text-xs" title={material.sha256}>
                    Phiên bản {material.id.slice(0, 8)} · SHA-256 {shortHash(material.sha256)} · {formatBytes(material.size)}
                    {document ? ` · ${document.chunks} chunks${document.pages ? ` · ${document.pages} trang` : ""}` : ""}
                  </p>
                </div>
                <a className="shrink-0 text-blue-700 underline" href={material.downloadUrl}>
                  Mở đúng bản nguồn
                </a>
              </li>
            );
          })}
        </ul>
      </div>

      <details className="rounded-lg border p-3">
        <summary className="cursor-pointer text-sm font-semibold">Lịch sử generation ({snapshots.length})</summary>
        {!snapshots.length ? <p className="mt-3 text-sm muted">Chưa có generation nào.</p> :
          <ul className="mt-3 divide-y">
            {snapshots.map((snapshot) => {
              const isCurrent = ready && snapshot.id === exam.currentKnowledgeSnapshotId;
              return (
                <li key={snapshot.id} className="space-y-2 py-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <strong>Generation {snapshot.generationId ? shortHash(snapshot.generationId) : snapshot.id.slice(0, 8)}</strong>
                      <span className="muted"> · {new Date(snapshot.createdAt).toLocaleString()}</span>
                    </div>
                    <span className="rounded-full border px-2 py-1 text-xs">{snapshotLabel(snapshot, isCurrent)}</span>
                  </div>
                  <p className="muted break-all text-xs" title={snapshot.manifestHash}>
                    Manifest {shortHash(snapshot.manifestHash)} · {snapshot.manifest.sources.length} nguồn
                    {snapshot.indexedManifest ? ` · ${snapshot.indexedManifest.chunks} chunks` : ""}
                  </p>
                  {snapshot.sourceErrors.length > 0 && <ul className="space-y-1 rounded bg-red-50 p-2 text-xs text-red-800">
                    {snapshot.sourceErrors.map((item) => {
                      const sourceName = materials.find((material) => material.id === item.materialId)?.filename || item.materialId;
                      return <li key={`${item.materialId}:${item.errorCode}`}><strong>{sourceName}:</strong> {item.errorCode}</li>;
                    })}
                  </ul>}
                  {snapshot.job.errorCode && <p className="text-xs text-red-800">Mã lỗi generation: {snapshot.job.errorCode}</p>}
                  {(snapshot.status === "failed" || snapshot.status === "interrupted") && (
                    sourcePinsMatch(snapshot) ? (
                      <button className="btn" disabled={busy || hasRunning} onClick={() => void startBuild(snapshot.id)}>
                        Thử lại bằng generation mới
                      </button>
                    ) : <p className="text-xs muted">Bộ nguồn đã đổi; dùng nút lập chỉ mục để tạo generation theo nguồn hiện tại.</p>
                  )}
                </li>
              );
            })}
          </ul>}
      </details>

      <div className="grid gap-2 rounded-lg bg-slate-50 p-3 text-xs sm:grid-cols-2">
        <p><strong>Rubric:</strong> {exam.rubricRevision ? "đã khóa revision" : "chưa có revision hợp lệ"}</p>
        <p><strong>Knowledge:</strong> {ready ? "snapshot hiện hành sẵn sàng" : "chưa sẵn sàng cho truy xuất"}</p>
        <p className="sm:col-span-2 muted">Mỗi bài vẫn cần AnswerSet hiện hành và approved snapshot riêng trước khi chấm. Trạng thái knowledge không cản upload bài hoặc chạy OCR.</p>
      </div>
    </section>
  );
}
