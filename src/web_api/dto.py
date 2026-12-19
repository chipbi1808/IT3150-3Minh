"""Typed API inputs and immutable rubric contract DTOs."""

from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
    "rubricRevision": None,
    "rubricRevisionHash": None,
    "rubricRevisionNumber": 0,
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
    autoRestore: bool = False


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


class DecimalPolicy(Input):
    maxFractionDigits: Literal[4]
    rounding: Literal["reject"]
    sum: Literal["exact"]


def _validate_score_text(value):
    try:
        score = Decimal(value)
        digits = max(0, -score.normalize().as_tuple().exponent)
    except (InvalidOperation, TypeError):
        raise ValueError("score must be a decimal string") from None
    if not score.is_finite() or score <= 0 or digits > 4:
        raise ValueError("score violates the V1 decimal policy")
    return value


class RubricCriterion(Input):
    id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,80}$")
    description: str = Field(min_length=1, max_length=4000)
    maxScore: str = Field(pattern=r"^(0|[1-9][0-9]*)(\.[0-9]+)?$")

    @field_validator("maxScore")
    @classmethod
    def validate_max_score(cls, value):
        return _validate_score_text(value)


class RubricQuestion(Input):
    id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,80}$")
    number: int = Field(ge=1)
    prompt: str = Field(min_length=1, max_length=4000)
    answer: str = Field(default="", max_length=4000)
    maxScore: str = Field(pattern=r"^(0|[1-9][0-9]*)(\.[0-9]+)?$")
    criteria: list[RubricCriterion] = Field(min_length=1)

    @field_validator("maxScore")
    @classmethod
    def validate_max_score(cls, value):
        return _validate_score_text(value)

    @model_validator(mode="after")
    def validate_criteria(self):
        if len({criterion.id for criterion in self.criteria}) != len(self.criteria):
            raise ValueError("criterion IDs must be unique within a question")
        if sum((Decimal(item.maxScore) for item in self.criteria), Decimal(0)) != Decimal(self.maxScore):
            raise ValueError("criterion maxima must sum exactly to the question maximum")
        return self


class RubricRevision(Input):
    generationRunId: str | None = Field(default=None, min_length=1, max_length=80)
    generationEdited: bool = False
    generationKnowledgeSnapshotId: str | None = Field(default=None, min_length=1, max_length=80)
    generationReferencesHash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    schemaVersion: Literal[1]
    id: str = Field(min_length=1, max_length=80)
    examId: str = Field(min_length=1, max_length=80)
    revisionNumber: int = Field(ge=1)
    hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    sourceMaterialId: str | None
    sourceHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    maxScore: str = Field(pattern=r"^(0|[1-9][0-9]*)(\.[0-9]+)?$")
    decimalPolicy: DecimalPolicy
    questions: list[RubricQuestion] = Field(min_length=1)
    createdAt: str = Field(min_length=1)

    @field_validator("maxScore")
    @classmethod
    def validate_max_score(cls, value):
        return _validate_score_text(value)

    @model_validator(mode="after")
    def validate_questions(self):
        if len({question.id for question in self.questions}) != len(self.questions):
            raise ValueError("question IDs must be unique")
        if len({question.number for question in self.questions}) != len(self.questions):
            raise ValueError("question numbers must be unique")
        if sum((Decimal(question.maxScore) for question in self.questions), Decimal(0)) != Decimal(self.maxScore):
            raise ValueError("question maxima must sum exactly to the exam maximum")
        return self


class AnswerSpanInput(Input):
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class AnswerQuestionInput(Input):
    questionId: str = Field(min_length=1, max_length=80)
    selectorKind: Literal["spans", "whole_document"] = "spans"
    spans: list[AnswerSpanInput] = Field(default_factory=list, max_length=100)
    noAnswer: bool = False
    overlapConfirmed: bool = False

    @model_validator(mode="after")
    def validate_selection(self):
        if self.noAnswer:
            if self.spans or self.selectorKind == "whole_document" or self.overlapConfirmed:
                raise ValueError("no-answer cannot include spans or overlap confirmation")
        elif self.selectorKind == "whole_document":
            if self.spans:
                raise ValueError("whole-document selection does not accept explicit spans")
        elif not self.spans:
            raise ValueError("at least one span or an explicit no-answer is required")
        return self


class AnswerSetInput(Input):
    revision: int = Field(ge=1)
    documentSnapshotId: str = Field(min_length=1, max_length=80)
    contentHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    rubricRevisionId: str = Field(min_length=1, max_length=80)
    questions: list[AnswerQuestionInput] = Field(min_length=1, max_length=100)


class RetrievalInput(Input):
    revision: int = Field(ge=1)
    answerSetRevisionId: str | None = Field(default=None, min_length=1, max_length=80)
    knowledgeSnapshotId: str = Field(min_length=1, max_length=80)
    questionId: str = Field(min_length=1, max_length=80)


class GradingRetrievalPin(Input):
    questionId: str = Field(min_length=1, max_length=80)
    retrievalId: str = Field(min_length=1, max_length=80)


class GradingRunInput(Input):
    revision: int = Field(ge=1)
    answerSetRevisionId: str | None = Field(default=None, min_length=1, max_length=80)
    knowledgeSnapshotId: str | None = Field(default=None, min_length=1, max_length=80)
    retrievals: list[GradingRetrievalPin] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_questions(self):
        ids = [item.questionId for item in self.retrievals]
        if len(set(ids)) != len(ids):
            raise ValueError("retrieval question IDs must be unique")
        return self


class GradingModeInput(Input):
    revisionNumber: int = Field(ge=1)
    gradingMode: Literal["rag", "rubric_only"]


class GradingRetryInput(Input):
    revision: int = Field(ge=1)
    questionIds: list[str] = Field(min_length=1, max_length=100)

    @field_validator("questionIds")
    @classmethod
    def unique_question_ids(cls, value):
        if len(set(value)) != len(value) or any(not item for item in value):
            raise ValueError("question IDs must be unique and non-empty")
        return value


class GradeReviewCriterionInput(Input):
    criterionId: str = Field(min_length=1, max_length=80)
    score: str | None = Field(default=None, pattern=r"^(0|[1-9][0-9]*)(\.[0-9]+)?$")
    rationale: str = Field(default="", max_length=2000)


class GradeReviewQuestionInput(Input):
    questionId: str = Field(min_length=1, max_length=80)
    criteria: list[GradeReviewCriterionInput] = Field(min_length=1, max_length=100)


class GradeReviewIssueInput(Input):
    questionId: str = Field(min_length=1, max_length=80)
    issueIndex: int = Field(ge=0, le=100)
    resolved: bool
    rationale: str = Field(default="", max_length=2000)


class GradeReviewInput(Input):
    submissionRevision: int = Field(ge=1)
    reviewRevision: int = Field(ge=0)
    runOutputFingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    questions: list[GradeReviewQuestionInput] = Field(min_length=1, max_length=100)
    issues: list[GradeReviewIssueInput] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def unique_rows(self):
        question_ids = [item.questionId for item in self.questions]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("review question IDs must be unique")
        issue_keys = [(item.questionId, item.issueIndex) for item in self.issues]
        if len(issue_keys) != len(set(issue_keys)):
            raise ValueError("review issue references must be unique")
        for question in self.questions:
            criterion_ids = [item.criterionId for item in question.criteria]
            if len(criterion_ids) != len(set(criterion_ids)):
                raise ValueError("review criterion IDs must be unique")
        return self


class GradeFinalizeInput(Input):
    submissionRevision: int = Field(ge=1)
    reviewId: str = Field(min_length=1, max_length=80)
    reviewRevision: int = Field(ge=1)
    runOutputFingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class AnswerSetSpan(Input):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str
    textHash: str = Field(pattern=r"^[a-f0-9]{64}$")


class AnswerSetQuestion(Input):
    questionId: str = Field(min_length=1, max_length=80)
    selectorKind: Literal["spans", "whole_document", "no_answer"]
    spans: list[AnswerSetSpan]
    noAnswer: bool
    overlapConfirmed: bool
    noAnswerConfirmedBy: str | None
    noAnswerConfirmedAt: str | None


class AnswerSetRevision(Input):
    schemaVersion: Literal[1]
    id: str = Field(min_length=1, max_length=80)
    examId: str = Field(min_length=1, max_length=80)
    submissionId: str = Field(min_length=1, max_length=80)
    revisionNumber: int = Field(ge=1)
    basedOnSubmissionRevision: int = Field(ge=1)
    documentSnapshotId: str = Field(min_length=1, max_length=80)
    documentContentHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    rubricRevisionId: str = Field(min_length=1, max_length=80)
    rubricRevisionHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    questions: list[AnswerSetQuestion] = Field(min_length=1)
    createdAt: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_question_ids(self):
        if len({question.questionId for question in self.questions}) != len(self.questions):
            raise ValueError("answer set question IDs must be unique")
        return self
