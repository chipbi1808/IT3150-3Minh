export type GradingMode = "rag" | "rubric_only";
export interface Exam {
  id: string;
  revision: string | number;
  revisionNumber?: number;
  gradingMode?: GradingMode;
  gradingModeRevision?: number;
  title: string;
  subject?: string;
  maxScore?: number;
  passingScore?: number;
  rubricRevision?: string | null;
  rubricRevisionHash?: string | null;
  rubricRevisionNumber?: number;
  currentKnowledgeSnapshotId?: string | null;
  currentKnowledgeManifestHash?: string | null;
  retrievalReady?: boolean;
  materials?: ExamMaterial[];
  questions: {
    id: string;
    number: number;
    prompt: string;
    maxScore?: number;
    criteria?: { id: string; description: string; maxScore: number }[];
  }[];
}
export interface GenerationQuestion {
  id: string;
  number: number;
  prompt: string;
  maxScore: number;
  answer: string;
}
export interface RubricIssue {
  code: string;
  questionId: string | null;
  criterionId?: string | null;
  detail: string;
}
export interface GeneratedCriterion {
  id: string;
  description: string;
  maxScore: number;
}
export type GeneratedRubricQuestion = GenerationQuestion & {
  criteria: GeneratedCriterion[];
};
export interface GeneratedRubric {
  questions: GeneratedRubricQuestion[];
}
export interface ReferenceLocator {
  kind: "pdfPage" | "section";
  page?: number;
  section?: string;
}
export interface ReferenceEvidenceItem {
  chunkId: string;
  materialId: string;
  sourceName: string;
  sourceHash: string;
  locator: ReferenceLocator;
  quoteHash: string;
  score: number;
  snippet: string;
  downloadUrl: string;
}
export interface ReferenceNote {
  code: string;
  questionId: string | null;
  detail: string;
}
export interface RubricGenerationReferences {
  requested: boolean;
  snapshotId: string | null;
  manifestHash: string | null;
  referencesHash: string | null;
  sourceCount: number;
}
export interface RubricGenerationRun {
  id: string;
  examId: string;
  questions: GenerationQuestion[];
  status: "running" | "complete" | "failed" | "unknown_outcome" | "interrupted";
  stage?: string;
  result: GeneratedRubric | null;
  validationIssues?: RubricIssue[];
  references?: RubricGenerationReferences;
  referenceEvidence?: Record<string, ReferenceEvidenceItem[]>;
  criterionEvidence?: Record<string, Record<string, string[]>>;
  referenceNotes?: ReferenceNote[];
  job: { status: string; errorCode: string | null };
  model: string;
  attemptNumber: number;
}
export interface ExamMaterial {
  id: string;
  examId: string;
  kind: "reference" | "rubric";
  filename: string;
  mediaType: string;
  size: number;
  sha256: string;
  status: string;
  downloadUrl: string;
  generationRunId?: string;
}
export interface KnowledgeSourcePin {
  materialId: string;
  sha256: string;
  role: "reference";
}
export interface KnowledgeSourceError {
  materialId: string;
  errorCode: string;
}
export interface KnowledgeIndexedDocument {
  doc_id: string;
  sha256: string;
  file_name: string;
  doc_type: string;
  chunks: number;
  pages: number | null;
}
export interface KnowledgeSnapshot {
  id: string;
  examId: string;
  manifestHash: string;
  manifest: {
    schemaVersion: number;
    examId: string;
    sources: KnowledgeSourcePin[];
    config: {
      embeddingModel: string;
      chunking: string;
      chunkSize: number;
      chunkOverlap: number;
      parserVersion: number;
      chunkerVersion: number;
      limits: Record<string, number>;
    };
  };
  generationId: string | null;
  status: "building" | "ready" | "failed" | "interrupted";
  attemptOf: string | null;
  sourceErrors: KnowledgeSourceError[];
  indexedManifest?: {
    generationId: string;
    embeddingModel: string;
    chunking: string;
    chunkSize: number;
    chunkOverlap: number;
    documents: KnowledgeIndexedDocument[];
    chunks: number;
  };
  job: { type: string; status: "running" | "complete" | "failed" | "interrupted"; errorCode: string | null };
  createdAt: string;
  updatedAt: string;
}

export interface MappingProposalSpan {
  start: number;
  end: number;
  text: string;
  page?: number;
}

export interface MappingProposalQuestion {
  questionId: string;
  status: "proposed" | "unresolved";
  method: "rule" | "llm_anchored" | "llm_rejected" | "abstain";
  reason: string;
  spans: MappingProposalSpan[];
  overlapWarning?: boolean;
}

export interface MappingProposal {
  id: string;
  examId: string;
  submissionId: string;
  documentSnapshotId: string | null;
  runId: string | null;
  sourceHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  method: string;
  questions: MappingProposalQuestion[];
  unassigned: { start: number; end: number; text: string }[];
  overlaps: { leftQuestionId: string; rightQuestionId: string }[];
  warnings: string[];
  stale: boolean;
  createdAt: string;
}

export interface GradingWorkflow {
  id: string;
  examId: string;
  submissionId: string;
  submissionRevision: number;
  documentSnapshotId: string;
  documentContentHash: string;
  answerSetRevisionId: string;
  answerSetHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  gradingMode: GradingMode;
  gradingModeRevision: number;
  knowledgeSnapshotId: string | null;
  knowledgeManifestHash: string | null;
  retrievalIds: string[];
  gradingRunId: string | null;
  status: "queued" | "running" | "complete" | "approved_grading_failed" | "approved_grading_unknown" | "stale";
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ReviewAndGradeResponse {
  submission: Submission;
  snapshot: Snapshot;
  answerSetRevision: AnswerSetRevision;
  gradingWorkflow: GradingWorkflow | null;
}

export interface WorkflowSummary {
  examId: string;
  totalSubmissions: number;
  uploaded: number;
  processing: number;
  ocrNeedsReview: number;
  ocrApproved: number;
  gradingRunning: number;
  readyToFinalize: number;
  finalized: number;
  needsAttention: number;
  activeWorkflows: number;
  activeBatches: number;
  nextActionSubmissionId: string | null;
}

export interface PreparationSource {
  id: string;
  examId: string;
  role: "exam" | "answer" | "combined";
  filename: string;
  mediaType: string;
  size: number;
  sha256: string;
  pageCount: number;
  text: string;
  segments: { page: number; section: string; charStart: number; charEnd: number; text: string }[];
  warnings: { code: string; detail: string; pages?: number[] }[];
  createdAt: string;
}

export interface PreparedQuestion {
  id: string;
  number: number;
  prompt: string;
  maxScore: number | null;
  answer: string;
  answerSource: string;
  missingFields: string[];
  provenance: {
    exam: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
    answer: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
  } | null;
}

export interface PreparationIssue {
  code: string;
  questionNumber: number | null;
  detail: string;
}

export interface PreparationRun {
  id: string;
  examId: string;
  sourceIds: string[];
  examText: string;
  answerText: string;
  autoGenerateRubric: boolean;
  useReferences: boolean;
  questions: PreparedQuestion[];
  issues: PreparationIssue[];
  rubricGenerationRunId: string | null;
  status: "running" | "needs_structure_review" | "complete" | "failed" | "unknown_outcome";
  errorCode: string | null;
  stale: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface GradebookEntry {
  submissionId: string;
  studentId: string;
  studentName: string;
  submissionStatus: string;
  gradeStatus: "finalized" | "stale" | "ready_to_finalize" | "pending";
  aiScore: string | null;
  finalScore: string | null;
  maxScore: number;
  passed: boolean | null;
  stale: boolean;
  finalizedAt: string | null;
  finalizationId: string | null;
}

export interface GradebookResponse {
  examId: string;
  examTitle: string;
  maxScore: number;
  passingScore: number;
  summary: {
    totalSubmissions: number;
    finalizedCount: number;
    pendingCount: number;
    staleCount: number;
    passCount: number;
    passRate: number | null;
    averageFinalScore: string | null;
  };
  data: GradebookEntry[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface KnowledgeSnapshotList {
  data: KnowledgeSnapshot[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface KnowledgeSnapshotStart {
  snapshotId: string;
  pollUrl: string;
}
export interface RetrievalStart {
  retrievalId: string;
  pollUrl: string;
}
export interface RetrievalRun {
  id: string;
  questionId: string;
  status: "running" | "completed" | "noAnswer" | "noEvidence" | "failed" | "interrupted";
  isStale: boolean;
  evidenceIds: string[];
  job: { type: string; status: "running" | "complete" | "failed" | "interrupted"; errorCode: string | null };
}
export interface EvidenceDetail {
  id: string;
  sourceId: string;
  sourceHash: string;
  sourceName: string;
  chunkId: string;
  score: number;
  locator: { kind: "pdfPage" | "section"; page?: number; section: string };
  available: boolean;
  unavailableReason: string | null;
  quote: string | null;
  sourceUrl: string | null;
}
export interface GradingCriterionResult {
  criterionId: string;
  maxScore: string;
  score: string;
  comment: string;
  evidenceIds: string[];
  chunkIds: string[];
  answerQuotes: string[];
}
export interface GradingQuestionRun {
  questionId: string;
  retrievalId: string;
  status: "pending" | "running" | "complete" | "needs_review" | "noAnswer" | "noEvidence" | "error" | "unknown_outcome";
  attempts: { number: number; status: string; startedAt: string; finishedAt: string | null; errorCode: string | null }[];
  result: {
    totalScore: string | null;
    maxScore: string;
    criteria: GradingCriterionResult[];
    feedback: string;
    issues: string[];
  } | null;
  errorCode: string | null;
}
export interface GradingRun {
  id: string;
  submissionId: string;
  revision: number;
  answerSetRevisionId: string | null;
  documentSnapshotId: string;
  documentContentHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  gradingMode?: GradingMode;
  gradingModeRevision?: number;
  knowledgeSnapshotId: string | null;
  knowledgeManifestHash: string | null;
  inputFingerprint: string;
  resultFingerprint: string;
  status: "running" | "complete" | "partial" | "failed" | "unknown_outcome" | "interrupted";
  isStale: boolean;
  questions: GradingQuestionRun[];
  job: { type: string; status: string; errorCode: string | null };
  createdAt: string;
  updatedAt: string;
}

export interface MappingProposalSpan {
  start: number;
  end: number;
  text: string;
  page?: number;
}

export interface MappingProposalQuestion {
  questionId: string;
  status: "proposed" | "unresolved";
  method: "rule" | "llm_anchored" | "llm_rejected" | "abstain";
  reason: string;
  spans: MappingProposalSpan[];
  overlapWarning?: boolean;
}

export interface MappingProposal {
  id: string;
  examId: string;
  submissionId: string;
  documentSnapshotId: string | null;
  runId: string | null;
  sourceHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  method: string;
  questions: MappingProposalQuestion[];
  unassigned: { start: number; end: number; text: string }[];
  overlaps: { leftQuestionId: string; rightQuestionId: string }[];
  warnings: string[];
  stale: boolean;
  createdAt: string;
}

export interface GradingWorkflow {
  id: string;
  examId: string;
  submissionId: string;
  submissionRevision: number;
  documentSnapshotId: string;
  documentContentHash: string;
  answerSetRevisionId: string;
  answerSetHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  gradingMode: GradingMode;
  gradingModeRevision: number;
  knowledgeSnapshotId: string | null;
  knowledgeManifestHash: string | null;
  retrievalIds: string[];
  gradingRunId: string | null;
  status: "queued" | "running" | "complete" | "approved_grading_failed" | "approved_grading_unknown" | "stale";
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ReviewAndGradeResponse {
  submission: Submission;
  snapshot: Snapshot;
  answerSetRevision: AnswerSetRevision;
  gradingWorkflow: GradingWorkflow | null;
}

export interface WorkflowSummary {
  examId: string;
  totalSubmissions: number;
  uploaded: number;
  processing: number;
  ocrNeedsReview: number;
  ocrApproved: number;
  gradingRunning: number;
  readyToFinalize: number;
  finalized: number;
  needsAttention: number;
  activeWorkflows: number;
  activeBatches: number;
  nextActionSubmissionId: string | null;
}

export interface PreparationSource {
  id: string;
  examId: string;
  role: "exam" | "answer" | "combined";
  filename: string;
  mediaType: string;
  size: number;
  sha256: string;
  pageCount: number;
  text: string;
  segments: { page: number; section: string; charStart: number; charEnd: number; text: string }[];
  warnings: { code: string; detail: string; pages?: number[] }[];
  createdAt: string;
}

export interface PreparedQuestion {
  id: string;
  number: number;
  prompt: string;
  maxScore: number | null;
  answer: string;
  answerSource: string;
  missingFields: string[];
  provenance: {
    exam: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
    answer: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
  } | null;
}

export interface PreparationIssue {
  code: string;
  questionNumber: number | null;
  detail: string;
}

export interface PreparationRun {
  id: string;
  examId: string;
  sourceIds: string[];
  examText: string;
  answerText: string;
  autoGenerateRubric: boolean;
  useReferences: boolean;
  questions: PreparedQuestion[];
  issues: PreparationIssue[];
  rubricGenerationRunId: string | null;
  status: "running" | "needs_structure_review" | "complete" | "failed" | "unknown_outcome";
  errorCode: string | null;
  stale: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface GradebookEntry {
  submissionId: string;
  studentId: string;
  studentName: string;
  submissionStatus: string;
  gradeStatus: "finalized" | "stale" | "ready_to_finalize" | "pending";
  aiScore: string | null;
  finalScore: string | null;
  maxScore: number;
  passed: boolean | null;
  stale: boolean;
  finalizedAt: string | null;
  finalizationId: string | null;
}

export interface GradebookResponse {
  examId: string;
  examTitle: string;
  maxScore: number;
  passingScore: number;
  summary: {
    totalSubmissions: number;
    finalizedCount: number;
    pendingCount: number;
    staleCount: number;
    passCount: number;
    passRate: number | null;
    averageFinalScore: string | null;
  };
  data: GradebookEntry[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface GradeReviewCriterion {
  criterionId: string;
  maxScore: string;
  aiScore: string | null;
  finalScore: string | null;
  origin: "ai" | "confirmed" | "override" | "manual" | "missing";
  rationale: string;
  comment: string;
  evidenceIds: string[];
  answerQuotes: string[];
}
export interface GradeReviewQuestion {
  questionId: string;
  questionNumber: number;
  maxScore: string;
  aiScore: string | null;
  finalScore: string | null;
  criteria: GradeReviewCriterion[];
}
export interface GradeReviewIssue {
  questionId: string;
  issueIndex: number;
  issue: string;
  resolved: boolean;
  rationale: string;
}
export interface GradeReview {
  id: string;
  submissionId: string;
  gradingRunId: string;
  revisionNumber: number;
  submissionRevision: number;
  runInputFingerprint: string;
  runOutputFingerprint: string;
  status: "draft" | "ready";
  questions: GradeReviewQuestion[];
  issues: GradeReviewIssue[];
  aiScore: string | null;
  finalScore: string | null;
  maxScore: string;
  hasUnresolvedIssues: boolean;
  actor: string;
  createdAt: string;
  updatedAt: string;
  isStale: boolean;
}
export interface GradeReviewInput {
  submissionRevision: number;
  reviewRevision: number;
  runOutputFingerprint: string;
  questions: {
    questionId: string;
    criteria: { criterionId: string; score?: string | null; rationale?: string }[];
  }[];
  issues: { questionId: string; issueIndex: number; resolved: boolean; rationale?: string }[];
}
export interface GradeReviewList {
  data: GradeReview[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface GradeFinalization {
  id: string;
  submissionId: string;
  gradingRunId: string;
  reviewId: string;
  reviewRevision: number;
  questions: GradeReviewQuestion[];
  aiScore: string | null;
  finalScore: string;
  maxScore: string;
  hash: string;
  actor: string;
  createdAt: string;
  isCurrent: boolean;
  isStale: boolean;
}
export interface GradeFinalizationList {
  data: GradeFinalization[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface GradingRunList {
  data: GradingRun[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface Page {
  id: string;
  pageNumber: number;
  originalName: string;
  imageUrl: string;
  sha256: string;
}
export interface Submission {
  id: string;
  studentId: string;
  studentName: string;
  examId: string;
  status: string;
  revision: number;
  pages: Page[];
  currentRunId: string | null;
  currentDocumentSnapshotId: string | null;
  currentAnswerSetRevisionId?: string | null;
  aiScore?: string | null;
  finalScore?: string | null;
  currentFinalizationId?: string | null;
  gradeRevision?: number;
  hasUnpublishedChanges?: boolean;
  answerMap: null | {
    questionId: string;
    documentSnapshotId: string;
    contentHash: string;
  };
  originalPdf?: { filename: string; downloadUrl: string; sha256: string };
}
export interface OCRLine {
  id: string;
  hunyuan: string;
  svtr: string | null;
  confidence: number | null;
  svtrStatus: string;
  classification: string | null;
  verification: string;
  readingOrder: number;
}
export interface Review {
  revision: number;
  markdown: string;
  approved: boolean;
  sourceHash: string;
}
export interface AnswerMap {
  id: string;
  documentSnapshotId: string;
  contentHash: string;
  questionId: string;
  examRevisionId: string;
  selectorKind: "whole_document";
  revision: number;
  savedAt: string;
}
export interface AnswerSpan {
  start: number;
  end: number;
  text: string;
  textHash: string;
}
export interface AnswerSetQuestion {
  questionId: string;
  selectorKind: "spans" | "whole_document" | "no_answer";
  spans: AnswerSpan[];
  noAnswer: boolean;
  overlapConfirmed: boolean;
  noAnswerConfirmedBy: string | null;
  noAnswerConfirmedAt: string | null;
}
export interface AnswerSetRevision {
  schemaVersion: 1;
  id: string;
  examId: string;
  submissionId: string;
  revisionNumber: number;
  basedOnSubmissionRevision: number;
  documentSnapshotId: string;
  documentContentHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  hash: string;
  questions: AnswerSetQuestion[];
  createdAt: string;
}
export interface AnswerSetQuestionInput {
  questionId: string;
  selectorKind?: "spans" | "whole_document";
  spans: { start: number; end: number }[];
  noAnswer?: boolean;
  overlapConfirmed?: boolean;
}
export interface AnswerSetList {
  data: AnswerSetRevision[];
  currentRevisionId: string | null;
  legacyWholeDocument: AnswerMap | null;
  pagination: { page: number; pageSize: number; totalItems: number };
}
export interface Snapshot {
  id: string;
  runId: string;
  contentHash: string;
  downloadUrl: string;
  markdown?: string;
  answerMaps?: AnswerMap[];
  reviewRevision: number;
}
export interface Run {
  id: string;
  submissionId: string;
  revision: number;
  captureStatus: string;
  job: { type: string; status: string; errorCode: string | null };
  images: {
    index: number;
    name: string;
    status: string;
    error_code: string | null;
  }[];
  pages: { imageIndex: number; sourcePageId: string; lines: OCRLine[] }[];
  restoration: {
    status: string;
    sha256?: string;
    attempt: number;
    result?: {
      markdown: string;
      warnings: string[];
      review?: { page: number; text: string; reason: string }[];
    };
  };
  review: Review | null;
}

export interface WorkflowAttempt {
  attempt: number;
  stage: string;
  status: string;
  errorCode?: string | null;
  runId?: string | null;
  recordedAt: string;
}

export interface ProcessingWorkflow {
  id: string;
  examId: string;
  submissionId: string;
  submissionRevision: number;
  batchId?: string | null;
  stages: string[];
  currentStage: string;
  status: "queued" | "running" | "paused" | "needs_review" | "failed" | "unknown_outcome" | "cancelled";
  revision: number;
  runId: string | null;
  errorCode: string | null;
  attemptLog: WorkflowAttempt[];
  createdAt: string;
  updatedAt: string;
}

export interface MappingProposalSpan {
  start: number;
  end: number;
  text: string;
  page?: number;
}

export interface MappingProposalQuestion {
  questionId: string;
  status: "proposed" | "unresolved";
  method: "rule" | "llm_anchored" | "llm_rejected" | "abstain";
  reason: string;
  spans: MappingProposalSpan[];
  overlapWarning?: boolean;
}

export interface MappingProposal {
  id: string;
  examId: string;
  submissionId: string;
  documentSnapshotId: string | null;
  runId: string | null;
  sourceHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  method: string;
  questions: MappingProposalQuestion[];
  unassigned: { start: number; end: number; text: string }[];
  overlaps: { leftQuestionId: string; rightQuestionId: string }[];
  warnings: string[];
  stale: boolean;
  createdAt: string;
}

export interface GradingWorkflow {
  id: string;
  examId: string;
  submissionId: string;
  submissionRevision: number;
  documentSnapshotId: string;
  documentContentHash: string;
  answerSetRevisionId: string;
  answerSetHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  gradingMode: GradingMode;
  gradingModeRevision: number;
  knowledgeSnapshotId: string | null;
  knowledgeManifestHash: string | null;
  retrievalIds: string[];
  gradingRunId: string | null;
  status: "queued" | "running" | "complete" | "approved_grading_failed" | "approved_grading_unknown" | "stale";
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ReviewAndGradeResponse {
  submission: Submission;
  snapshot: Snapshot;
  answerSetRevision: AnswerSetRevision;
  gradingWorkflow: GradingWorkflow | null;
}

export interface WorkflowSummary {
  examId: string;
  totalSubmissions: number;
  uploaded: number;
  processing: number;
  ocrNeedsReview: number;
  ocrApproved: number;
  gradingRunning: number;
  readyToFinalize: number;
  finalized: number;
  needsAttention: number;
  activeWorkflows: number;
  activeBatches: number;
  nextActionSubmissionId: string | null;
}

export interface PreparationSource {
  id: string;
  examId: string;
  role: "exam" | "answer" | "combined";
  filename: string;
  mediaType: string;
  size: number;
  sha256: string;
  pageCount: number;
  text: string;
  segments: { page: number; section: string; charStart: number; charEnd: number; text: string }[];
  warnings: { code: string; detail: string; pages?: number[] }[];
  createdAt: string;
}

export interface PreparedQuestion {
  id: string;
  number: number;
  prompt: string;
  maxScore: number | null;
  answer: string;
  answerSource: string;
  missingFields: string[];
  provenance: {
    exam: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
    answer: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
  } | null;
}

export interface PreparationIssue {
  code: string;
  questionNumber: number | null;
  detail: string;
}

export interface PreparationRun {
  id: string;
  examId: string;
  sourceIds: string[];
  examText: string;
  answerText: string;
  autoGenerateRubric: boolean;
  useReferences: boolean;
  questions: PreparedQuestion[];
  issues: PreparationIssue[];
  rubricGenerationRunId: string | null;
  status: "running" | "needs_structure_review" | "complete" | "failed" | "unknown_outcome";
  errorCode: string | null;
  stale: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface GradebookEntry {
  submissionId: string;
  studentId: string;
  studentName: string;
  submissionStatus: string;
  gradeStatus: "finalized" | "stale" | "ready_to_finalize" | "pending";
  aiScore: string | null;
  finalScore: string | null;
  maxScore: number;
  passed: boolean | null;
  stale: boolean;
  finalizedAt: string | null;
  finalizationId: string | null;
}

export interface GradebookResponse {
  examId: string;
  examTitle: string;
  maxScore: number;
  passingScore: number;
  summary: {
    totalSubmissions: number;
    finalizedCount: number;
    pendingCount: number;
    staleCount: number;
    passCount: number;
    passRate: number | null;
    averageFinalScore: string | null;
  };
  data: GradebookEntry[];
  pagination: { page: number; pageSize: number; totalItems: number };
}

export interface BatchItem {
  submissionId: string;
  outcome: "admitted" | "reused" | "skipped" | "rejected";
  reasonCode: string | null;
  workflowId: string | null;
  workflowStatus?: string;
  errorCode?: string | null;
  runId?: string | null;
}

export interface BatchSummary {
  total: number;
  queued: number;
  running: number;
  paused: number;
  needsReview: number;
  failed: number;
  unknownOutcome: number;
  cancelled: number;
  skipped: number;
  rejected: number;
}

export interface ProcessingBatch {
  id: string;
  examId: string;
  submissionIds: string[];
  stages: string[];
  skipApproved: boolean;
  items: BatchItem[];
  summary: BatchSummary;
  createdAt: string;
  updatedAt: string;
}

export interface MappingProposalSpan {
  start: number;
  end: number;
  text: string;
  page?: number;
}

export interface MappingProposalQuestion {
  questionId: string;
  status: "proposed" | "unresolved";
  method: "rule" | "llm_anchored" | "llm_rejected" | "abstain";
  reason: string;
  spans: MappingProposalSpan[];
  overlapWarning?: boolean;
}

export interface MappingProposal {
  id: string;
  examId: string;
  submissionId: string;
  documentSnapshotId: string | null;
  runId: string | null;
  sourceHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  method: string;
  questions: MappingProposalQuestion[];
  unassigned: { start: number; end: number; text: string }[];
  overlaps: { leftQuestionId: string; rightQuestionId: string }[];
  warnings: string[];
  stale: boolean;
  createdAt: string;
}

export interface GradingWorkflow {
  id: string;
  examId: string;
  submissionId: string;
  submissionRevision: number;
  documentSnapshotId: string;
  documentContentHash: string;
  answerSetRevisionId: string;
  answerSetHash: string;
  rubricRevisionId: string;
  rubricRevisionHash: string;
  gradingMode: GradingMode;
  gradingModeRevision: number;
  knowledgeSnapshotId: string | null;
  knowledgeManifestHash: string | null;
  retrievalIds: string[];
  gradingRunId: string | null;
  status: "queued" | "running" | "complete" | "approved_grading_failed" | "approved_grading_unknown" | "stale";
  errorCode: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface ReviewAndGradeResponse {
  submission: Submission;
  snapshot: Snapshot;
  answerSetRevision: AnswerSetRevision;
  gradingWorkflow: GradingWorkflow | null;
}

export interface WorkflowSummary {
  examId: string;
  totalSubmissions: number;
  uploaded: number;
  processing: number;
  ocrNeedsReview: number;
  ocrApproved: number;
  gradingRunning: number;
  readyToFinalize: number;
  finalized: number;
  needsAttention: number;
  activeWorkflows: number;
  activeBatches: number;
  nextActionSubmissionId: string | null;
}

export interface PreparationSource {
  id: string;
  examId: string;
  role: "exam" | "answer" | "combined";
  filename: string;
  mediaType: string;
  size: number;
  sha256: string;
  pageCount: number;
  text: string;
  segments: { page: number; section: string; charStart: number; charEnd: number; text: string }[];
  warnings: { code: string; detail: string; pages?: number[] }[];
  createdAt: string;
}

export interface PreparedQuestion {
  id: string;
  number: number;
  prompt: string;
  maxScore: number | null;
  answer: string;
  answerSource: string;
  missingFields: string[];
  provenance: {
    exam: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
    answer: { sourceId: string; filename?: string; page?: number | null; excerpt: string } | null;
  } | null;
}

export interface PreparationIssue {
  code: string;
  questionNumber: number | null;
  detail: string;
}

export interface PreparationRun {
  id: string;
  examId: string;
  sourceIds: string[];
  examText: string;
  answerText: string;
  autoGenerateRubric: boolean;
  useReferences: boolean;
  questions: PreparedQuestion[];
  issues: PreparationIssue[];
  rubricGenerationRunId: string | null;
  status: "running" | "needs_structure_review" | "complete" | "failed" | "unknown_outcome";
  errorCode: string | null;
  stale: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface GradebookEntry {
  submissionId: string;
  studentId: string;
  studentName: string;
  submissionStatus: string;
  gradeStatus: "finalized" | "stale" | "ready_to_finalize" | "pending";
  aiScore: string | null;
  finalScore: string | null;
  maxScore: number;
  passed: boolean | null;
  stale: boolean;
  finalizedAt: string | null;
  finalizationId: string | null;
}

export interface GradebookResponse {
  examId: string;
  examTitle: string;
  maxScore: number;
  passingScore: number;
  summary: {
    totalSubmissions: number;
    finalizedCount: number;
    pendingCount: number;
    staleCount: number;
    passCount: number;
    passRate: number | null;
    averageFinalScore: string | null;
  };
  data: GradebookEntry[];
  pagination: { page: number; pageSize: number; totalItems: number };
}
