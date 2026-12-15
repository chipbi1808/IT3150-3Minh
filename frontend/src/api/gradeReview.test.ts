import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./examApi";
import { scoreText, scoreUnits } from "./gradeReview";
import type { GradeReviewInput } from "../types/web";

afterEach(() => vi.unstubAllGlobals());

describe("teacher review", () => {
  it("adds decimals exactly, preserves zero, and rejects invalid precision and ranges", () => {
    expect(scoreText(scoreUnits("0.1")! + scoreUnits("0.2")!)).toBe("0.3");
    expect(scoreText(scoreUnits("1.2345")! + scoreUnits("0.0001")!)).toBe("1.2346");
    expect(scoreUnits("0")).toBe(0n);
    expect(scoreUnits("1.25000")).toBe(12500n);
    for (const value of ["", "-1", "NaN", "Infinity", "1e2", "1.23456", ".5", "01"]) expect(scoreUnits(value)).toBeNull();
  });

  it("reads review/finalization history without writes", async () => {
    const fetch = vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({ data: [] }))));
    vi.stubGlobal("fetch", fetch);
    await api.gradeReviews("student", "run");
    await api.gradeFinalizations("student");
    expect(fetch.mock.calls).toEqual([
      ["/api/v1/submissions/student/grading-runs/run/reviews?page=1&pageSize=100", {}],
      ["/api/v1/submissions/student/grade-finalizations?page=1&pageSize=100", {}],
    ]);
  });

  it("keeps exact scores, override reasons, issue resolutions and optimistic pins", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ reviewId: "review" }), { status: 201 }));
    vi.stubGlobal("fetch", fetch);
    const value: GradeReviewInput = {
      submissionRevision: 7, reviewRevision: 2, runOutputFingerprint: "a".repeat(64),
      questions: [{ questionId: "q1", criteria: [{ criterionId: "c1", score: "0", rationale: "Sai lập luận." }] }],
      issues: [{ questionId: "q1", issueIndex: 0, resolved: true, rationale: "Đã đối chiếu nguồn." }],
    };
    await api.saveGradeReview("student", "run", value, "intent");
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/v1/submissions/student/grading-runs/run/reviews");
    expect(options.method).toBe("PUT");
    expect(options.headers["Idempotency-Key"]).toBe("intent");
    expect(JSON.parse(options.body)).toEqual(value);
  });

  it("only finalizes explicitly and preserves a stale conflict for the editor", async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: { code: "GRADING_INPUT_STALE" } }), { status: 409 }));
    vi.stubGlobal("fetch", fetch);
    await expect(api.finalizeGrade("student", "run", {
      submissionRevision: 7, reviewId: "review", reviewRevision: 2, runOutputFingerprint: "a".repeat(64),
    }, "final-intent")).rejects.toThrow("GRADING_INPUT_STALE");
    expect(fetch.mock.calls[0][1].method).toBe("POST");
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
