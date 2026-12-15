import pytest

from src.pipeline.exam_parser import ExamFormatError, parse_exam, parse_exam_text
from rag_tests.support import MOCK_DIR


def test_mock_exam_01():
    exam = parse_exam(MOCK_DIR / "exam_01.md")
    assert exam.exam_id == "exam_01"
    assert exam.meta["collection"] == "ml101"
    assert exam.meta["student_name"] == "Nguyễn Văn An"
    assert [q.id for q in exam.questions] == ["cau_1", "cau_2", "cau_3"]
    assert [q.max_score for q in exam.questions] == [4, 3, 3]
    assert exam.max_score == 10
    q2 = exam.questions[1]
    assert q2.question.startswith("Hồi quy tuyến tính")
    assert r"\hat{y} = w^\top x + b" in q2.answer
    assert "**" not in q2.answer and "Điểm tối đa" not in q2.answer
    # Answer of question 1 spans two paragraphs and stops before "## Câu 2".
    assert "K-means" in exam.questions[0].answer and "Hồi quy" not in exam.questions[0].answer


def test_mock_exam_02_noisy():
    exam = parse_exam(MOCK_DIR / "exam_02.md")
    assert len(exam.questions) == 3
    assert "Cach thu hai em khong nho" in exam.questions[2].answer


def test_labels_without_diacritics_and_inline_answer():
    exam = parse_exam_text(
        "- exam_id: ocr_1\n\n## Cau 2\n**De bai** : Overfitting la gi?\n**Diem toi da:** 1,5\n"
        "**Bai lam:** Mo hinh hoc thuoc.\n**Chu y:** dong nay van thuoc bai lam\n",
        "x.md",
    )
    q = exam.questions[0]
    assert (q.id, q.number, q.max_score) == ("cau_2", 2, 1.5)
    assert q.question == "Overfitting la gi?"
    assert q.answer == "Mo hinh hoc thuoc.\n**Chu y:** dong nay van thuoc bai lam"


def test_empty_answer_is_allowed():
    exam = parse_exam_text("# Bài làm\n\n## Câu 1\n**Đề bài:** Q?\n**Điểm tối đa:** 2\n**Bài làm:**\n\n")
    assert exam.questions[0].answer == ""


def test_question_hash_ignores_answer_and_whitespace():
    a = parse_exam_text("# Bài làm\n## Câu 1\n**Đề bài:** Q  là gì?\n**Điểm tối đa:** 2\n**Bài làm:** A\n").questions[0]
    b = parse_exam_text("# Bài làm\n## Câu 1\n**Đề bài:** Q là gì?\n**Điểm tối đa:** 2\n**Bài làm:** B khác\n").questions[0]
    c = parse_exam_text("# Bài làm\n## Câu 1\n**Đề bài:** Q là gì?\n**Điểm tối đa:** 3\n**Bài làm:** A\n").questions[0]
    assert a.question_hash == b.question_hash != c.question_hash


@pytest.mark.parametrize("exam_id", [".", "..", "../sentinel", "../../outside", "/tmp/sentinel", "..\\sentinel"])
def test_unsafe_exam_ids_are_rejected(exam_id):
    text = f"# Bài làm\n- exam_id: {exam_id}\n\n## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** 2\n**Bài làm:** A\n"
    with pytest.raises(ExamFormatError, match="unsafe exam_id"):
        parse_exam_text(text)


@pytest.mark.parametrize("score", ["-2", "NaN", "Infinity", "1e309", "1,2.3", "2 điểm"])
def test_invalid_score_values_are_rejected(score):
    text = f"# Bài làm\n## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** {score}\n**Bài làm:** A\n"
    with pytest.raises(ExamFormatError, match="Điểm tối đa"):
        parse_exam_text(text)


def test_raw_ocr_markdown_without_exam_marker_is_not_interpreted():
    raw_ocr = (
        "# Chương 1\n\n## Câu 1\nĐề bài: hồi quy tuyến tính\n"
        "Điểm tối đa: 2\nBài làm: ví dụ OCR\n"
    )
    with pytest.raises(ExamFormatError, match="structured exam marker"):
        parse_exam_text(raw_ocr)


@pytest.mark.parametrize(
    "text",
    [
        "# no questions here",
        "# Bài làm\n## Câu 1\n**Điểm tối đa:** 2\n**Bài làm:** A\n",
        "# Bài làm\n## Câu 1\n**Đề bài:** Q\n**Bài làm:** A\n",
        "# Bài làm\n## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** 2\n",
        "# Bài làm\n## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** 1\n**Bài làm:** A\n## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** 1\n**Bài làm:** B\n",
    ],
)
def test_format_errors(text):
    with pytest.raises(ExamFormatError):
        parse_exam_text(text)
