import { afterEach, describe, expect, it, vi } from "vitest";
import { api, utf16OffsetToCodePoint } from "./examApi";
import type { Snapshot, Submission } from "../types/web";

afterEach(() => vi.unstubAllGlobals());

describe("answer-set API client", () => {
  it("converts browser UTF-16 selection offsets to canonical Unicode code points", () => {
    const text = "A 🧮 x";
    expect(utf16OffsetToCodePoint(text, 2, "start")).toBe(2);
    expect(utf16OffsetToCodePoint(text, 4, "end")).toBe(3);
    expect(utf16OffsetToCodePoint(text, 3, "start")).toBe(2);
    expect(utf16OffsetToCodePoint(text, 3, "end")).toBe(3);
  });

  it("loads current answer-set history without triggering a write", async () => {
    const fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ data: [], currentRevisionId: null, legacyWholeDocument: null, pagination: { page: 1, pageSize: 100, totalItems: 0 } }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetch);
    await api.answerSets("submission-1");
    expect(fetch).toHaveBeenCalledWith("/api/v1/submissions/submission-1/answer-sets?page=1&pageSize=100", {});
  });

  it("sends optimistic revision, canonical snapshot, rubric and idempotency key", async () => {
    const fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: "answer-set-1" }), { status: 201 }),
    );
    vi.stubGlobal("fetch", fetch);
    const sub = { id: "submission-1", revision: 7 } as Submission;
    const snapshot = { id: "document-1", contentHash: "a".repeat(64) } as Snapshot;
    await api.saveAnswerSet(
      sub,
      snapshot,
      "rubric-1",
      [
        { questionId: "q1", spans: [{ start: 4, end: 8 }] },
        { questionId: "q2", spans: [], noAnswer: true },
      ],
      "mapping-intent",
    );
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/submissions/submission-1/answer-sets");
    expect(options.method).toBe("PUT");
    expect(options.headers["Idempotency-Key"]).toBe("mapping-intent");
    expect(JSON.parse(options.body)).toEqual({
      revision: 7,
      documentSnapshotId: "document-1",
      contentHash: "a".repeat(64),
      rubricRevisionId: "rubric-1",
      questions: [
        { questionId: "q1", spans: [{ start: 4, end: 8 }] },
        { questionId: "q2", spans: [], noAnswer: true },
      ],
    });
  });
});
