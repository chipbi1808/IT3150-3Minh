"""Pydantic schemas for rubric and grading results.

`Rubric` and `GradingResult` are sent to DeepSeek as JSON examples and schemas;
keep them flat and require every response field.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Criterion(StrictSchema):
    id: str = Field(min_length=1, description="Mã tiêu chí: C1, C2, ...")
    description: str = Field(description="Ý cần có trong bài làm để đạt tiêu chí này")
    points: FiniteFloat = Field(ge=0, description="Điểm tối đa của tiêu chí")
    evidence: list[str] = Field(
        description="chunk_id của các đoạn tài liệu làm căn cứ cho tiêu chí; rỗng nếu không có"
    )


class Rubric(StrictSchema):
    criteria: list[Criterion] = Field(description="Các tiêu chí chấm, tổng điểm bằng điểm tối đa của câu")
    notes: str = Field(description="Ghi chú cho người chấm, ví dụ các cách trả lời khác vẫn được chấp nhận")


class CriterionScore(StrictSchema):
    criterion_id: str = Field(min_length=1, description="Mã tiêu chí trong barem")
    score: FiniteFloat = Field(ge=0, description="Điểm đạt được, không vượt điểm tối đa của tiêu chí")
    comment: str = Field(description="Nhận xét ngắn: bài làm đạt hoặc thiếu ý gì")
    evidence: list[str] = Field(description="chunk_id của tài liệu làm căn cứ; rỗng nếu không dùng tài liệu")
    answer_quotes: list[str] = Field(
        default_factory=list,
        description="Trích nguyên văn ngắn từ bài làm cho tiêu chí; rỗng chỉ khi bài làm không có nội dung",
    )


class GradingResult(StrictSchema):
    criteria: list[CriterionScore] = Field(description="Điểm từng tiêu chí, đúng thứ tự trong barem")
    total_score: FiniteFloat = Field(ge=0, description="Tổng điểm các tiêu chí")
    feedback: str = Field(description="Nhận xét chung gửi sinh viên, tiếng Việt, 2-4 câu")
