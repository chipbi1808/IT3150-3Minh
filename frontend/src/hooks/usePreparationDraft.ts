import { useCallback, useEffect, useRef, useState } from "react";
import { useWorkflowConfig } from "./useWorkflowConfig";
import { useBlocker } from "react-router-dom";
import type { GeneratedRubric, GenerationQuestion } from "../types/web";
import {
  readIndexedDbDraft,
  readLocalDraft,
  removeLocalDraft,
  sanitizeDraftBase,
  writeLocalDraft,
} from "../utils/draftPersistence";

export type PreparationInputMode = "paste" | "upload" | "questions";

type Preparation = {
  inputMode?: PreparationInputMode;
  preparationRunId?: string | null;
  questions: GenerationQuestion[];
  draft: GeneratedRubric | null;
  runId: string | null;
  edited: boolean;
  examText: string;
  answerText: string;
};
type Saved<T> = { revision: number; data: T; base?: Record<string, unknown>; baseStale?: boolean; staleReasons?: string[] };
type Backup<T> = { revision: number; data: T; base?: Record<string, unknown>; key: string };

export interface DraftConflict<T> {
  localData: T;
  localBase?: Record<string, unknown>;
  remoteData: T | null;
  remoteRevision: number;
}

export function useNavigationGuard(
  when: boolean,
  message: string,
  allowSamePath = false,
) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) => {
      if (!when) return false;
      if (allowSamePath && currentLocation.pathname === nextLocation.pathname) {
        return false;
      }
      return (
        currentLocation.pathname !== nextLocation.pathname ||
        currentLocation.search !== nextLocation.search
      );
    },
  );

  useEffect(() => {
    if (blocker.state !== "blocked") return;
    if (window.confirm(message)) {
      blocker.proceed();
    } else {
      blocker.reset();
    }
  }, [blocker, message]);

  useEffect(() => {
    if (!when) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
    };
  }, [when]);
}

/** Saves one revision at a time. A conflicting tab never overwrites the server. */
export function usePersistentDraft<T>(endpoint: string, storageKey: string) {
  const { flags } = useWorkflowConfig();
  const draftsEnabled = flags?.WORKFLOW_DRAFTS_ENABLED;
  const draftsEnabledRef = useRef(draftsEnabled);
  draftsEnabledRef.current = draftsEnabled;
  const [status, setStatus] = useState("");
  const [conflictState, setConflictState] = useState<DraftConflict<T> | null>(null);
  const [hasUnsynced, setHasUnsynced] = useState(false);
  const revision = useRef(0);
  const pending = useRef<Backup<T> | null>(null);
  const running = useRef(false);
  const inFlight = useRef<Promise<void> | null>(null);
  const conflict = useRef(false);
  const timer = useRef<number | undefined>();
  const mounted = useRef(true);

  const backup = useCallback(
    (value: Backup<T> | null) => {
      if (value) {
        setHasUnsynced(true);
        return writeLocalDraft(storageKey, value);
      }
      setHasUnsynced(false);
      removeLocalDraft(storageKey);
      return true;
    },
    [storageKey],
  );

  const flush = useCallback(
    async function flushPending() {
      if (draftsEnabledRef.current !== true) {
        if (draftsEnabledRef.current === false && pending.current) setStatus("Tự lưu trên máy chủ đang tắt; nháp được giữ trong trình duyệt.");
        return;
      }
      if (inFlight.current) {
        await inFlight.current;
      }
      if (running.current || conflict.current || !pending.current) return;
      const run = async () => {
        running.current = true;
        try {
          while (!conflict.current && pending.current) {
            window.clearTimeout(timer.current);
            const item = pending.current;
            if (mounted.current) setStatus("Đang lưu…");
            const response = await fetch(endpoint, {
              method: "PUT",
              headers: { "Content-Type": "application/json", "Idempotency-Key": item.key },
              body: JSON.stringify({
                revision: item.revision,
                data: item.data,
                base: sanitizeDraftBase(item.base),
              }),
            });
            if (response.status === 409) {
              conflict.current = true;
              let remote: Saved<T> | null = null;
              try {
                const getResp = await fetch(endpoint);
                if (getResp.ok) remote = (await getResp.json()) as Saved<T>;
              } catch {
                /* keep local conflict without remote preview */
              }
              const latest = pending.current ?? item;
              if (mounted.current) {
                setConflictState({
                  localData: latest.data,
                  localBase: latest.base,
                  remoteData: remote?.revision ? remote.data : null,
                  remoteRevision: remote?.revision ?? item.revision + 1,
                });
              }
              throw new Error("Bản nháp đã đổi ở tab khác; nội dung của bạn được giữ trong tab này.");
            }
            if (!response.ok) throw new Error("Không tự lưu được; nội dung được giữ trong tab này.");
            const saved: Saved<T> = await response.json();
            if (typeof saved.revision !== "number") {
              throw new Error("Không tự lưu được; nội dung được giữ trong tab này.");
            }
            revision.current = saved.revision;
            if (pending.current === item) {
              pending.current = null;
              const current = readLocalDraft<T>(storageKey);
              if (!current || current.key === item.key) backup(null);
              if (mounted.current) {
                setConflictState(null);
                setStatus("Đã tự lưu");
              }
            } else if (pending.current) {
              pending.current = {
                ...pending.current,
                revision: saved.revision,
                key: crypto.randomUUID(),
              };
              backup(pending.current);
            }
          }
        } catch (error) {
          if (mounted.current) {
            setStatus(
              conflict.current && error instanceof Error
                ? error.message
                : "Không tự lưu được; nội dung được giữ trong tab này.",
            );
          }
        } finally {
          running.current = false;
          inFlight.current = null;
        }
      };
      const promise = run();
      inFlight.current = promise;
      await promise;
    },
    [backup, endpoint, storageKey],
  );

  useEffect(() => { if (draftsEnabled === true && pending.current) void flush(); }, [draftsEnabled, flush]);

  const load = useCallback(async (): Promise<T | null> => {
    const response = await fetch(endpoint);
    if (!response.ok) throw new Error("Không tải được bản nháp đề.");
    const remote: Saved<T> = await response.json();
    revision.current = remote.revision;
    let local = readLocalDraft<T>(storageKey);
    if (!local) {
      local = await readIndexedDbDraft<T>(storageKey);
    }
    if (local?.data) {
      const localItem: Backup<T> = {
        revision: local.revision,
        data: local.data,
        base: local.base,
        key: local.key || crypto.randomUUID(),
      };
      pending.current = localItem;
      setHasUnsynced(true);
      if (local.revision !== remote.revision) {
        setStatus("Đang kiểm tra bản nháp chưa đồng bộ…");
      }
      void flush();
      return local.data;
    }
    return remote.revision ? remote.data : null;
  }, [endpoint, flush, storageKey]);

  const schedule = useCallback(
    (data: T, base: Record<string, unknown> = {}) => {
      const cleanBase = sanitizeDraftBase(base);
      const item: Backup<T> = {
        revision: revision.current,
        data,
        base: cleanBase,
        key: crypto.randomUUID(),
      };
      pending.current = item;
      const stored = backup(item);
      if (conflict.current) {
        setConflictState((prev) =>
          prev
            ? {
                ...prev,
                localData: data,
                localBase: cleanBase,
              }
            : prev,
        );
        if (!stored) {
          setStatus("Không lưu được bản dự phòng trong trình duyệt.");
        }
        return;
      }
      setStatus(stored ? "Chờ tự lưu…" : "Không lưu được bản dự phòng trong trình duyệt.");
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), 800);
    },
    [backup, flush],
  );

  const flushNow = useCallback(async () => {
    window.clearTimeout(timer.current);
    await flush();
  }, [flush]);

  const clearLocal = useCallback(() => {
    window.clearTimeout(timer.current);
    pending.current = null;
    conflict.current = false;
    setConflictState(null);
    backup(null);
    setStatus("");
  }, [backup]);

  const resolveConflict = useCallback(
    async (choice: "keep_local" | "use_remote"): Promise<T | null> => {
      if (!conflictState) return null;
      window.clearTimeout(timer.current);
      if (choice === "use_remote") {
        revision.current = conflictState.remoteRevision;
        conflict.current = false;
        pending.current = null;
        backup(null);
        setConflictState(null);
        setStatus("Đã tải bản từ server.");
        return conflictState.remoteData;
      }
      const latestPending = pending.current;
      const localData = latestPending ? latestPending.data : conflictState.localData;
      const localBase = sanitizeDraftBase(
        latestPending ? latestPending.base : conflictState.localBase,
      );
      revision.current = conflictState.remoteRevision;
      conflict.current = false;
      const item: Backup<T> = {
        revision: conflictState.remoteRevision,
        data: localData,
        base: localBase,
        key: crypto.randomUUID(),
      };
      pending.current = item;
      backup(item);
      setConflictState(null);
      await flush();
      return pending.current?.data ?? localData;
    },
    [backup, conflictState, flush],
  );

  useEffect(() => {
    mounted.current = true;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (pending.current) {
        event.preventDefault();
        event.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => {
      mounted.current = false;
      window.removeEventListener("beforeunload", beforeUnload);
      window.clearTimeout(timer.current);
      void flush();
    };
  }, [flush]);

  return {
    load,
    schedule,
    flushNow,
    clearLocal,
    resolveConflict,
    status,
    conflict: conflictState,
    hasUnsynced,
  };
}

export function usePreparationDraft(examId: string) {
  return usePersistentDraft<Preparation>(
    `/api/v1/exams/${encodeURIComponent(examId)}/preparation-draft`,
    `exam-preparation:${examId}`,
  );
}
