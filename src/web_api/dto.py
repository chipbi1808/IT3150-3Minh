"""Typed inputs for the local demo API. Original OCR JSON is never rewritten."""

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class SubmissionInput(Input):
    examId: str = Field(min_length=1, max_length=80)
    studentId: str = Field(min_length=1, max_length=80)
    studentName: str = Field(min_length=1, max_length=160)


EXAM = {
    "id": "exam-demo",
    "revision": "exam-demo-v1",
    "title": "Demo nhận dạng bài làm",
    "subject": "Demo OCR",
    "maxScore": 10,
    "passingScore": 5,
    "rubricRevision": "rubric-demo-v1",
    "questions": [
        {"id": "q1", "number": 1, "prompt": "Câu hỏi 1", "maxScore": 5},
        {"id": "q2", "number": 2, "prompt": "Câu hỏi 2", "maxScore": 5},
    ],
    "currentKnowledgeSnapshotId": None,
    "retrievalReady": False,
    "materials": [],
}


class ExamInput(Input):
    title: str = Field(min_length=1, max_length=160)
    subject: str = Field(min_length=1, max_length=160)
    maxScore: float = Field(default=10, gt=0, le=1000)
    passingScore: float = Field(default=5, ge=0, le=1000)


class PDFSubmissionInput(Input):
    studentId: str = Field(min_length=1, max_length=80)
    studentName: str = Field(default="", max_length=160)


class RunInput(Input):
    revision: int = Field(ge=1)
    retryFailed: bool = False
    retryInterrupted: bool = False


class ReviewInput(Input):
    revision: int = Field(ge=0)
    sourceHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    markdown: str = Field(min_length=1, max_length=200000)
    approved: bool = False


class AnswerMapInput(Input):
    revision: int = Field(ge=1)
    documentSnapshotId: str
    contentHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    questionId: str
    selectorKind: str = Field(pattern=r"^whole_document$")
