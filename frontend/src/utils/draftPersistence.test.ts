import { describe, expect, it } from "vitest";
import {
  pruneExpiredLocalDrafts,
  readLocalDraft,
  removeLocalDraft,
  sanitizeDraftBase,
  writeLocalDraft,
  type StorageLike,
} from "./draftPersistence";

function memoryStorage(): StorageLike {
  const map = new Map<string, string>();
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => { map.set(k, v); },
    removeItem: (k) => { map.delete(k); },
    key: (i) => Array.from(map.keys())[i] ?? null,
    get length() { return map.size; },
  };
}

describe("draftPersistence", () => {
  it("scopes drafts and prunes expired TTL records", () => {
    const storage = memoryStorage();
    const now = 1_000_000;
    expect(
      writeLocalDraft(
        "submission-text:sub-1",
        { revision: 2, data: { markdown: "Câu 1" }, key: "k1" },
        storage,
        now,
        5_000,
      ),
    ).toBe(true);
    expect(readLocalDraft<{ markdown: string }>("submission-text:sub-1", storage, now + 1000)?.data.markdown).toBe("Câu 1");
    expect(readLocalDraft("submission-text:sub-2", storage, now + 1000)).toBeNull();
    expect(readLocalDraft("submission-text:sub-1", storage, now + 6000)).toBeNull();
  });

  it("clears explicit drafts and prunes multiple expired keys", () => {
    const storage = memoryStorage();
    const now = 10_000;
    writeLocalDraft("exam-preparation:e1", { revision: 1, data: { examText: "A" }, key: "k1" }, storage, now, 100);
    writeLocalDraft("exam-preparation:e2", { revision: 1, data: { examText: "B" }, key: "k2" }, storage, now, 10_000);
    expect(pruneExpiredLocalDrafts("exam-preparation:", storage, now + 500)).toBe(1);
    expect(readLocalDraft("exam-preparation:e2", storage, now + 500)).not.toBeNull();
    removeLocalDraft("exam-preparation:e2", storage);
    expect(readLocalDraft("exam-preparation:e2", storage, now + 500)).toBeNull();
  });

  it("strips token or secret-like fields from draft base metadata", () => {
    expect(
      sanitizeDraftBase({
        documentSnapshotId: "snap-1",
        apiKey: "secret",
        authToken: "secret2",
        rubricRevisionHash: "abc",
      }),
    ).toEqual({ documentSnapshotId: "snap-1", rubricRevisionHash: "abc" });
  });
});
