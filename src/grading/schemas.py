"""Pydantic schemas for rubric and grading results.

`Rubric` and `GradingResult` are sent to Gemini as response schemas, so they stay
flat (no dicts, no unions) and every field is something the model must fill in.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Criterion(BaseModel):
    id: str = Field(description="Mã tiêu chí: C1, C2, ...")
    description: str = Field(description="Ý cần có trong bài làm để đạt tiêu chí này")
    points: float = Field(ge=0, description="Điểm tối đa của tiêu chí")
    evidence: list[str] = Field(
        description="chunk_id của các đoạn tài liệu làm căn cứ cho tiêu chí; rỗng nếu không có"
    )


class Rubric(BaseModel):
    criteria: list[Criterion] = Field(description="Các tiêu chí chấm, tổng điểm bằng điểm tối đa của câu")
    notes: str = Field(description="Ghi chú cho người chấm, ví dụ các cách trả lời khác vẫn được chấp nhận")


class CriterionScore(BaseModel):
    criterion_id: str = Field(description="Mã tiêu chí trong barem")
    score: float = Field(ge=0, description="Điểm đạt được, không vượt điểm tối đa của tiêu chí")
    comment: str = Field(description="Nhận xét ngắn: bài làm đạt hoặc thiếu ý gì")
    evidence: list[str] = Field(description="chunk_id của tài liệu làm căn cứ; rỗng nếu không dùng tài liệu")


class GradingResult(BaseModel):
    criteria: list[CriterionScore] = Field(description="Điểm từng tiêu chí, đúng thứ tự trong barem")
    total_score: float = Field(ge=0, description="Tổng điểm các tiêu chí")
    feedback: str = Field(description="Nhận xét chung gửi sinh viên, tiếng Việt, 2-4 câu")
