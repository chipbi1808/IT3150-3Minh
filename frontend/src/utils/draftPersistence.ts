export const DEFAULT_DRAFT_TTL_MS = 7 * 24 * 60 * 60 * 1000;

export interface LocalDraftRecord<T = unknown> {
  revision: number;
  data: T;
  base?: Record<string, unknown>;
  key: string;
  scope: string;
  savedAt: number;
  expiresAt: number;
}

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
  key?(index: number): string | null;
  length?: number;
}

const IDB_NAME = "exam_grading_drafts_v1";
const IDB_STORE = "drafts";

function defaultStorage(): StorageLike | null {
  try {
    if (typeof window !== "undefined" && window.sessionStorage) {
      return window.sessionStorage;
    }
  } catch {
    return null;
  }
  return null;
}

function openDraftDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const request = indexedDB.open(IDB_NAME, 1);
      request.onupgradeneeded = () => {
        const db = request.result;
        if (!db.objectStoreNames.contains(IDB_STORE)) {
          db.createObjectStore(IDB_STORE, { keyPath: "scope" });
        }
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function writeIndexedDbDraft<T>(record: LocalDraftRecord<T>): Promise<void> {
  const db = await openDraftDb();
  if (!db) return;
  try {
    await new Promise<void>((resolve) => {
      const tx = db.transaction(IDB_STORE, "readwrite");
      tx.objectStore(IDB_STORE).put(record);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    });
  } finally {
    db.close();
  }
}

export async function readIndexedDbDraft<T>(
  scope: string,
  now = Date.now(),
): Promise<LocalDraftRecord<T> | null> {
  const db = await openDraftDb();
  if (!db) return null;
  try {
    const record = await new Promise<LocalDraftRecord<T> | null>((resolve) => {
      const tx = db.transaction(IDB_STORE, "readonly");
      const req = tx.objectStore(IDB_STORE).get(scope);
      req.onsuccess = () => resolve((req.result as LocalDraftRecord<T> | undefined) ?? null);
      req.onerror = () => resolve(null);
    });
    if (!record) return null;
    if (typeof record.expiresAt === "number" && record.expiresAt <= now) {
      await removeIndexedDbDraft(scope);
      return null;
    }
    return record;
  } finally {
    db.close();
  }
}

export async function removeIndexedDbDraft(scope: string): Promise<void> {
  const db = await openDraftDb();
  if (!db) return;
  try {
    await new Promise<void>((resolve) => {
      const tx = db.transaction(IDB_STORE, "readwrite");
      tx.objectStore(IDB_STORE).delete(scope);
      tx.oncomplete = () => resolve();
      tx.onerror = () => resolve();
    });
  } finally {
    db.close();
  }
}

export function sanitizeDraftBase(base: Record<string, unknown> | undefined): Record<string, unknown> {
  if (!base || typeof base !== "object") return {};
  const forbidden = /token|key|secret|password|authorization/i;
  const clean: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(base)) {
    if (!forbidden.test(k)) clean[k] = v;
  }
  return clean;
}

export function readLocalDraft<T>(
  scope: string,
  storage: StorageLike | null = defaultStorage(),
  now = Date.now(),
): LocalDraftRecord<T> | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(scope);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<LocalDraftRecord<T>>;
    if (!parsed || typeof parsed !== "object" || !("data" in parsed)) return null;
    if (typeof parsed.expiresAt === "number" && parsed.expiresAt <= now) {
      storage.removeItem(scope);
      return null;
    }
    return {
      revision: typeof parsed.revision === "number" ? parsed.revision : 0,
      data: parsed.data as T,
      base: sanitizeDraftBase(parsed.base),
      key: typeof parsed.key === "string" ? parsed.key : "",
      scope,
      savedAt: typeof parsed.savedAt === "number" ? parsed.savedAt : now,
      expiresAt: typeof parsed.expiresAt === "number" ? parsed.expiresAt : now + DEFAULT_DRAFT_TTL_MS,
    };
  } catch {
    return null;
  }
}

export function writeLocalDraft<T>(
  scope: string,
  value: { revision: number; data: T; base?: Record<string, unknown>; key: string },
  storage: StorageLike | null = defaultStorage(),
  now = Date.now(),
  ttlMs = DEFAULT_DRAFT_TTL_MS,
): boolean {
  const record: LocalDraftRecord<T> = {
    revision: value.revision,
    data: value.data,
    base: sanitizeDraftBase(value.base),
    key: value.key,
    scope,
    savedAt: now,
    expiresAt: now + ttlMs,
  };
  let ok = false;
  if (storage) {
    try {
      storage.setItem(scope, JSON.stringify(record));
      ok = true;
    } catch {
      ok = false;
    }
  }
  void writeIndexedDbDraft(record);
  return ok;
}

export function removeLocalDraft(
  scope: string,
  storage: StorageLike | null = defaultStorage(),
): void {
  if (storage) {
    try {
      storage.removeItem(scope);
    } catch {
      /* ignore storage errors */
    }
  }
  void removeIndexedDbDraft(scope);
}

export function pruneExpiredLocalDrafts(
  prefix: string,
  storage: StorageLike | null = defaultStorage(),
  now = Date.now(),
): number {
  if (!storage || typeof storage.length !== "number" || typeof storage.key !== "function") return 0;
  const expired: string[] = [];
  for (let i = 0; i < storage.length; i += 1) {
    const k = storage.key(i);
    if (!k || !k.startsWith(prefix)) continue;
    const raw = storage.getItem(k);
    if (!raw) continue;
    try {
      const parsed = JSON.parse(raw) as Partial<LocalDraftRecord>;
      if (typeof parsed.expiresAt === "number" && parsed.expiresAt <= now) {
        expired.push(k);
      }
    } catch {
      expired.push(k);
    }
  }
  for (const k of expired) storage.removeItem(k);
  return expired.length;
}
