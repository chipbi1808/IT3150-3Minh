"""Typed bridge from pinned grading inputs to the shared per-question Grader."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from src.grading.grader import GradeExecution, Grader
from src.grading.schemas import Criterion, Rubric
from src.pipeline.exam_parser import QuestionAnswer


class GradingInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GradingCriterionInput(GradingInputModel):
    id: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=4000)
    max_score: Decimal = Field(ge=0)


class GradingEvidenceInput(GradingInputModel):
    evidence_id: str | None = Field(default=None, max_length=80)
    chunk_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=12000)
    source_material_id: str | None = Field(default=None, max_length=80)
    source_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    source_name: str | None = Field(default=None, max_length=255)
    rank: int | None = Field(default=None, ge=1)
    score: FiniteFloat | None = None
    page: int | None = Field(default=None, ge=1)
    section: str = ""
    doc_type: str | None = None

    @model_validator(mode="after")
    def check_source_pin(self):
        if self.source_material_id and (not self.source_hash or not self.source_name):
            raise ValueError("version-pinned evidence requires source hash and source name")
        return self


class GradingAnswerSpan(GradingInputModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=200000)
    text_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def check_span(self):
        if self.end <= self.start:
            raise ValueError("answer span end must follow start")
        if self.end - self.start != len(self.text):
            raise ValueError("answer span offsets must use Unicode code-point length")
        actual = hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        if actual != self.text_hash:
            raise ValueError("answer span text hash mismatch")
        return self


class QuestionGradingInput(GradingInputModel):
    grading_mode: Literal["rag", "rubric_only"] = "rag"
    grading_mode_revision: int = Field(default=0, ge=0)
    rubric_source: Literal["official", "generated"] = "official"
    question_id: str = Field(min_length=1, max_length=80)
    prompt: str = Field(min_length=1, max_length=4000)
    max_score: Decimal = Field(gt=0)
    answer: str = Field(max_length=200000)
    no_answer: bool = False
    answer_spans: tuple[GradingAnswerSpan, ...] = Field(default_factory=tuple, max_length=100)
    criteria: tuple[GradingCriterionInput, ...] = Field(min_length=1, max_length=100)
    rubric_notes: str = Field(default="", max_length=20000)
    official_answer: str = Field(default="", max_length=4000)
    rubric_revision_id: str | None = Field(default=None, max_length=80)
    rubric_revision_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    answer_set_revision_id: str | None = Field(default=None, max_length=80)
    answer_set_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    document_snapshot_id: str | None = Field(default=None, max_length=80)
    document_content_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    knowledge_snapshot_id: str | None = Field(default=None, max_length=80)
    knowledge_manifest_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    retrieval_id: str | None = Field(default=None, max_length=80)
    input_fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    evidence: tuple[GradingEvidenceInput, ...] = Field(default_factory=tuple, max_length=100)

    @model_validator(mode="after")
    def check_contract(self):
        if self.grading_mode == "rubric_only" and (self.evidence or self.knowledge_snapshot_id or self.knowledge_manifest_hash or self.retrieval_id):
            raise ValueError("rubric-only inputs must not contain retrieval pins")
        criterion_ids = [criterion.id for criterion in self.criteria]
        if self.rubric_source == "official":
            if not self.rubric_revision_id or not self.rubric_revision_hash:
                raise ValueError("official rubric input requires a revision ID and hash")
            if len(set(criterion_ids)) != len(criterion_ids):
                raise ValueError("official criterion IDs must be unique")
            if sum((criterion.max_score for criterion in self.criteria), Decimal(0)) != self.max_score:
                raise ValueError("official criterion maxima must sum exactly to the question maximum")
        chunk_ids = [item.chunk_id for item in self.evidence]
        if len(set(chunk_ids)) != len(chunk_ids):
            raise ValueError("evidence chunk IDs must be unique")
        if any(span.text not in self.answer for span in self.answer_spans):
            raise ValueError("answer span text is outside the selected answer")
        return self

    @field_validator("max_score", mode="before")
    @classmethod
    def parse_max_score(cls, value):
        try:
            result = Decimal(str(value))
        except (InvalidOperation, TypeError):
            raise ValueError("max score must be a decimal") from None
        if not result.is_finite():
            raise ValueError("max score must be finite")
        return result

    @classmethod
    def from_official(
        cls,
        *,
        question: dict,
        answer: str,
        rubric_revision: dict,
        evidence: Sequence[dict],
        answer_set_revision_id: str | None = None,
        answer_set_hash: str | None = None,
        document_snapshot_id: str | None = None,
        document_content_hash: str | None = None,
        knowledge_snapshot_id: str | None = None,
        knowledge_manifest_hash: str | None = None,
        retrieval_id: str | None = None,
        input_fingerprint: str | None = None,
        answer_spans: Sequence[dict] = (),
        no_answer: bool = False,
        grading_mode: Literal["rag", "rubric_only"] = "rag",
        grading_mode_revision: int = 0,
    ) -> "QuestionGradingInput":
        official_question = next(
            (item for item in rubric_revision["questions"] if item["id"] == question["id"]),
            None,
        )
        if official_question is None:
            raise ValueError("question is not part of the pinned rubric revision")
        if question["prompt"] != official_question["prompt"] or Decimal(str(question["maxScore"])) != Decimal(str(official_question["maxScore"])):
            raise ValueError("question differs from the pinned rubric revision")
        rubric_hash = rubric_revision["hash"]
        return cls(
            grading_mode=grading_mode,
            grading_mode_revision=grading_mode_revision,
            rubric_source="official",
            question_id=question["id"],
            prompt=question["prompt"],
            max_score=Decimal(str(official_question["maxScore"])),
            answer=answer,
            no_answer=no_answer,
            answer_spans=tuple(
                GradingAnswerSpan(
                    start=item["start"],
                    end=item["end"],
                    text=item["text"],
                    text_hash=item.get("text_hash") or item.get("textHash"),
                )
                for item in answer_spans
            ),
            official_answer=official_question.get("answer", ""),
            rubric_revision_id=rubric_revision["id"],
            rubric_revision_hash=rubric_hash,
            answer_set_revision_id=answer_set_revision_id,
            answer_set_hash=answer_set_hash,
            document_snapshot_id=document_snapshot_id,
            document_content_hash=document_content_hash,
            knowledge_snapshot_id=knowledge_snapshot_id,
            knowledge_manifest_hash=knowledge_manifest_hash,
            retrieval_id=retrieval_id,
            input_fingerprint=input_fingerprint,
            criteria=tuple(
                GradingCriterionInput(
                    id=item["id"],
                    description=item["description"],
                    max_score=Decimal(str(item["maxScore"])),
                )
                for item in official_question["criteria"]
            ),
            evidence=tuple(_evidence_input(item) for item in evidence),
        )

    @classmethod
    def from_cli(cls, question: QuestionAnswer, rubric: Rubric, evidence: Sequence[dict]):
        return cls(
            rubric_source="generated",
            question_id=question.id,
            prompt=question.question,
            max_score=Decimal(str(question.max_score)),
            answer=question.answer,
            no_answer=not bool(question.answer.strip()),
            answer_spans=(),
            criteria=tuple(
                GradingCriterionInput(
                    id=item.id,
                    description=item.description,
                    max_score=Decimal(str(item.points)),
                )
                for item in rubric.criteria
            ),
            rubric_notes=rubric.notes,
            evidence=tuple(_evidence_input(item) for item in evidence),
        )

    @property
    def fingerprint(self) -> str:
        value = self.model_dump(mode="json")
        if self.grading_mode == "rag" and self.grading_mode_revision == 0:
            # Preserve fingerprints for runs created before grading modes existed.
            value.pop("grading_mode")
            value.pop("grading_mode_revision")
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def snapshot(self) -> dict:
        return self.model_dump(mode="json")


@dataclass(frozen=True)
class QuestionGradeExecution:
    inputs: QuestionGradingInput
    execution: GradeExecution


class GradingAdapter:
    """Invoke the existing Grader with a complete, pinned question contract."""

    def __init__(self, grader: Grader):
        self.grader = grader

    def grade(self, inputs: QuestionGradingInput, *, retry_unknown: bool = False) -> QuestionGradeExecution:
        rubric = Rubric(
            criteria=[
                Criterion(id=item.id, description=item.description, points=float(item.max_score), evidence=[])
                for item in inputs.criteria
            ],
            notes="\n".join(
                value for value in (
                    inputs.rubric_notes.strip(),
                    f"Đáp án chuẩn tham khảo: {inputs.official_answer.strip()}" if inputs.official_answer.strip() else "",
                ) if value
            ),
        )
        question = QuestionAnswer(
            id=inputs.question_id,
            number=None,
            question=inputs.prompt,
            max_score=float(inputs.max_score),
            answer=inputs.answer,
        )
        evidence = [
            {
                "chunk_id": item.chunk_id,
                "text": item.text,
                "file_name": item.source_name,
                "page": item.page,
                "section": item.section,
                "doc_type": item.doc_type,
                "rank": item.rank,
                "score": item.score,
                "source_material_id": item.source_material_id,
                "source_hash": item.source_hash,
            }
            for item in inputs.evidence
        ]
        return QuestionGradeExecution(
            inputs,
            self.grader.grade_with_response(
                question, rubric, evidence, retry_unknown=retry_unknown,
                **({"require_evidence": False} if inputs.grading_mode == "rubric_only" else {}),
            ),
        )


def _evidence_input(value: dict) -> GradingEvidenceInput:
    # CLI Chroma hits use snake_case; web evidence snapshots use camelCase.
    locator = value.get("locator") or {}
    chunk = value.get("chunk") or {}
    return GradingEvidenceInput(
        evidence_id=value.get("evidence_id") or value.get("evidenceId") or value.get("id"),
        chunk_id=value.get("chunk_id") or value.get("chunkId") or chunk.get("chunk_id"),
        text=value.get("text") or value.get("quote") or value.get("_quote") or chunk.get("text"),
        source_material_id=value.get("source_material_id") or value.get("sourceId") or value.get("materialId"),
        source_hash=value.get("source_hash") or value.get("sourceHash") or chunk.get("source_sha256"),
        source_name=value.get("file_name") or value.get("sourceName") or value.get("material", {}).get("filename"),
        rank=value.get("rank"),
        score=value.get("score"),
        page=value.get("page") or locator.get("page") or chunk.get("page"),
        section=value.get("section") or locator.get("section") or chunk.get("section") or "",
        doc_type=value.get("doc_type") or chunk.get("doc_type"),
    )
