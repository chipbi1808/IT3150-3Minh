import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./examApi";
import type { Submission } from "../types/web";

afterEach(() => vi.unstubAllGlobals());

const submission = { id: "submission-1", revision: 9 } as Submission;

describe("retrieval and grading API client", () => {
  it("reads grading history and run details without triggering writes", async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ data: [], pagination: { page: 1, pageSize: 20, totalItems: 0 } }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "grading-1" }), { status: 200 }));
    vi.stubGlobal("fetch", fetch);

    await api.gradingHistory(submission.id);
    await api.gradingRun(submission.id, "grading-1");

    expect(fetch.mock.calls).toEqual([
      ["/api/v1/submissions/submission-1/grading-runs?page=1&pageSize=20", {}],
      ["/api/v1/submissions/submission-1/grading-runs/grading-1", {}],
    ]);
  });

  it("starts retrieval explicitly with the selected revision, mapping and knowledge snapshot", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ retrievalId: "retrieval-1", pollUrl: "/poll" }), { status: 202 }));
    vi.stubGlobal("fetch", fetch);

    await api.startRetrieval(submission, "answer-set-2", "knowledge-3", "q-1", "retrieval-intent");

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/submissions/submission-1/retrievals");
    expect(options.method).toBe("POST");
    expect(options.headers["Idempotency-Key"]).toBe("retrieval-intent");
    expect(JSON.parse(options.body)).toEqual({
      revision: 9,
      answerSetRevisionId: "answer-set-2",
      knowledgeSnapshotId: "knowledge-3",
      questionId: "q-1",
    });
  });

  it("starts a grading run with all pinned retrievals and an idempotency key", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ gradingRunId: "grading-2", pollUrl: "/poll" }), { status: 202 }));
    vi.stubGlobal("fetch", fetch);

    await api.startGrading(submission, null, "knowledge-3", [{ questionId: "q-1", retrievalId: "retrieval-1" }], "grading-intent");

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/submissions/submission-1/grading-runs");
    expect(options.method).toBe("POST");
    expect(options.headers["Idempotency-Key"]).toBe("grading-intent");
    expect(JSON.parse(options.body)).toEqual({
      revision: 9,
      answerSetRevisionId: null,
      knowledgeSnapshotId: "knowledge-3",
      retrievals: [{ questionId: "q-1", retrievalId: "retrieval-1" }],
    });
  });

  it("retries only selected questions through the explicit retry endpoint", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ gradingRunId: "grading-2", pollUrl: "/poll" }), { status: 202 }));
    vi.stubGlobal("fetch", fetch);

    await api.retryGrading(submission, "grading-2", ["q-2"], "retry-intent");

    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/submissions/submission-1/grading-runs/grading-2/retries");
    expect(options.method).toBe("POST");
    expect(options.headers["Idempotency-Key"]).toBe("retry-intent");
    expect(JSON.parse(options.body)).toEqual({ revision: 9, questionIds: ["q-2"] });
  });

  it("loads a citation through a read-only evidence detail request", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "evidence-1", available: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetch);

    await api.evidence("evidence-1");

    expect(fetch).toHaveBeenCalledWith("/api/v1/evidence/evidence-1", {});
  });
});


it("starts rubric-only grading without knowledge or retrieval pins", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ gradingRunId: "no-rag", pollUrl: "/poll" }), { status: 202 }));
  vi.stubGlobal("fetch", fetch);
  await api.startGrading(submission, "answer-1", null, [], "no-rag-intent");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
    revision: 9, answerSetRevisionId: "answer-1", knowledgeSnapshotId: null, retrievals: [],
  });
});
