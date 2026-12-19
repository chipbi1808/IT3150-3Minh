# IT3150 — OCR và chấm bài thi

Hệ thống dùng HunyuanOCR và SVTR trên GPU Colab để nhận dạng bài thi. Ứng dụng
local quản lý kỳ thi, PDF nhiều trang, hiệu chỉnh bằng DeepSeek, duyệt văn bản,
gán câu, chấm theo rubric có hoặc không có RAG, duyệt/chốt điểm và xuất bảng điểm.

## Cài và chạy local

Dùng Python 3.12, Node >=22.12 và Poppler. GPU chỉ cần trên Colab.
Các lệnh clone bên dưới dùng bản `develop` đã được công bố trên remote.

```bash
git clone --branch develop https://github.com/chipbi1808/IT3150-3Minh.git
cd IT3150-3Minh
sudo apt-get install python3.12-venv poppler-utils util-linux
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-rag-local-embedding-cpu.txt
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend run build
cp .env.example .env
```

Profile embedding CPU bao gồm dependency web và RAG. Nếu chỉ dùng rubric-only,
cài `requirements-rag.txt` thay cho profile embedding; không cần tải embedding.
Không dùng riêng `requirements-web.txt` để chạy toàn bộ ứng dụng chấm bài.

1. Chạy [notebook Colab chính thức](notebooks/ocr_colab_svtr_gpu_run_all.ipynb)
   theo [hướng dẫn triển khai](docs/ocr_colab_deployment.md).
2. Sau **API READY**, điền URL `/ocr`, OCR token và DeepSeek key trong `.env`.
3. Để dùng batch, hàng đợi và **Duyệt và chấm**, đặt
   `WORKFLOW_AUTOMATION_ENABLED=1`. Giá trị mẫu `0` giữ mặc định server hiện có.
4. Chạy `./scripts/run_web_demo.sh`, mở **http://127.0.0.1:8080**.

Khi tunnel đổi URL, sửa `.env` và khởi động lại local. Không đặt key vào frontend
hoặc notebook output. `.env`, `runtime-web/`, model/cache và output nằm ngoài Git.

## Model và Colab

Notebook clone branch `develop`, cài Hunyuan và worker SVTR trong hai môi trường
riêng, kiểm smoke rồi mở OCR API qua HTTPS tunnel. Chuẩn bị Colab Secrets
`OCR_API_KEY`, `NGROK_AUTHTOKEN` và inference export ZIP SVTR tại
`MyDrive/models/svtr_viethtr.zip`. Hunyuan dùng cache
`MyDrive/models/hunyuanocr_15.zip` hoặc tải Base theo fallback sẵn có.

Weights không có trong repository. ZIP SVTR phải có `export_manifest.json`,
`inference.json`, `inference.pdiparams`, dictionary, architecture và hai tensor
fixture parity. Không dùng training checkpoint thay cho inference export.

## Workflow

Tạo kỳ thi → chọn RAG/rubric-only → chuẩn bị đề/đáp án và duyệt rubric → upload
PDF/ảnh → OCR và hiệu chỉnh → sửa/duyệt văn bản → gán câu → chấm → review/chốt
điểm → xem bảng điểm/CSV. Có nháp, xử lý xung đột, workflow bền vững và batch.
Chế độ RAG cần index tài liệu trước chấm; rubric-only không cần embedding/index.
Các lần chấm khóa rubric, mapping và đầu vào; đầu vào cũ bị chặn chốt điểm.

- [Setup, thao tác, phục hồi và backup](docs/frontend_ocr_runbook.md)
- [Kiến trúc](docs/architecture.md)
- [API web](docs/frontend_ocr_api.md), [hợp đồng chấm](docs/rag_grading_contract.md)
- [Hợp đồng workflow](docs/workflow_automation_contract.md)
- [Dependency RAG và giới hạn kiểm chứng](docs/rag_integration_validation.md)

## Pipeline CLI local

Sau khi OCR API sẵn sàng và `.env` đã được cấu hình:

```bash
.venv/bin/python -m src.exam_pipeline \
  --images data/bai-001/1.png data/bai-001/2.png \
  --document-id bai-001 --output-dir outputs/bai-001
```

Một đề được xuất thành một `document.md`. Exit `2` có nghĩa output cần review.
Resume và retry phải theo [hướng dẫn pipeline](docs/exam_pipeline.md).
[Correction/export riêng](docs/deepseek_document.md) vẫn hỗ trợ full-document
mặc định và định dạng spans cũ khi resume.

## Kiểm tra

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest tests/ -ra
.venv/bin/python -m pytest -c pytest-rag.ini -ra
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run build
# Cần Chrome/Chromium và Poppler; WEB_CHROME chỉ định executable nếu cần.
npm --prefix frontend run test:browser
```

Tests dùng provider giả và dữ liệu tạm, không chứng minh chất lượng OCR hoặc
điểm AI. Kiểm live cần GPU Colab, inference export, Secrets, tunnel và provider
thật. Giảng viên cần kiểm rubric, văn bản và điểm trước khi chốt.

Bản `develop` phục vụ workflow trên; không chứa bộ huấn luyện/benchmark,
CLI RAG cũ, runtime MFR, prototype UI, dữ liệu bài thi hoặc kết quả thực nghiệm.
Source và lịch sử đầy đủ được giữ ở branch nguồn.
