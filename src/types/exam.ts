export type SubmissionStatus =
  | 'UPLOADED'
  | 'OCR_PROCESSING'
  | 'OCR_NEEDS_REVIEW'
  | 'OCR_APPROVED'
  | 'GRADING'
  | 'GRADED'
  | 'OUTDATED'
  | 'FINALIZED'
  | 'FAILED';

export interface RubricCriterion {
  id: string;
  description: string;
  maxScore: number;
}

export interface Question {
  id: string;
  number: number;
  prompt: string;
  maxScore: number;
  rubricVersion: string;
  criteria: RubricCriterion[];
}

export interface Exam {
  id: string;
  title: string;
  subject: string;
  createdAt: string;
  rubricVersion: string;
  ragDocuments: string[];
  questions: Question[];
}

export interface OCRLine {
  id: string;
  lineNumber: number;
  text: string;
  correctedText: string;
  confidence: number;
  bbox: [number, number, number, number];
  isEdited?: boolean;
}

export interface SubmissionPage {
  pageNumber: number;
  imageUrl: string;
  transformMetadata?: string;
  ocrLines: OCRLine[];
}

export interface GradingCriterionResult {
  criterionId: string;
  aiScore: number;
  finalScore: number;
  explanation: string;
  submissionQuote: string;
  ragCitation: string;
}

export interface AuditLogEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  detail: string;
}

export interface Submission {
  id: string;
  studentId: string;
  studentName: string;
  examId: string;
  gradedRubricVersion?: string;
  status: SubmissionStatus;
  errorMessage?: string;
  pages: SubmissionPage[];
  gradingResults: GradingCriterionResult[];
  auditLogs: AuditLogEntry[];
}
