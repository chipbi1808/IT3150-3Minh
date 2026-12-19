from fastapi.testclient import TestClient

from src.web_api.app import create_app


def test_search_and_pagination_cover_all_submissions_in_exam(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        store = client.app.state.store
        with store.transaction() as db:
            for i in range(205):
                store.save(db, 'submission', {'id': f'sub-{i:03}', 'examId': 'exam-demo', 'studentId': f'{i:05}', 'studentName': f'Sinh viên {i}', 'status': 'UPLOADED' if i % 2 else 'OCR_APPROVED'})
            store.save(db, 'submission', {'id': 'other-sub', 'examId': 'other', 'studentId': '00111', 'studentName': 'Other', 'status': 'UPLOADED'})
        first = client.get('/api/v1/exams/exam-demo/submissions', params={'page': 1, 'pageSize': 100}).json()
        third = client.get('/api/v1/exams/exam-demo/submissions', params={'page': 3, 'pageSize': 100}).json()
        assert first['pagination']['totalItems'] == third['pagination']['totalItems'] == 205
        assert len(third['data']) == 5
        assert set(item['id'] for item in first['data']).isdisjoint(item['id'] for item in third['data'])
        found = client.get('/api/v1/exams/exam-demo/submissions', params={'search': '00111'}).json()
        assert found['pagination']['totalItems'] == 1
        assert found['data'][0]['id'] == 'sub-111'
        filtered = client.get('/api/v1/exams/exam-demo/submissions', params={'status': 'OCR_APPROVED'}).json()
        assert filtered['pagination']['totalItems'] == 103
        assert all(row['status'] == 'OCR_APPROVED' for row in filtered['data'])
