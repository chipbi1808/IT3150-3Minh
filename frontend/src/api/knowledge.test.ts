import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./examApi";

afterEach(() => vi.unstubAllGlobals());

describe("knowledge snapshot API client", () => {
  it("reads snapshot history without starting an index build", async () => {
    const fetch = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ data: [], pagination: { page: 1, pageSize: 100, totalItems: 0 } }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetch);

    await api.knowledgeSnapshots("exam-1");

    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/exams/exam-1/knowledge-snapshots?page=1&pageSize=100",
      {},
    );
  });

  it("reads a pinned generation by its exam and snapshot ids", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "snapshot-1" }), { status: 200 }));
    vi.stubGlobal("fetch", fetch);

    await api.knowledgeSnapshot("exam-1", "snapshot-1");

    expect(fetch).toHaveBeenCalledWith(
      "/api/v1/exams/exam-1/knowledge-snapshots/snapshot-1",
      {},
    );
  });

  it("starts a build only through the explicit idempotent POST", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ snapshotId: "snapshot-2", pollUrl: "/poll" }), { status: 202 }));
    vi.stubGlobal("fetch", fetch);

    await api.buildKnowledgeSnapshot("exam-1", "build-intent");

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/exams/exam-1/knowledge-snapshots");
    expect(options.method).toBe("POST");
    expect(options.headers["Idempotency-Key"]).toBe("build-intent");
    expect(JSON.parse(options.body)).toEqual({});
  });

  it("creates a new generation when retrying a failed or interrupted build", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ snapshotId: "snapshot-3", pollUrl: "/poll" }), { status: 202 }));
    vi.stubGlobal("fetch", fetch);

    await api.retryKnowledgeSnapshot("exam-1", "snapshot-2", "retry-intent");

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/exams/exam-1/knowledge-snapshots/snapshot-2/retries");
    expect(options.method).toBe("POST");
    expect(options.headers["Idempotency-Key"]).toBe("retry-intent");
  });
});
