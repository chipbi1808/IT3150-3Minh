# Kiến trúc workflow OCR và chấm bài

```text
Colab: preprocessing → HunyuanOCR → phân loại dòng → SVTR text/mixed
       → Document Construct preserve_predictions → OCR API + HTTPS tunnel
Local: PDF/ảnh → capture → DeepSeek full-document → duyệt snapshot
       → mapping → RAG hoặc rubric-only → grading → review/chốt → bảng điểm
```

## Colab

`notebooks/ocr_colab_svtr_gpu_run_all.ipynb` lấy source từ `develop`.
`scripts.colab_dependencies` giữ foundation của Colab bằng constraints và
resolution; `scripts.prepare_svtr_worker` cài Paddle trong venv riêng.
`scripts.prepare_ocr_colab_weights` kiểm ZIP và cache bất biến.

Hunyuan giữ baseline Transformers 5.13.0, PIL backend, prompt tách chữ/toán,
1048576 pixels/1600 cạnh dài, 4096 tokens, sampling tắt, penalty 1.08 và cache.
Native BF16 được kiểm riêng; GPU không hỗ trợ native BF16 dùng FP16 theo config.
Prompt baseline độc lập nằm trong `tests/fixtures/hunyuan_baseline.json`.

SVTR nhận toàn crop text/mixed; formula giữ Hunyuan. Document Construct giữ
prediction, geometry, reading order, provenance và trạng thái review; không tự
công nhận dự đoán đúng. Model chỉ load khi runtime được khởi tạo. Worker chết
hoặc lỗi region có diagnostic; lỗi Hunyuan không tạo tài liệu giả thành công.

FastAPI parent kiểm auth/upload và quản lý OCR process. OCR child quản lý Hunyuan
và worker SVTR. IPC có version/ID/size bound; cleanup/recovery phải hoàn tất trước
khi giải phóng slot. Job deadline 480s, startup/recovery 360s, cleanup 5s theo
config hiện hành. `/health` có readiness/activity; `/ocr` nhận multipart `image`
với Bearer token. HTTP 200 không chứng minh OCR chính xác.

## Ứng dụng local

`scripts/run_web_demo.sh` chạy `src.web_api`, bind loopback 8080, phục vụ
`frontend/dist/` cùng origin. Frontend bắt đầu tại `frontend/src/main.tsx`.
SQLite và artifacts trong `runtime-web/` giữ bài làm, revisions, workflow,
attempts, review và finalization qua restart.

Capture giữ JSON nguyên bản, thứ tự trang và hash. Correction mặc định gửi hai
Markdown nguồn Hunyuan/SVTR trong chế độ full-document; kết quả luôn cần người
duyệt. Định dạng spans cũ còn được hỗ trợ cho resume/export tương thích.

Rubric, văn bản đã duyệt, AnswerSet và chế độ chấm được pin theo revision.
RAG khóa thêm knowledge snapshot/evidence; rubric-only không cần retrieval.
Điểm AI và điểm chốt tách biệt. Thay đầu vào làm kết quả cũ stale; chốt điểm
kiểm lại freshness. Workflow nháp, queue, batch và retry unknown giữ các guard
hiện có; không tự gửi lại request chưa rõ kết quả.

## Dependency và vận hành

Local dùng Python 3.12, Node >=22.12, Poppler và Chroma/LlamaIndex. DeepSeek là
provider remote. Embedding local là profile riêng; GPU OCR chỉ nằm trên Colab.
Dữ liệu/weights/cache không thuộc Git. Sao lưu cả SQLite và artifacts khi dừng
ứng dụng; xem [runbook](frontend_ocr_runbook.md).

[Contract OCR](document_construct.md), [API web](frontend_ocr_api.md),
[grading](rag_grading_contract.md) và [workflow](workflow_automation_contract.md)
không thay đổi trong đợt chuyển chọn lọc. MFR và CLI RAG độc lập không thuộc
workflow triển khai này.
