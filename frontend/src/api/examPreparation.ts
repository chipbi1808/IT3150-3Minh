import type { PreparationRun, PreparationSource } from "../types/web";

async function prepRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, options);
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(value?.error?.code || `HTTP_${response.status}`);
  }
  return value as T;
}

export const examPreparationApi = {
  uploadSource: (
    examId: string,
    role: "exam" | "answer" | "combined",
    file: File,
    key: string,
  ) => {
    const form = new FormData();
    form.set("role", role);
    form.set("file", file);
    return prepRequest<PreparationSource>(`/exams/${encodeURIComponent(examId)}/preparation-sources`, {
      method: "POST",
      body: form,
      headers: { "Idempotency-Key": key },
    });
  },
  listSources: (examId: string) =>
    prepRequest<{ data: PreparationSource[] }>(`/exams/${encodeURIComponent(examId)}/preparation-sources`),
  deleteSource: (examId: string, sourceId: string) =>
    prepRequest<{ deleted: boolean }>(`/exams/${encodeURIComponent(examId)}/preparation-sources/${encodeURIComponent(sourceId)}`, {
      method: "DELETE",
    }),
  startPreparationRun: (
    examId: string,
    body: {
      sourceIds?: string[];
      examText?: string;
      answerText?: string;
      questions?: { id: string; number: number; prompt: string; maxScore: number | null; answer: string }[];
      autoGenerateRubric: boolean;
      useReferences: boolean;
    },
    key: string,
  ) =>
    prepRequest<{ preparationRunId: string; pollUrl: string }>(
      `/exams/${encodeURIComponent(examId)}/preparation-runs`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify(body),
      },
    ),
  getPreparationRun: (examId: string, runId: string) =>
    prepRequest<PreparationRun>(`/exams/${encodeURIComponent(examId)}/preparation-runs/${encodeURIComponent(runId)}`),
};
