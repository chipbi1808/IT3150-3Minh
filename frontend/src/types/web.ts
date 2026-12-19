export interface Exam {
  id: string;
  revision: string | number;
  title: string;
  subject?: string;
  maxScore?: number;
  passingScore?: number;
  rubricRevision?: string | null;
  materials?: ExamMaterial[];
  questions: { id: string; number: number; prompt: string; maxScore?: number }[];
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
