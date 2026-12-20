# Hệ thống Nhận dạng OCR & Chấm bài thi Tự luận (IT3150-3Minh)

Hệ thống hỗ trợ số hóa bài thi viết tay tiếng Việt có công thức toán học và chấm bài có kiểm duyệt của giảng viên. Ứng dụng web và pipeline chấm bài chạy hoàn toàn trên máy local (CPU), kết nối tới dịch vụ OCR GPU (HunyuanOCR + SVTR) triển khai trên Google Colab và API hiệu chỉnh/chấm điểm DeepSeek.

---

## Tính năng chính

- **Quản lý kỳ thi & chuẩn bị rubric:** tạo kỳ thi, nhập đề/đáp án từ văn bản hoặc tài liệu (`.pdf` có lớp text, `.docx`, `.txt`, `.md`), sinh rubric nháp bằng LLM hoặc nạp rubric JSON, duyệt rubric theo phiên bản bất biến.
- **Nhận dạng bài làm viết tay nhiều trang:** tải lên nhiều file PDF bài làm (render trang bằng Poppler), gửi từng trang qua OCR API (HunyuanOCR kết hợp worker SVTR tiếng Việt) và hiệu chỉnh văn bản Markdown/LaTeX bằng DeepSeek.
- **Đối chiếu ảnh & gán câu hỏi:** giao diện đối chiếu song song ảnh bài làm và văn bản Markdown/KaTeX, đánh dấu các đoạn cần giảng viên kiểm tra, gợi ý gán đoạn bài làm theo từng câu hỏi và xác nhận câu bỏ trống/chồng lấn.
- **Hai chế độ chấm bài rõ ràng:**
  - **Chấm theo rubric và đáp án (`rubric-only`):** không cần lập chỉ mục tài liệu tham khảo hay tải mô hình embedding cục bộ.
  - **Chấm có RAG (`rag`):** lập chỉ mục tài liệu tham khảo (`.pdf`, `.docx`, `.pptx`, `.txt`, `.md`) bằng ChromaDB và embedding Hugging Face (`BAAI/bge-m3` mặc định), trích dẫn nguồn có provenance khi chấm.
- **Duyệt điểm, chốt điểm & xuất bảng điểm:** lưu riêng điểm AI và điểm giảng viên chỉnh sửa (bắt buộc nhập lý do khi sửa điểm AI), quản lý trạng thái stale/unknown rõ ràng không tự replay request có chi phí, xuất bảng điểm CSV.
- **Hỗ trợ xử lý batch & cờ workflow:** cấu hình bật/tắt hàng đợi xử lý batch và thao tác gộp **Duyệt và chấm** qua biến môi trường phía server.

---

## Kiến trúc hệ thống

```text
Frontend React (Vite build, phục vụ cùng origin)
  ↓ HTTP /api/v1/* (127.0.0.1:8080, single-worker)
Web API local (FastAPI — src/web_api)
  ├─ Render PDF bài làm bằng Poppler (pdftoppm / pdfinfo)
  ├─ Gửi ảnh trang → OCR API trên Google Colab (src/ocr_server qua HTTPS tunnel)
  │    └─ Preprocessing → HunyuanOCR (base env) + SVTR worker (venv Paddle độc lập)
  ├─ Hiệu chỉnh văn bản bằng DeepSeek API (src/llm_correction)
  ├─ Lập chỉ mục & truy xuất RAG cục bộ (ChromaDB + Hugging Face embedding — src/rag)
  └─ Chấm bài DeepSeek (rubric-only hoặc RAG — src/grading) → Duyệt/Chốt → CSV
```

**Nguyên tắc bảo mật và vận hành:**
- Tất cả API key/token chỉ nằm trong `.env` ở máy local hoặc **Colab Secrets**, không bao giờ được nhúng vào JavaScript bundle hay biến `VITE_*`.
- HunyuanOCR (PyTorch/Transformers) và SVTR (PaddlePaddle) chạy trong **hai môi trường Python độc lập** trên Colab để tránh xung đột thư viện.
- Dữ liệu vận hành local (`runtime-web/`, `storage/`) nằm ngoài Git; mỗi thư mục dữ liệu chỉ được phục vụ bởi **một** tiến trình API (`workers=1`).

---

## Yêu cầu hệ thống

### Máy local (Web API + Frontend + RAG/Grading)

- **Hệ điều hành:** Linux hoặc WSL2. *(Windows native chưa được hỗ trợ trong bản phát hành này do backend sử dụng `fcntl` và quản lý tiến trình `/proc`.)*
- **Python:** **3.12** kèm module `venv` (trên Ubuntu/WSL2: `sudo apt-get install python3.12 python3.12-venv`).
- **Node.js:** **>= 22.12.0** và `npm` (đã kiểm chứng trên Node `22.22.3` / npm `11.15.0`).
- **Poppler & tiện ích hệ thống:** `pdftoppm`, `pdfinfo`, `prlimit` (trên Ubuntu/WSL2: `sudo apt-get install poppler-utils util-linux`).
- **GPU local:** Không bắt buộc. Profile mặc định chạy embedding RAG trên CPU; OCR nặng chạy trên Google Colab GPU.
- **Lưu ý dung lượng & RAM:** Chế độ RAG mặc định (`BAAI/bge-m3` trên CPU) cần tải trọng số mô hình Hugging Face và dữ liệu NLTK (`stopwords`, `punkt_tab`) trong lần lập chỉ mục đầu tiên; sau đó tái sử dụng cache cục bộ (`~/.cache/huggingface`, `~/nltk_data`). Nếu chỉ dùng chế độ `rubric-only`, có thể bỏ qua toàn bộ stack PyTorch/embedding.

### Google Colab (OCR API Server)

- Runtime **GPU** trên Google Colab (CUDA khả dụng; FP16 được chọn tường minh nếu GPU không hỗ trợ native BF16 như T4).
- Tài khoản **ngrok** để mở HTTPS tunnel tới máy local.
- **Google Drive** chứa bundle **SVTR inference export** (`MyDrive/models/svtr_viethtr.zip`).

---

## Quick Start (Cài đặt local một lần)

1. **Clone repository và cài đặt gói hệ thống (Ubuntu/WSL2):**

```bash
git clone --branch main https://github.com/chipbi1808/IT3150-3Minh.git
cd IT3150-3Minh
sudo apt-get update && sudo apt-get install -y python3.12 python3.12-venv poppler-utils util-linux
```

2. **Chạy script setup (chọn 1 trong 2 profile):**

```bash
# Profile mặc định: đầy đủ RAG + embedding CPU (BAAI/bge-m3)
./scripts/setup.sh

# Hoặc profile nhẹ rubric-only: chấm theo rubric/đáp án, KHÔNG tải PyTorch/embedding
./scripts/setup.sh --profile rubric-only
```

Script `scripts/setup.sh` sẽ kiểm tra Python 3.12, Node >= 22.12 và Poppler; tạo/tái sử dụng `.venv`; cài dependency và kiểm tra `pip check`; chạy `npm --prefix frontend ci --ignore-scripts` và `npm --prefix frontend run build`; sao chép `.env.example` sang `.env` nếu chưa tồn tại. Có thể chạy lại `scripts/setup.sh` an toàn mà **không ghi đè** `.env`, `runtime-web/` hay cache hiện có.

3. **Triển khai server OCR trên Google Colab** (xem mục [Triển khai OCR API trên Google Colab](#triển-khai-ocr-api-trên-google-colab) bên dưới) để lấy `HUNYUAN_OCR_API_URL`.

4. **Điền cấu hình bắt buộc vào `.env`:**

```dotenv
HUNYUAN_OCR_API_URL=https://<your-ngrok-domain>/ocr
HUNYUAN_OCR_API_TOKEN=<trùng với OCR_API_KEY trong Colab Secrets>
DEEPSEEK_API_KEY=<DeepSeek API key của bạn>
```

5. **Khởi chạy ứng dụng web local:**

```bash
./scripts/run_web_demo.sh
```

Mở trình duyệt tại **http://127.0.0.1:8080**.

---

## Triển khai OCR API trên Google Colab

Notebook chính thức: [`notebooks/ocr_colab_svtr_gpu_run_all.ipynb`](notebooks/ocr_colab_svtr_gpu_run_all.ipynb).

### Chuẩn bị một lần trên Colab

1. Mở notebook trong Google Colab và chọn **Runtime → Change runtime type → GPU**.
2. Trong mục **Colab Secrets** (biểu tượng chìa khóa), thêm 2 bí mật và bật quyền truy cập cho notebook:
   - `OCR_API_KEY`: chuỗi ASCII không rỗng, không chứa khoảng trắng (dùng chung cho `HUNYUAN_OCR_API_TOKEN` trong `.env` local).
   - `NGROK_AUTHTOKEN`: auth token của tài khoản ngrok.
3. Chuẩn bị weights trên Google Drive (ZIP phải đặt các file mô hình ngay tại thư mục gốc của archive):
   - **SVTR inference export (bắt buộc khi `USE_SVTR = True`):** `/content/drive/MyDrive/models/svtr_viethtr.zip`. Archive phải chứa đầy đủ hợp đồng PIR inference đã kiểm checksum: `export_manifest.json`, `inference.json`, `inference.pdiparams`, `dictionary.txt`, `architecture.yml`, `validation_inputs.npz`, `dynamic_outputs.npz`.
     > **Lưu ý:** Repository **không** có URL tải công khai cho SVTR inference bundle, và **không** thể dùng trực tiếp training bundle (`model_manifest.json` + `best_accuracy.pdparams`) thay thế cho PIR inference export.
   - **HunyuanOCR (tùy chọn cache):** `/content/drive/MyDrive/models/hunyuanocr_15.zip`. Nếu không có file ZIP trên Drive, notebook sẽ tự tải `tencent/HunyuanOCR` (bỏ qua `v1.0/*`, `dflash/*`) vào `/content/ocr-models/hunyuan`.

### Chạy và kết nối với máy local

1. Mặc định Cell clone dùng `BRANCH = 'main'` (có thể đổi sang nhánh/ref kiểm thử hoặc dùng `SOURCE_BUNDLE` offline khi cần).
2. Chọn **Runtime → Run all** và cấp quyền mount Google Drive khi được hỏi.
3. Notebook tự động thực hiện tuần tự các gate bắt buộc:
   - Kiểm tra GPU và hỗ trợ native BF16/FP16.
   - Cài dependency base (HunyuanOCR) bằng constraints giữ nguyên foundation Torch/CUDA của Colab (`scripts/colab_dependencies.py`).
   - Cài worker SVTR trong venv tách biệt `/content/svtr-gpu` (`scripts/prepare_svtr_worker.py`).
   - Giải nén và xác minh SHA-256 weights (`scripts/prepare_ocr_colab_weights.py`).
   - Chạy **Hunyuan smoke** (`src.hunyuan_ocr.smoke`) và **SVTR real tensor parity smoke** (`src.svtr.worker_smoke`). Server và tunnel **chỉ mở** sau khi các gate này đạt.
4. Khi thấy dòng **`API READY`**, sao chép `HUNYUAN_OCR_API_URL=https://.../ocr` vào `.env` ở máy local rồi khởi động (hoặc khởi động lại) `./scripts/run_web_demo.sh`.
5. Giữ phiên Colab kết nối trong suốt quá trình OCR. Khi dùng xong, ngắt runtime hoặc gọi `stop_server()` trong một cell mới.

**Giới hạn OCR API:** chấp nhận ảnh PNG/JPEG tối đa 15 MiB / 20 triệu pixel, trường multipart `image`, header `Authorization: Bearer <token>`, xử lý tuần tự từng ảnh (trả HTTP `429` nếu đang bận). Không tự retry khi timeout; kiểm tra `GET /health` (`activity=idle`) trước lượt kế tiếp.

---

## Cấu hình môi trường (`.env`)

Mẫu đầy đủ nằm trong [`.env.example`](.env.example).

### 1. Biến bắt buộc (OCR + hiệu chỉnh/chấm bài)

| Biến | Mô tả | Mặc định mẫu |
|---|---|---|
| `HUNYUAN_OCR_API_URL` | Endpoint `/ocr` HTTPS từ notebook Colab | `https://your-colab-tunnel.example/ocr` |
| `HUNYUAN_OCR_API_TOKEN` | Bearer token trùng `OCR_API_KEY` trên Colab | `replace-with-your-token` |
| `HUNYUAN_OCR_API_TIMEOUT` | Timeout HTTP cho mỗi trang ảnh (giây) | `600` |
| `HUNYUAN_OCR_FILE_FIELD` | Tên trường multipart upload ảnh | `image` |
| `DEEPSEEK_API_KEY` | API key DeepSeek cho hiệu chỉnh văn bản, sinh rubric và chấm bài | `replace-with-your-deepseek-key` |
| `DEEPSEEK_MODEL` | Tên model DeepSeek | `deepseek-flash` |

### 2. Tùy chọn DeepSeek & cache

- `DEEPSEEK_TEMPERATURE` (`0`), `DEEPSEEK_MAX_OUTPUT_TOKENS` (`8192`), `DEEPSEEK_MAX_RETRIES` (`2`), `DEEPSEEK_MIN_INTERVAL` (`0`), `DEEPSEEK_MAX_CALLS` (`10`), `DEEPSEEK_CONNECT_TIMEOUT` (`10`), `DEEPSEEK_READ_TIMEOUT` (`90`), `DEEPSEEK_JOB_TIMEOUT` (`180`), `DEEPSEEK_MAX_CONTEXT_TOKENS` (`120000`), `DEEPSEEK_OFFLINE` (`0`).
- `LLM_CACHE_DIR` (`storage/cache/llm`), `RUBRIC_CACHE_DIR` (`storage/cache/rubrics`).

### 3. Cấu hình RAG & embedding cục bộ (chỉ dùng cho chế độ RAG)

| Biến | Mô tả | Mặc định |
|---|---|---|
| `EMBEDDING_MODEL` | Mô hình embedding Hugging Face | `BAAI/bge-m3` |
| `EMBEDDING_DEVICE` | Thiết bị chạy embedding (`cpu` hoặc `cuda`) | `cpu` |
| `CHROMA_PATH` | Đường dẫn lưu chỉ mục vector ChromaDB | `storage/chroma` |
| `KNOWLEDGE_DIR` | Thư mục chứa tài liệu nguồn mặc định | `knowledge` |
| `CHUNKING` | Chiến lược chia đoạn (`heading`, v.v.) | `heading` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | Kích thước và độ chồng lấn chunk | `512` / `64` |
| `TOP_K` | Số đoạn truy xuất tối đa mỗi câu hỏi | `5` |

### 4. Cờ workflow phía server

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `WORKFLOW_AUTOMATION_ENABLED` | `0` | Đặt `1` để bật hàng đợi xử lý, xử lý batch theo kỳ thi và nút **Duyệt và chấm** gộp |
| `WORKFLOW_DRAFTS_ENABLED` | `1` | Lưu nháp đề/rubric và nháp văn bản/mapping theo revision |
| `WORKFLOW_BATCH_ENABLED` | `1` | Cho phép xử lý batch tuần tự (yêu cầu `WORKFLOW_AUTOMATION_ENABLED=1`) |
| `WORKFLOW_MAPPING_PROPOSAL_ENABLED` | `1` | Tự động gợi ý gán câu hỏi theo văn bản và rubric hiện hành |
| `WORKFLOW_DOCUMENT_IMPORT_ENABLED` | `1` | Cho phép nhập tài liệu `.pdf` (có lớp text), `.docx`, `.txt`, `.md` |
| `WORKFLOW_DISPATCH_PAUSED` | `0` | Đặt `1` để tạm dừng nhận job mới từ hàng đợi khi bảo trì |

---

## Khởi động Frontend, Backend & CLI

### Chạy ứng dụng hoàn chỉnh (khuyến nghị)

```bash
./scripts/run_web_demo.sh
```

Launcher kiểm tra sẵn `.venv`, `frontend/dist/index.html` và Poppler (`pdftoppm`, `pdfinfo`), không cài lại thư viện lúc khởi động và phục vụ cả giao diện lẫn API tại **http://127.0.0.1:8080**. Có thể ghi đè đường dẫn qua `WEB_PYTHON`, `WEB_FRONTEND_DIST`, `WEB_ENV_FILE`.

Hoặc gọi trực tiếp Python module từ gốc repo:

```bash
.venv/bin/python -m src.web_api \
  --env-file .env \
  --frontend-dist frontend/dist \
  --data-dir runtime-web
```

### Chế độ phát triển frontend (Hot Reload)

Chạy hai terminal riêng biệt từ gốc repo:

```bash
# Terminal 1: Backend API ở cổng 8080
.venv/bin/python -m src.web_api --env-file .env --data-dir runtime-web

# Terminal 2: Vite dev server ở http://127.0.0.1:5173 (proxy /api -> 127.0.0.1:8080)
npm --prefix frontend run dev
```

### Các CLI hỗ trợ

```bash
.venv/bin/python -m src.exam_pipeline --help        # Chạy pipeline OCR + hiệu chỉnh + xuất Markdown qua CLI
.venv/bin/python -m src.llm_correction --help       # Hiệu chỉnh văn bản DeepSeek độc lập
.venv/bin/python -m src.document_export --help      # Xuất Markdown từ JSON đã hiệu chỉnh
.venv/bin/python -m src.preprocessing --help        # Tiền xử lý ảnh đầu vào
.venv/bin/python -m src.line_classification --help  # Phân loại dòng văn bản/công thức
.venv/bin/python -m src.contracts --help            # Kiểm tra metadata/schema contract
```

---

## Quy trình chấm bài trên giao diện

1. **Tạo kỳ thi & chọn chế độ chấm:** nhập tên kỳ thi, môn học, thang điểm, điểm đạt và chọn chế độ **Có RAG** hoặc **Không RAG — dùng rubric và đáp án**.
2. **Chuẩn bị rubric:** upload rubric JSON có sẵn hoặc nhập đề/đáp án (dán text hoặc tải `.pdf`/`.docx`/`.txt`/`.md`) → bấm **Tạo rubric nháp** → kiểm tra tổng điểm, tiêu chí → **Duyệt và dùng rubric**.
3. **Lập chỉ mục tài liệu (chỉ khi dùng chế độ RAG):** upload tài liệu tham chiếu (PDF có lớp text, DOCX, PPTX, TXT, Markdown) và bấm **Lập chỉ mục tài liệu**, chờ trạng thái snapshot `ready`.
4. **Tải PDF bài làm sinh viên:** chọn nhiều file PDF (tên file mặc định làm MSSV, có thể sửa trước khi tạo bài; giới hạn 30 MiB / 20 trang mỗi PDF, tối đa 20 file / 60 MiB mỗi đợt).
5. **Nhận dạng & đối chiếu ảnh:** mở bài trong workspace, chạy OCR và hiệu chỉnh văn bản; đối chiếu với ảnh gốc từng trang, xử lý các mục cần kiểm tra, lưu nháp hoặc **Duyệt văn bản**.
6. **Gán câu hỏi & chấm bài:** kiểm tra các đoạn bài làm gán cho từng câu (hoặc xác nhận câu bỏ trống / đoạn chồng lấn), lưu mapping (hoặc bấm **Duyệt và chấm** nếu bật automation), sau đó chạy chấm điểm.
7. **Duyệt, chốt điểm & xuất CSV:** kiểm tra điểm và trích dẫn theo từng tiêu chí, nhập lý do nếu điều chỉnh điểm AI, bấm **Lưu review** và **Chốt điểm**; quay lại trang kỳ thi để xem bảng điểm và tải file CSV.

### Sao lưu và phục hồi dữ liệu

Luôn **dừng API** trước khi sao lưu để giữ đồng bộ SQLite, Chroma và artifact:

```bash
cp -a runtime-web runtime-web-backup
cp -a storage/cache grading-cache-backup
```

Phục hồi bằng cách copy sang thư mục mới và khởi động với `--data-dir`:

```bash
.venv/bin/python -m src.web_api --env-file .env --data-dir runtime-web-backup --frontend-dist frontend/dist
```

---

## Huấn luyện SVTR (Tùy chọn nghiên cứu)

Notebook huấn luyện chính thức: [`notebooks/svtr_handwitten.ipynb`](notebooks/svtr_handwitten.ipynb).

- Fine-tune `SVTR-Base` hai giai đoạn trên bộ dữ liệu [`5CD-AI/VietHTR-Line`](https://huggingface.co/datasets/5CD-AI/VietHTR-Line) (Stage 1 khóa backbone/neck học CTC head; Stage 2 fine-tune toàn mạng).
- Toàn bộ đường dẫn (`USE_GOOGLE_DRIVE`, `SVTR_WORK_DIR`, `SVTR_SCRATCH_DIR`) được cấu hình tập trung ở Mục 2; các bước cache `.tar`, resume Stage 1 và khôi phục backup mặc định tắt (`False`) để không phụ thuộc checkpoint cá nhân.
- `EVALUATE_TEST` mặc định `False`; chỉ bật sau khi chọn checkpoint bằng tập validation.
- **Phân biệt định dạng artifact:** Mục 9 xuất **training bundle** (`model_manifest.json` + `best_accuracy.pdparams`). Để triển khai vào OCR API trên Colab (`src/svtr/model.py`), cần có bước export sang **PIR inference bundle** (`export_manifest.json`, `inference.json`, `inference.pdiparams`, `validation_inputs.npz`, `dynamic_outputs.npz`) và vượt qua kiểm chứng parity tensor.

---

## Cấu trúc thư mục

```text
.
├── .env.example                             # Mẫu biến môi trường (bắt buộc / DeepSeek / RAG / workflow flags)
├── .gitignore
├── README.md
├── examples/
│   ├── ocr_benchmark_presets.json           # Cấu hình preset runtime cho OCR pipeline
│   ├── ocr_server_config.json               # Cấu hình mẫu OCR server trên Colab
│   └── preprocessing_config.json            # Cấu hình tiền xử lý ảnh mặc định
├── frontend/                                # Ứng dụng React + TypeScript + Vite
│   ├── package.json
│   ├── package-lock.json
│   ├── .npmrc                               # Chặn npm lifecycle scripts (ignore-scripts=true)
│   └── src/
├── knowledge/                               # Thư mục mặc định đặt tài liệu tham chiếu RAG
├── notebooks/
│   ├── ocr_colab_svtr_gpu_run_all.ipynb     # Notebook triển khai OCR API GPU trên Google Colab
│   └── svtr_handwitten.ipynb                # Notebook huấn luyện 2-stage SVTR-Base trên VietHTR-Line
├── requirements*.txt                        # Khai báo dependency tách theo local / RAG CPU / Colab / SVTR worker
├── schemas/                                 # 18 JSON Schema cho metadata, OCR, correction và web API
├── scripts/
│   ├── setup.sh                             # Cài đặt môi trường local lặp lại được (rag-cpu / rubric-only)
│   ├── run_web_demo.sh                      # Khởi chạy web local (không cài lại package)
│   ├── colab_dependencies.py                # Cài đặt base OCR trên Colab giữ foundation constraints
│   ├── prepare_ocr_colab_weights.py         # Giải nén & xác minh SHA-256 weights trên Colab
│   └── prepare_svtr_worker.py               # Khởi tạo venv tách biệt cho SVTR Paddle worker
└── src/
    ├── contracts/                           # Schema validation, IPC, process ownership, startup diagnostics
    ├── document_construct/                  # Tổng hợp tài liệu từ kết quả HunyuanOCR + SVTR
    ├── document_export/                     # Render Markdown từ kết quả hiệu chỉnh
    ├── exam_pipeline/                       # Pipeline CLI đầu cuối cho từng bài thi
    ├── grading/                             # Grader DeepSeek, prompt, schema & validator
    ├── hunyuan_ocr/                         # Client/runtime/parser/smoke cho HunyuanOCR
    ├── line_classification/                 # Phân loại dòng chữ viết tay và công thức
    ├── llm_correction/                      # Hiệu chỉnh văn bản đa nguồn bằng DeepSeek
    ├── ocr_pipeline/                        # Điều phối tiền xử lý + Hunyuan + SVTR + Document Construct
    ├── ocr_server/                          # FastAPI server cho OCR API trên Colab
    ├── pipeline/                            # Parser đề/bài thi
    ├── preprocessing/                       # Chuẩn hóa ảnh, đo chất lượng, hình học trang
    ├── rag/                                 # Chunking, parser PDF/DOCX/PPTX, ChromaDB, NLTK setup
    ├── svtr/                                # Runtime/worker proxy/parity smoke cho SVTR
    └── web_api/                             # FastAPI backend local, lưu trữ SQLite, workflows & static UI
```

---

## Xử lý sự cố (Troubleshooting)

| Triệu chứng / Mã lỗi | Nguyên nhân & Cách xử lý |
|---|---|
| `setup.sh` báo thiếu Python 3.12 / Node >= 22.12 / Poppler | Cài đúng phiên bản yêu cầu (`python3.12-venv`, `poppler-utils`, `util-linux`, Node >= 22.12). Có thể truyền `PYTHON_BIN=/path/to/python3.12 ./scripts/setup.sh`. |
| `run_web_demo.sh` báo thiếu `.venv` hoặc `frontend/dist/index.html` | Chạy `./scripts/setup.sh` (hoặc `npm --prefix frontend run build`) từ gốc repo trước khi start. |
| `OCR_NOT_CONFIGURED` | Kiểm tra `HUNYUAN_OCR_API_URL` và `HUNYUAN_OCR_API_TOKEN` trong `.env`, sau đó khởi động lại `./scripts/run_web_demo.sh`. |
| Colab `/health` trả `404` hoặc lỗi kết nối tunnel | Phiên Colab hoặc ngrok tunnel đã ngắt/đổi URL. Chạy lại **Runtime → Run all** trên Colab, cập nhật `HUNYUAN_OCR_API_URL` mới vào `.env` và restart web local. |
| `JOB_BUSY` / HTTP `409` / `429` | Đang có job OCR/grading chạy trên single worker. Chờ hoàn tất và kiểm tra tiến độ; không mở nhiều tiến trình API trên cùng `runtime-web/`. |
| `INDEX_SOURCE_FAILED` | Kiểm tra tài liệu PDF có lớp văn bản (không phải PDF scan chỉ có ảnh) và dung lượng <= 30 MiB. |
| `STALE_REVISION` / `GRADING_INPUT_STALE` | Đề, rubric, văn bản đã duyệt hoặc tài liệu tham chiếu đã thay đổi. Tải lại phiên bản mới nhất trên UI và chạy lượt chấm mới trước khi chốt điểm. |
| `unknown_outcome` / `GRADING_PROVIDER_UNKNOWN_OUTCOME` | Kết nối tới provider bị gián đoạn trước khi nhận phản hồi. Hệ thống không tự gửi lại để tránh phát sinh chi phí ngoài ý muốn; hãy kiểm tra rồi dùng nút thử lại chủ động trên UI. |
| Lỗi quyền thư mục cache NLTK | `src/rag/nltk_setup.py` tự trỏ `NLTK_DATA` về `~/nltk_data` với quyền `0700`. Nếu cần đổi vị trí, đặt biến môi trường `NLTK_DATA` tới thư mục thuộc quyền sở hữu của người dùng hiện tại. |
| Lỗi `SVTR bundle checksum mismatch` hoặc thiếu `svtr_viethtr.zip` trên Colab | Đảm bảo file `/content/drive/MyDrive/models/svtr_viethtr.zip` là **PIR inference export** nguyên vẹn có `export_manifest.json` tại root của ZIP (không phải training bundle). |

---

## Giấy phép

> **Trạng thái:** Chưa có tệp `LICENSE` chính thức trong repository. Chủ sở hữu dự án cần xác định và bổ sung điều khoản cấp phép phù hợp trước khi công bố rộng rãi.
