export interface Exam {
  id: string;
  revision: string | number;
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
  knowledgeSnapshotId: string;
  knowledgeManifestHash: string;
  inputFingerprint: string;
  resultFingerprint: string;
  status: "running" | "complete" | "partial" | "failed" | "unknown_outcome" | "interrupted";
  isStale: boolean;
  questions: GradingQuestionRun[];
  job: { type: string; status: string; errorCode: string | null };
  createdAt: string;
  updatedAt: string;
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
