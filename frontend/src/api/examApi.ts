import type {
  AnswerSetList,
  AnswerSetQuestionInput,
  AnswerSetRevision,
  Exam,
  ExamMaterial,
  GradingMode,
  GenerationQuestion,
  RubricGenerationRun,
  EvidenceDetail,
  GradeFinalizationList,
  GradeReviewInput,
  GradeReviewList,
  GradingRun,
  GradingRunList,
  RetrievalRun,
  RetrievalStart,
  KnowledgeSnapshot,
  KnowledgeSnapshotList,
  KnowledgeSnapshotStart,
  Run,
  Submission,
  Snapshot,
} from "../types/web";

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
export function utf16OffsetToCodePoint(text: string, offset: number, edge: "start" | "end") {
  let safeOffset = Math.max(0, Math.min(offset, text.length));
  if (
    safeOffset > 0 &&
    safeOffset < text.length &&
    text.charCodeAt(safeOffset - 1) >= 0xd800 &&
    text.charCodeAt(safeOffset - 1) <= 0xdbff &&
    text.charCodeAt(safeOffset) >= 0xdc00 &&
    text.charCodeAt(safeOffset) <= 0xdfff
  ) {
    safeOffset += edge === "end" ? 1 : -1;
  }
  return Array.from(text.slice(0, safeOffset)).length;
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
  setGradingMode: (exam: Exam, gradingMode: GradingMode) => request<Exam>(
    `/exams/${exam.id}/grading-mode`, json("PUT", { revisionNumber: exam.revisionNumber ?? 1, gradingMode }),
  ),
  generateRubric: (examId: string, questions: GenerationQuestion[], key: string, useReferences = false) => request<{ generationRunId: string; pollUrl: string }>(
    `/exams/${examId}/rubric-generation-runs`, json("POST", { questions, useReferences }, key),
  ),
  rubricGenerations: (examId: string) => request<{ data: RubricGenerationRun[] }>(`/exams/${examId}/rubric-generation-runs`),
  rubricGeneration: (examId: string, runId: string) => request<RubricGenerationRun>(`/exams/${examId}/rubric-generation-runs/${runId}`),
  retryRubricGeneration: (examId: string, runId: string, key: string) => request<{ generationRunId: string; pollUrl: string }>(
    `/exams/${examId}/rubric-generation-runs/${runId}/retries`, json("POST", {}, key),
  ),
  rubricRevision: (examId: string, revisionId: string) => request<{
    id: string;
    questions: { id: string; number: number; prompt: string; maxScore: string; criteria: { id: string; description: string; maxScore: string }[] }[];
  }>(`/exams/${examId}/rubric-revisions/${revisionId}`),
  createExam: (value: { title: string; subject: string; maxScore: number; passingScore: number }, key: string) =>
    request<Exam>("/exams", json("POST", value, key)),
  deleteExam: (examId: string) =>
    request<{ deleted: boolean; examId: string }>(`/exams/${examId}`, {
      method: "DELETE",
    }),
  list: (examId = "exam-demo", page = 1, pageSize = 100, search = "", status = "") =>
    request<{
      data: Submission[];
      pagination: { totalItems: number; page: number; pageSize: number };
    }>(`/exams/${examId}/submissions?page=${page}&pageSize=${pageSize}${search ? `&search=${encodeURIComponent(search)}` : ""}${status ? `&status=${encodeURIComponent(status)}` : ""}`),
  materials: (examId: string) => request<{ data: ExamMaterial[] }>(`/exams/${examId}/materials`),
  knowledgeSnapshots: (examId: string, page = 1, pageSize = 100) =>
    request<KnowledgeSnapshotList>(`/exams/${examId}/knowledge-snapshots?page=${page}&pageSize=${pageSize}`),
  knowledgeSnapshot: (examId: string, snapshotId: string) =>
    request<KnowledgeSnapshot>(`/exams/${examId}/knowledge-snapshots/${snapshotId}`),
  buildKnowledgeSnapshot: (examId: string, key: string) =>
    request<KnowledgeSnapshotStart>(
      `/exams/${examId}/knowledge-snapshots`,
      json("POST", {}, key),
    ),
  retryKnowledgeSnapshot: (examId: string, snapshotId: string, key: string) =>
    request<KnowledgeSnapshotStart>(
      `/exams/${examId}/knowledge-snapshots/${snapshotId}/retries`,
      json("POST", {}, key),
    ),
  uploadMaterial: (examId: string, kind: "reference" | "rubric", file: File, key: string, generationRunId?: string) => {
    const data = new FormData();
    data.set("file", file);
    if (generationRunId) data.set("generationRunId", generationRunId);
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
  start: (sub: Submission, autoRestore = false) =>
    request<{ runId: string }>(
      `/submissions/${sub.id}/ocr-runs`,
      json(
        "POST",
        { revision: sub.revision, ...(autoRestore ? { autoRestore: true } : {}) },
        `start:${sub.id}:${sub.revision}${autoRestore ? ":auto" : ""}`,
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
  answerSets: (submissionId: string, page = 1, pageSize = 100) =>
    request<AnswerSetList>(`/submissions/${submissionId}/answer-sets?page=${page}&pageSize=${pageSize}`),
  saveAnswerSet: (
    sub: Submission,
    snapshot: Snapshot,
    rubricRevisionId: string,
    questions: AnswerSetQuestionInput[],
    key: string,
  ) => request<AnswerSetRevision>(
    `/submissions/${sub.id}/answer-sets`,
    json("PUT", {
      revision: sub.revision,
      documentSnapshotId: snapshot.id,
      contentHash: snapshot.contentHash,
      rubricRevisionId,
      questions,
    }, key),
  ),
  startRetrieval: (
    sub: Submission,
    answerSetRevisionId: string | null,
    knowledgeSnapshotId: string,
    questionId: string,
    key: string,
  ) => request<RetrievalStart>(
    `/submissions/${sub.id}/retrievals`,
    json("POST", {
      revision: sub.revision,
      ...(answerSetRevisionId ? { answerSetRevisionId } : {}),
      knowledgeSnapshotId,
      questionId,
    }, key),
  ),
  retrieval: (submissionId: string, retrievalId: string) =>
    request<RetrievalRun>(`/submissions/${submissionId}/retrievals/${retrievalId}`),
  startGrading: (
    sub: Submission,
    answerSetRevisionId: string | null,
    knowledgeSnapshotId: string | null,
    retrievals: { questionId: string; retrievalId: string }[],
    key: string,
  ) => request<{ gradingRunId: string; pollUrl: string }>(
    `/submissions/${sub.id}/grading-runs`,
    json("POST", {
      revision: sub.revision,
      answerSetRevisionId,
      knowledgeSnapshotId,
      retrievals,
    }, key),
  ),
  gradingHistory: (submissionId: string, page = 1, pageSize = 20) =>
    request<GradingRunList>(`/submissions/${submissionId}/grading-runs?page=${page}&pageSize=${pageSize}`),
  gradingRun: (submissionId: string, runId: string) =>
    request<GradingRun>(`/submissions/${submissionId}/grading-runs/${runId}`),
  gradeReviews: (submissionId: string, runId: string, page = 1, pageSize = 100) =>
    request<GradeReviewList>(`/submissions/${submissionId}/grading-runs/${runId}/reviews?page=${page}&pageSize=${pageSize}`),
  saveGradeReview: (submissionId: string, runId: string, value: GradeReviewInput, key: string) =>
    request<{ reviewId: string; revisionNumber: number }>(
      `/submissions/${submissionId}/grading-runs/${runId}/reviews`,
      json("PUT", value, key),
    ),
  finalizeGrade: (submissionId: string, runId: string, value: {
    submissionRevision: number;
    reviewId: string;
    reviewRevision: number;
    runOutputFingerprint: string;
  }, key: string) => request<{ finalizationId: string }>(
    `/submissions/${submissionId}/grading-runs/${runId}/finalizations`,
    json("POST", value, key),
  ),
  gradeFinalizations: (submissionId: string, page = 1, pageSize = 100) =>
    request<GradeFinalizationList>(`/submissions/${submissionId}/grade-finalizations?page=${page}&pageSize=${pageSize}`),
  retryGrading: (sub: Submission, runId: string, questionIds: string[], key: string) =>
    request<{ gradingRunId: string; pollUrl: string }>(
      `/submissions/${sub.id}/grading-runs/${runId}/retries`,
      json("POST", { revision: sub.revision, questionIds }, key),
    ),
  evidence: (evidenceId: string) => request<EvidenceDetail>(`/evidence/${evidenceId}`),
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
