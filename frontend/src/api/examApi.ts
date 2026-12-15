import type { Exam, ExamMaterial, Run, Submission, Snapshot } from "../types/web";

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, options);
  } catch {
    throw new Error(
      "Không kết nối được API local. Kiểm tra backend cổng 8080.",
    );
  }
  const value = await response.json().catch(() => null);
  if (!response.ok)
    throw new Error(value?.error?.code || `HTTP_${response.status}`);
  if (!value || typeof value !== "object")
    throw new Error("INVALID_API_RESPONSE");
  return value as T;
}
function json(method: string, body: unknown, key?: string): RequestInit {
  return {
    method,
    body: JSON.stringify(body),
    headers: {
      "Content-Type": "application/json",
      ...(key ? { "Idempotency-Key": key } : {}),
    },
  };
}
export const api = {
  exams: () => request<{ data: Exam[] }>("/exams"),
  exam: (id = "exam-demo") => request<Exam>(`/exams/${id}`),
  createExam: (value: { title: string; subject: string; maxScore: number; passingScore: number }, key: string) =>
    request<Exam>("/exams", json("POST", value, key)),
  list: (examId = "exam-demo", page = 1, pageSize = 100) =>
    request<{
      data: Submission[];
      pagination: { totalItems: number; page: number; pageSize: number };
    }>(`/exams/${examId}/submissions?page=${page}&pageSize=${pageSize}`),
  materials: (examId: string) => request<{ data: ExamMaterial[] }>(`/exams/${examId}/materials`),
  uploadMaterial: (examId: string, kind: "reference" | "rubric", file: File, key: string) => {
    const data = new FormData();
    data.set("file", file);
    return request<ExamMaterial>(`/exams/${examId}/materials?kind=${kind}`, {
      method: "POST",
      body: data,
      headers: { "Idempotency-Key": key },
    });
  },
  submission: (id: string) => request<Submission>(`/submissions/${id}`),
  upload: (data: FormData, key: string) =>
    request<Submission>("/submissions", {
      method: "POST",
      body: data,
      headers: { "Idempotency-Key": key },
    }),
  uploadPdf: (examId: string, file: File, studentId: string, studentName: string, key: string) => {
    const data = new FormData();
    data.set("file", file);
    data.set("studentId", studentId);
    data.set("studentName", studentName);
    return request<Submission>(`/exams/${examId}/pdf-submissions`, {
      method: "POST",
      body: data,
      headers: { "Idempotency-Key": key },
    });
  },
  run: (id: string) => request<Run>(`/ocr-runs/${id}`),
  start: (sub: Submission) =>
    request<{ runId: string }>(
      `/submissions/${sub.id}/ocr-runs`,
      json(
        "POST",
        { revision: sub.revision },
        `start:${sub.id}:${sub.revision}`,
      ),
    ),
  resume: (run: Run, retryFailed: boolean) =>
    request<{ runId: string }>(
      `/ocr-runs/${run.id}/resumes`,
      json(
        "POST",
        { revision: run.revision, retryFailed },
        `resume:${run.id}:${run.revision}:${retryFailed}`,
      ),
    ),
  restore: (run: Run, retryInterrupted = false) =>
    request<{ runId: string }>(
      `/ocr-runs/${run.id}/restorations`,
      json(
        "POST",
        { revision: run.revision, retryInterrupted },
        `restore:${run.id}:${run.revision}:${retryInterrupted}`,
      ),
    ),
  review: (run: Run, markdown: string, approved: boolean) =>
    request<{ snapshot: Snapshot | null }>(
      `/ocr-runs/${run.id}/document-review`,
      json("PUT", {
        revision: run.review?.revision || 0,
        sourceHash: run.restoration.sha256,
        markdown,
        approved,
      }),
    ),
  snapshot: (id: string) => request<Snapshot>(`/documents/${id}`),
  map: (sub: Submission, snapshot: Snapshot, questionId: string) =>
    request<Submission>(
      `/submissions/${sub.id}/answer-map`,
      json("PUT", {
        revision: sub.revision,
        documentSnapshotId: snapshot.id,
        contentHash: snapshot.contentHash,
        questionId,
        selectorKind: "whole_document",
      }),
    ),
};
