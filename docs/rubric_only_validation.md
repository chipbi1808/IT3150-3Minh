# Kiểm chứng chấm không RAG và sinh rubric từ đề

Ngày kiểm chứng: 15/12/2026. Checkout: `integration/rag-grading` trong
`IT3150-3Minh-rag-integration`; thay đổi còn ở working tree, chưa merge/push.
Thiết kế: mục 14 của plan; checklist N01–N05.

## Hành vi đã triển khai

- Chế độ `rag` hoặc `rubric_only` cố định theo kỳ thi; optimistic revision và mode revision
  giữ lịch sử, kể cả khi đổi chế độ rồi đổi lại. Dữ liệu thiếu trường mode mặc định RAG.
- Chấm không RAG dùng rubric chính thức, OCR đã duyệt và AnswerSet; không tạo KB,
  không chạy retrieval/index, không yêu cầu evidence nguồn. Vẫn kiểm quote bài làm,
  IDs, điểm, decimal policy và citation giả. Chốt điểm giữ freshness guards.
- LLM nhận đề/LaTeX và điểm từng câu, đáp án tùy chọn; trả một JSON nháp trong một job.
  Không gửi bài sinh viên. Điểm không bắt buộc bội 0,25. Không có bộ kiểm chứng ký hiệu.
- JSON có thể xem/sửa/tải; chỉ upload/duyệt mới tạo revision chính thức. Revision giữ
  nguồn gốc lượt sinh và dấu hiệu chỉnh sửa. Một rubric mới hơn chặn publish nháp cũ.
- Job sinh rubric dùng chung bounded executor, có idempotency, budget/context checks,
  config/model/prompt/schema pins và explicit retry. Restart không replay outcome chưa rõ.
  GET/history không gọi provider. Khóa SQLite được nhả trước request provider.

## Kết quả kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| RAG và focused backend sau bổ sung config pins | 173 passed |
| Focused cuối cho rubric-only và generation | 27 passed |
| Backend full regression cuối | 1.428 passed + 66 subtests (177,05 giây) |
| Frontend unit | 27 passed, 8 files |
| Frontend browser (RAG và không RAG) | 17 passed |
| Build | Passed (TypeScript + Vite) |
| Lint | 0 errors; 1 cảnh báo Fast Refresh có sẵn tại ExamContext.tsx |
| Contract scenarios, pip check, git diff --check | Passed |

Backend cases gồm: không có KB đến review/chốt/restart; không trả lời; citation giả;
đổi mode rồi đổi lại; thay rubric/mapping/document/draft/model/prompt; thêm nguồn không
làm stale rubric-only; không fallback từ RAG; schema/decimal/tổng điểm; immutable question
pins; lỗi context trước dispatch; provider chạy không giữ khóa DB; double POST/busy;
source ownership/provenance; concurrent rubric publication; unknown/retry/restart và
config/prompt/model/schema mismatch.

Hai browser cases mới kiểm: nhập đề → LLM nháp → sửa/duyệt → PDF/OCR/mapping → chấm →
review/chốt → reload, không gọi API index/retrieval; chọn mode bằng UI và lưu qua reload;
unknown generation không tự retry, explicit retry có kết quả; JSON không hợp lệ không
làm crash; viewport 390px không tràn ngang. Đã xem ảnh giao diện mobile.

## Lệnh kiểm chứng

```bash
.venv/bin/python -m pytest tests/ -o addopts='' -q
.venv/bin/python -m pytest -c pytest-rag.ini rag_tests/ tests/test_web_rubric_generation.py tests/test_web_rubric_only.py -o addopts='' -q
npm --prefix frontend test
npm --prefix frontend run test:browser -- --reporter=line
npm --prefix frontend run lint
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m pip check
git diff --check
```

## Giới hạn và vận hành

Các kiểm tra dùng provider giả/deterministic embeddings và runtime tạm; không dùng điểm
thật để đánh giá model, không gọi DeepSeek/Colab thật hoặc tải embedding để làm kiểm thử.
Không kết luận chất lượng chấm toán từ kết quả kỹ thuật. Giảng viên phải kiểm tra đáp án
và rubric LLM trước khi duyệt. JSON chỉnh sửa chưa duyệt chỉ ở trình duyệt; tải xuống
trước khi rời trang nếu cần giữ. Đề vượt context báo lỗi, không tự chia nhỏ hay cắt đề.

Web demo người dùng vẫn tắt; test server chỉ dùng cổng 8765 và được dừng sau suite.
Không thay runtime/bài/điểm của người dùng và không thay checkout bên cạnh. Chạy
`./scripts/run_web_demo.sh` từ checkout này khi cần thử tính năng mới, cấu hình key/model
như runbook. Chỉ RAG mới cần optional local embedding dependencies.
