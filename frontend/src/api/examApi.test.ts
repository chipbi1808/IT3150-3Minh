import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "./examApi";
afterEach(() => vi.unstubAllGlobals());
describe("web API client", () => {
  it("reports structured non-2xx errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          new Response(JSON.stringify({ error: { code: "JOB_BUSY" } }), {
            status: 409,
          }),
        ),
    );
    await expect(api.exam()).rejects.toThrow("JOB_BUSY");
  });
  it("passes multipart bytes without forcing a JSON content type", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ id: "saved" }), { status: 201 }),
      );
    vi.stubGlobal("fetch", fetch);
    await api.upload(new FormData(), "one-intent");
    const options = fetch.mock.calls[0][1];
    expect(options.body).toBeInstanceOf(FormData);
    expect(options.headers["Content-Type"]).toBeUndefined();
    expect(options.headers["Idempotency-Key"]).toBe("one-intent");
  });
  it("sends DELETE request for deleteExam", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify({ deleted: true, examId: "exam-1" }), {
          status: 200,
        }),
      );
    vi.stubGlobal("fetch", fetch);
    const result = await api.deleteExam("exam-1");
    expect(result).toEqual({ deleted: true, examId: "exam-1" });
    expect(fetch).toHaveBeenCalledWith("/api/v1/exams/exam-1", {
      method: "DELETE",
    });
  });
});
