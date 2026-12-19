"""Conservative rule proposals; offsets refer to Python Unicode code points."""
from src.web_api.answer_segmentation import propose_segments


def test_headings_reordered_unicode_and_missing_question():
    text = 'Họ tên: An\nCâu 2: đáp án 😀\nqua trang\nCâu 1: x² = 4\n'
    result = propose_segments(text, ['q1', 'q2', 'q3'])
    assert [row['questionId'] for row in result['questions']] == ['q1', 'q2', 'q3']
    first, second, third = result['questions']
    assert text[first['spans'][0]['start']:first['spans'][0]['end']] == 'Câu 1: x² = 4\n'
    assert text[second['spans'][0]['start']:second['spans'][0]['end']] == 'Câu 2: đáp án 😀\nqua trang\n'
    assert third['spans'] == [] and third['status'] == 'unresolved'
    assert result['unassigned'] == [{'start': 0, 'end': len('Họ tên: An\n')}]


def test_duplicate_or_unknown_headings_abstain_instead_of_guessing():
    text = 'Câu 1: a\nCâu 1: b\nCâu 5: c\n'
    result = propose_segments(text, ['q1', 'q2'])
    assert all(row['status'] == 'unresolved' for row in result['questions'])
    assert result['unassigned'] == [{'start': 0, 'end': len(text)}]


def test_continuation_heading_multi_paragraph_and_corpus_evaluation():
    from src.web_api.answer_segmentation import evaluate_segmentation_corpus

    text = (
        'Bài 1: Phần mở đầu\nDòng hai của bài 1\n'
        'Question 2: $x^2 + y^2 = 1$\n'
        'Câu 1 (tiếp): Kết luận $x = 2$\n'
    )
    result = propose_segments(text, ['q1', 'q2'])
    q1 = result['questions'][0]
    q2 = result['questions'][1]
    assert len(q1['spans']) == 2
    assert text[q1['spans'][0]['start']:q1['spans'][0]['end']].startswith('Bài 1:')
    assert text[q1['spans'][1]['start']:q1['spans'][1]['end']].startswith('Câu 1 (tiếp):')
    assert len(q2['spans']) == 1
    assert 'x^2 + y^2 = 1' in q2['spans'][0]['text']

    corpus = [
        {
            'name': 'basic_inverted_emoji',
            'text': 'Câu 2: 😀\nCâu 1: A = B\n',
            'question_ids': ['q1', 'q2'],
            'expected': {'q1': ['Câu 1: A = B\n'], 'q2': ['Câu 2: 😀\n']},
        },
        {
            'name': 'missing_and_duplicate_abstain',
            'text': 'Câu 1: A\nCâu 1: B\n',
            'question_ids': ['q1', 'q2'],
            'expected': {'q1': None, 'q2': None},
        },
    ]
    report = evaluate_segmentation_corpus(corpus)
    assert report['totalQuestions'] == 4
    assert report['correct'] == 2
    assert report['abstain'] == 2
    assert report['wrong'] == 0
