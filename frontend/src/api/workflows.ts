import type {
  AnswerSetQuestionInput,
  GradebookResponse,
  GradingWorkflow,
  ProcessingBatch,
  ProcessingWorkflow,
  ReviewAndGradeResponse,
  Submission,
  WorkflowSummary,
} from "../types/web";

async function workflowRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, options);
  } catch {
    throw new Error("Không kết nối được API local. Kiểm tra backend cổng 8080.");
  }
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(value?.error?.code || `HTTP_${response.status}`);
  }
  if (!value || typeof value !== "object") {
    throw new Error("INVALID_API_RESPONSE");
  }
  return value as T;
}

function jsonInit(method: string, body: unknown, key?: string): RequestInit {
  return {
    method,
    body: JSON.stringify(body),
    headers: {
      "Content-Type": "application/json",
      ...(key ? { "Idempotency-Key": key } : {}),
    },
  };
}

export const workflowApi = {
  startProcessingWorkflow: (
    submissionId: string,
    revision: number,
    key: string,
    stages?: ("ocr" | "restoration" | "mapping_proposal")[],
  ) =>
    workflowRequest<{ workflowId: string; pollUrl: string }>(
      `/submissions/${encodeURIComponent(submissionId)}/processing-workflows`,
      jsonInit("POST", { revision, ...(stages ? { stages } : {}) }, key),
    ),
  submissionWorkflows: (submissionId: string) =>
    workflowRequest<{ data: ProcessingWorkflow[]; latest: ProcessingWorkflow | null }>(
      `/submissions/${encodeURIComponent(submissionId)}/processing-workflows`,
    ),
  getWorkflow: (workflowId: string) =>
    workflowRequest<ProcessingWorkflow>(`/workflows/${encodeURIComponent(workflowId)}`),
  pauseWorkflow: (workflowId: string) =>
    workflowRequest<ProcessingWorkflow>(`/workflows/${encodeURIComponent(workflowId)}/pause`, { method: "POST" }),
  resumeWorkflow: (workflowId: string) =>
    workflowRequest<ProcessingWorkflow>(`/workflows/${encodeURIComponent(workflowId)}/resume`, { method: "POST" }),
  cancelWorkflow: (workflowId: string) =>
    workflowRequest<ProcessingWorkflow>(`/workflows/${encodeURIComponent(workflowId)}/cancel`, { method: "POST" }),
  retryWorkflow: (workflowId: string, retryUnknown: boolean, key: string) =>
    workflowRequest<ProcessingWorkflow>(
      `/workflows/${encodeURIComponent(workflowId)}/retry`,
      jsonInit("POST", { retryUnknown }, key),
    ),
  createBatch: (
    examId: string,
    key: string,
    options: {
      submissionIds?: string[];
      selectAllEligible?: boolean;
      stages?: ("ocr" | "restoration" | "mapping_proposal")[];
      skipApproved?: boolean;
    } = { selectAllEligible: true, skipApproved: true },
  ) =>
    workflowRequest<{ batch: ProcessingBatch; pollUrl: string }>(
      `/exams/${encodeURIComponent(examId)}/processing-batches`,
      jsonInit("POST", options, key),
    ),
  listBatches: (examId: string, page = 1, pageSize = 20) =>
    workflowRequest<{ data: ProcessingBatch[]; pagination: { page: number; pageSize: number; totalItems: number } }>(
      `/exams/${encodeURIComponent(examId)}/processing-batches?page=${page}&pageSize=${pageSize}`,
    ),
  getBatch: (batchId: string) =>
    workflowRequest<ProcessingBatch>(`/processing-batches/${encodeURIComponent(batchId)}`),
  pauseBatch: (batchId: string) =>
    workflowRequest<ProcessingBatch>(`/processing-batches/${encodeURIComponent(batchId)}/pause`, { method: "POST" }),
  resumeBatch: (batchId: string) =>
    workflowRequest<ProcessingBatch>(`/processing-batches/${encodeURIComponent(batchId)}/resume`, { method: "POST" }),
  cancelBatch: (batchId: string) =>
    workflowRequest<ProcessingBatch>(`/processing-batches/${encodeURIComponent(batchId)}/cancel`, { method: "POST" }),
  reviewAndGrade: (
    submissionId: string,
    body: {
      submissionRevision: number;
      runId: string;
      reviewRevision: number;
      sourceHash: string;
      markdown: string;
      rubricRevisionId: string;
      questions: AnswerSetQuestionInput[];
      startGrading: boolean;
    },
    key: string,
  ) =>
    workflowRequest<ReviewAndGradeResponse>(
      `/submissions/${encodeURIComponent(submissionId)}/review-and-grade`,
      jsonInit("POST", body, key),
    ),
  getGradingWorkflow: (workflowId: string) =>
    workflowRequest<GradingWorkflow>(`/grading-workflows/${encodeURIComponent(workflowId)}`),
  submissionGradingWorkflows: (submissionId: string) =>
    workflowRequest<{ data: GradingWorkflow[]; latest: GradingWorkflow | null }>(
      `/submissions/${encodeURIComponent(submissionId)}/grading-workflows`,
    ),
  retryGradingWorkflow: (workflowId: string, key: string) =>
    workflowRequest<GradingWorkflow>(
      `/grading-workflows/${encodeURIComponent(workflowId)}/retry`,
      jsonInit("POST", {}, key),
    ),
  workflowSummary: (examId: string) =>
    workflowRequest<WorkflowSummary>(`/exams/${encodeURIComponent(examId)}/workflow-summary`),
  listSubmissionsFiltered: (
    examId: string,
    options: {
      page?: number;
      pageSize?: number;
      search?: string;
      status?: string;
      workflowFilter?: string;
      afterSubmissionId?: string;
      sort?: string;
    } = {},
  ) => {
    const q = new URLSearchParams();
    q.set("page", String(options.page ?? 1));
    q.set("pageSize", String(options.pageSize ?? 100));
    if (options.search) q.set("search", options.search);
    if (options.status) q.set("status", options.status);
    if (options.workflowFilter) q.set("workflowFilter", options.workflowFilter);
    if (options.afterSubmissionId) q.set("afterSubmissionId", options.afterSubmissionId);
    if (options.sort) q.set("sort", options.sort);
    return workflowRequest<{
      data: Submission[];
      pagination: { page: number; pageSize: number; totalItems: number };
      nextSubmissionId: string | null;
    }>(`/exams/${encodeURIComponent(examId)}/submissions?${q.toString()}`);
  },
  gradebook: (
    examId: string,
    options: { page?: number; pageSize?: number; search?: string; workflowFilter?: string } = {},
  ) => {
    const q = new URLSearchParams();
    q.set("page", String(options.page ?? 1));
    q.set("pageSize", String(options.pageSize ?? 100));
    if (options.search) q.set("search", options.search);
    if (options.workflowFilter) q.set("workflowFilter", options.workflowFilter);
    return workflowRequest<GradebookResponse>(`/exams/${encodeURIComponent(examId)}/gradebook?${q.toString()}`);
  },
  gradebookCsvUrl: (examId: string, options: { search?: string; workflowFilter?: string } = {}) => {
    const q = new URLSearchParams();
    if (options.search) q.set("search", options.search);
    if (options.workflowFilter && options.workflowFilter !== "all") q.set("workflowFilter", options.workflowFilter);
    const qs = q.toString();
    return `/api/v1/exams/${encodeURIComponent(examId)}/gradebook.csv${qs ? `?${qs}` : ""}`;
  },
};
