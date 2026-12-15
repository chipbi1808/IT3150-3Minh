# OCR Pipeline — HunyuanOCR Base + SVTR, Colab demo

## Chạy demo web từ bản clone

Code RAG/grading đã merge từ `integration/rag-grading` vào
`feature/frontend-ocr-api` tại `b2a6a93`. Backend ở gốc, giao diện trong
`frontend/` và notebook Colab trong `notebooks/`. [Hướng dẫn cài từ đầu](docs/frontend_ocr_runbook.md#cài-từ-bản-clone-mới)
gồm cài Python/Node/Poppler, chuẩn bị weights và Secrets Colab, cấu hình `.env`
rồi chạy `scripts/run_web_demo.sh`. Chỉ cần một checkout và một branch.

## Một lệnh từ ảnh local đến document.md

Sau khi notebook Run all báo **API READY**, cập nhật URL `/ocr` và OCR token
trong `.env` local; `DEEPSEEK_API_KEY` cũng đọc tự động từ `.env`. Chạy theo thứ tự trang:

```bash
.venv/bin/python -m src.exam_pipeline \
  --images data/bai-001/1.png data/bai-001/2.png data/bai-001/3.png \
  --document-id bai-001 --output-dir outputs/bai-001-final
```

Kết quả là `outputs/bai-001-final/document.md`, kèm OCR JSON, corrected JSON và
progress để resume. Exit 2 là file đã xuất nhưng cần review. Thêm `--resume`
để tiếp tục run; `--retry-failed` và `--retry-correction` là lựa chọn tường minh.
[Hướng dẫn đầy đủ](docs/exam_pipeline.md). Runner đã kiểm local; Colab/DeepSeek
thật được hoãn theo yêu cầu người dùng, chưa coi end-to-end là verified.

Unified OCR runner có CLI và FastAPI. HunyuanOCR Base nhận dạng/layout/reading order; SVTR nhận diện đối chứng toàn bộ crop dòng text/mixed, gồm dòng có chữ cái ngoài công thức. Dòng formula không chạy SVTR; số và dấu câu ngoài công thức chưa đủ để chọn dòng. Construct giữ cả hai prediction, dùng Hunyuan làm nội dung provisional và giữ nguyên LaTeX. Lỗi SVTR riêng region có text null/diagnostic, không làm mất tài liệu. Branch `feature/llm-correction-local` bổ sung bước sửa chính tả DeepSeek và ghép Markdown chạy local sau khi lấy JSON.

Demo web tích hợp hỗ trợ kỳ thi → rubric/tài liệu → PDF nhiều trang → OCR/LLM →
duyệt văn bản → mapping nhiều câu → index/retrieval → chấm official rubric →
giảng viên review/chốt điểm, kèm citation và lịch sử qua restart. Điểm AI và điểm
chốt được lưu riêng, đầu vào cũ không được chốt. Cần cài thêm
`requirements-rag-local-embedding-cpu.txt` để index bằng embedding local; xem
[runbook](docs/frontend_ocr_runbook.md). Thống kê tổng hợp chưa thuộc bản này.
Chất lượng model/điểm thật chưa đánh giá vì chưa có bộ điểm chuẩn; xem
[evidence kỹ thuật](docs/rag_integration_validation.md) và
[trạng thái đánh giá](docs/rag_grading_evaluation.md).

Để **Run all trên Colab rồi gửi ảnh từ chương trình local qua API/tunnel**, dùng
[`ocr_colab_svtr_gpu_run_all.ipynb`](notebooks/ocr_colab_svtr_gpu_run_all.ipynb).
Thêm `OCR_API_KEY` và `NGROK_AUTHTOKEN` vào Colab Secrets, dùng weights Drive như
notebook GPU hiện tại, chờ **API READY**, rồi cập nhật URL `/ocr` trong `.env` local.
Notebook giữ nguyên installers/dependencies, tự chạy smoke và mở HTTPS tunnel;
server tiếp tục chạy sau cell cuối. [Cách dùng](docs/ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).

## Sửa chính tả DeepSeek và ghép đề nhiều ảnh

Hai notebook triển khai có mục **Xuất một đề gồm nhiều ảnh**: khai báo thứ tự ảnh,
tải ZIP chứa JSON OCR nguyên bản và `exam-input.json`. Trên local, đặt
`DEEPSEEK_API_KEY` trong `.env` tại repository root rồi chạy các lệnh bên dưới
từ thư mục đó. CLI tự nạp `.env`, ưu tiên biến môi trường đã đặt sẵn:

```bash
.venv/bin/python -m src.llm_correction \
  --input /path/to/exam-input.json --output outputs/de-001/corrected.json

.venv/bin/python -m src.document_export \
  --input outputs/de-001/corrected.json --output outputs/de-001/document.md
```

Một manifest tương ứng một đề, mọi ảnh/trang ghép vào **một** `document.md`.
**Mặc định khôi phục toàn bài**: gửi cả hai Markdown OCR thô Hunyuan/SVTR trong
một request, dùng ngữ cảnh qua trang, cho phép nối/tách từ và sửa ngoài word
candidates. `corrected.json` có `mode=full_document`, Markdown và review riêng;
nguồn/request nằm trong `corrected-context/`. Renderer đọc được cả JSON mới và
schema spans cũ, chạy offline không cần key/GPU. Kết quả toàn bài luôn cần
review (exit 2), có cảnh báo khi chữ số/math khác nguồn; API lỗi không xuất bản
chép giả thành công. Không ghi đè output hoặc tự retry.

Muốn dùng lại cách sửa từng từ có guard: thêm `--mode spans` vào CLI correction,
hoặc `--correction-mode spans` vào runner `src.exam_pipeline`. Run mới của runner
mặc định toàn bài; resume giữ mode đã lưu, run cũ thiếu mode tiếp tục bằng spans.

CLI xuất bundle toàn bài riêng vẫn dùng được:

```bash
.venv/bin/python -m src.llm_correction.full_document \
  --input /path/to/exam-input.json --output-dir outputs/de-001/full-context-01
```

Thư mục đích phải mới. [Cách dùng và kết quả so ảnh thật](docs/deepseek_document.md#khôi-phục-toàn-bài-từ-hai-markdown-ocr).

[Hướng dẫn và schema](docs/deepseek_document.md),
[JSON mẫu](examples/deepseek_document_demo/corrected.json),
[Markdown hai trang mẫu](examples/deepseek_document_demo/document.md),
[evidence và giới hạn kiểm chứng](docs/deepseek_document_validation.md).
Ví dụ dùng edits giả lập; chất lượng DeepSeek thật chưa được xác minh nếu chưa
chạy smoke có API key. Toán không delimiter được xử lý bảo thủ, chưa phục dựng
hình/bảng hoặc khử ảnh chồng lấn.

Cấu hình chuẩn trích từ [`Hunyoan.ipynb`](notebooks/Hunyoan.ipynb), luồng cuối `INLINE_PROMPT_V2`: Transformers **5.13.0**, processor **backend="pil"**, attention mặc định, 1048576 pixels/1600 cạnh dài, 4096 tokens, sampling tắt, penalty 1.08, cache bật. BF16 chỉ dùng khi GPU hỗ trợ native; `precision="fp16"` có thể đặt rõ cho T4. Không tự load LoRA hoặc quay lại prompt line-level cũ.

## Cài runtime OCR riêng

Không cài đè Transformers 5.13.0 lên môi trường MFR legacy 4.52.3. Môi trường local/server cần GPU, weights Base và export SVTR hiện có (SVTR có thể tắt):

```bash
python3 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install -r requirements-ocr-server.txt
```

Cài PyTorch CUDA phù hợp GPU trước nếu cần. Các requirements ở trên chỉ dành cho môi trường local/server riêng; Colab dùng overlay độc lập bên dưới. Chỉnh `examples/ocr_server_config.json` hoặc tạo bản config riêng: `hunyuan.model_path`, `svtr.model_path`, `hunyuan.device`, `hunyuan.precision`, `ocr.use_svtr`. Weights không nằm trong Git. Chạy từ repository root; config relative model/artifact paths theo cwd.

## Dependencies trên Colab

Dùng [`deploy_ocr_colab.ipynb`](notebooks/deploy_ocr_colab.ipynb) trong **GPU runtime mới**. Nếu đã chạy installer cũ, ngắt kết nối và xóa runtime rồi tạo lại; restart kernel không khôi phục các package bị downgrade. Không cài `requirements-ocr-server.txt` vào Python hệ thống của Colab. `requirements.txt`, `requirements-svtr-cpu.txt` và requirements local được giữ nguyên.

[`requirements-colab.txt`](requirements-colab.txt) độc lập, giữ `transformers==5.13.0` và không kéo các pin NumPy/Requests/OpenCV/Paddle của local. Installer [`scripts/colab_dependencies.py`](scripts/colab_dependencies.py) thực hiện:

1. Ghi Python/platform và metadata đang có hiệu lực (theo [API metadata Python](https://docs.python.org/3/library/importlib.metadata.html), không ghi đè bằng metadata cũ xuất hiện sau), đối chiếu NumPy import/version/path trước cài; sinh constraints **đúng phiên bản đang có** của Torch, Torchvision, NumPy, Requests, Pillow, mọi OpenCV provider, Torchaudio/Triton và các NVIDIA libraries nếu có.
2. Ghi kết quả `pip check` trước cài, kể cả lỗi có sẵn như IPython thiếu Jedi. Overlay khai báo Jedi; dry-run phải giải quyết toàn bộ conflicts trước khi cài thật. Conflicts còn lại hoặc cần đổi foundation sẽ chặn cài; `pip check` sau cài bắt buộc đạt.
3. Chạy `pip install --dry-run --report` với constraints. Kiểm kế hoạch không đổi foundation, không thêm OpenCV provider khác, không trộn Paddle CPU/GPU và không phá requirements của các consumers đã cài.
4. Chỉ cài thật sau khi plan hợp lệ, khóa các phiên bản đã resolve, rồi so phiên bản trước/sau và chạy `pip check` lần nữa. Không dùng `--no-deps`.
5. Trong process mới: import các thư viện chính/Hunyuan class, kiểm Torch CUDA kernel, native BF16 và Paddle/NumPy CPU hoặc GPU kernel. Sau khi có weights: Hunyuan inference smoke và SVTR tensor parity trên thiết bị đã chọn phải đạt trước server. Formula separation cần xem tay; smoke/parity không phải benchmark accuracy.

Chọn trước khi chạy cell dependencies:

```python
USE_SVTR = True       # False: chỉ Hunyuan, không cài Paddle
SVTR_DEVICE = 'cpu'   # Hoặc 'gpu:0'; độc lập với hunyuan.device
PADDLE_VERSION = '3.3.0'  # Candidate theo wheel matrix; chưa tự coi là verified
PADDLE_INDEX = None   # CPU dùng PyPI
# GPU: chọn explicit từ matrix chính thức, ví dụ nếu driver/wheel phù hợp:
# PADDLE_INDEX = 'https://www.paddlepaddle.org.cn/packages/stable/cu126/'
```

Paddle `3.0.0` vẫn là provenance của export và runtime local đã kiểm, không có nghĩa nó tương thích mọi Python/NumPy/CUDA của Colab. Paddle docs hiện có candidate 3.3.0 với Python 3.9–3.13 và các CUDA wheel riêng. Resolver kiểm wheel/Python/dependency metadata dưới constraints; import và kernel smoke kiểm ABI/NumPy/CUDA thực tế; SVTR parity so với retained export bằng tolerance hiện có. Nếu bước nào lỗi, dừng, giữ diagnostics và chọn cấu hình runtime phù hợp; không tự hạ foundation hoặc nới tolerance.

GPU chỉ cài `paddlepaddle-gpu`; CPU chỉ cài `paddlepaddle`. Nếu có distribution đối nghịch, tạo runtime mới, không cài chồng hai distribution cùng cung cấp module `paddle`. Không suy CUDA wheel từ dòng “CUDA Version” của `nvidia-smi` đơn thuần; đối chiếu driver, wheel và kernel smoke. Đổi CPU/GPU sau cài cũng nên dùng runtime mới.

Evidence trong `/content/ocr-dependencies/`: `before.json`, `foundation-constraints.txt`, `dry-run.json`, `resolution-constraints.txt`, `installed.json`, `after.json`, `pip-check-before.txt`, `pip-check-after.txt`, `runtime.json`. Model smoke ở `/content/ocr-smoke.json` và `/content/ocr-svtr-smoke.json`; lưu kết quả cần thiết trước cell cleanup, không đưa ảnh/nội dung bài thi/secret vào Git. Colab GPU model validation vẫn pending đến khi có kết quả thật.

Nếu Python 3.13 gặp constraint `numpy==1.26.4`, xem `before.json`: bản mới ghi cả metadata đang có hiệu lực và NumPy import thực. Metadata cũ ở đường dẫn ưu tiên thấp không được ghi đè bản đang dùng. Nếu metadata/import lệch nhau thì dừng để kiểm tra môi trường; nếu bản thực vẫn là 1.26.4 thì cần runtime Colab sạch có NumPy hỗ trợ Python 3.13, không tự nâng hoặc xóa constraint. [NumPy 2.1 bổ sung hỗ trợ Python 3.13](https://numpy.org/doc/2.1/release/2.1.0-notes.html). Log installer được stream và lưu ở `/content/ocr-install.log`; khi lỗi, traceback notebook kèm 60 dòng cuối.

Nguồn: [pip dry-run/report/constraints](https://pip.pypa.io/en/stable/cli/pip_install/), [Paddle Linux/Python/CUDA wheel matrix](https://www.paddlepaddle.org.cn/documentation/docs/en/install/pip/linux-pip_en.html). Đối chiếu local trong môi trường tạm đã đạt pip check/kernel/SVTR parity 3/3 với Python 3.13.1, NumPy 2.5.5 và Paddle CPU 3.3.0; đây chưa phải xác nhận Hunyuan/Paddle GPU trên Colab. Tài liệu nguồn không thay thế smoke trên runtime của bạn.

## Python và CLI

```python
from src.ocr_pipeline import OCRPipeline

pipeline = OCRPipeline("examples/ocr_server_config.json")
try:
    document = pipeline.run("data/input/example.png")
finally:
    pipeline.close()
```

```bash
.venv-ocr/bin/python -m src.ocr_pipeline \
  --config examples/ocr_server_config.json --preset base_svtr \
  --input data/input/example.png --output document.json
```

`--preset base` tắt SVTR; `base_svtr` bật SVTR. Hai preset giữ cùng config Hunyuan. CLI exit 0 = success, 2 = JSON hoàn tất có warning/chưa xác nhận, 1 = lỗi. Output đã tồn tại bị từ chối ghi đè. `--mock-response examples/hunyuan_response.json --preset base` replay offline, không gọi model/GPU; không phải benchmark nhận dạng.

`artifacts.keep=false` mặc định dọn ảnh/crops khi xong hoặc lỗi. JSON vẫn giữ prediction/raw/mapping/diagnostics. Crop paths là reference ephemeral, không phải URL tải ảnh. Khi cần debug local, đặt `artifacts.keep=true`, `artifacts.directory` vào thư mục riêng; mỗi run giữ `document.json` và stage artifacts. Người dùng tự quản retention phần opt-in này; server luôn ép keep=false.

## FastAPI demo

```bash
export OCR_CONFIG="$PWD/examples/ocr_server_config.json"
# Đặt OCR_API_KEY qua secret manager hoặc environment của phiên chạy.
.venv-ocr/bin/python -m uvicorn src.ocr_server.app:create_app \
  --factory --host 127.0.0.1 --port 8000 --workers 1
```

`OCR_API_KEY` là bắt buộc, không có default secret. Model load một lần ở lifespan; thiếu config/weights/key báo lỗi startup. `/health` trả readiness và device. `/ocr` dùng multipart `image` và Bearer key:

```bash
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/ocr \
  -H "Authorization: Bearer ${OCR_API_KEY}" \
  -F "image=@data/input/example.png" > document.json
```

FastAPI parent giám sát một OCR process giữ model, một lock inference; busy trả 429. Job deadline mặc định 480 giây, startup/recovery 360 giây và cleanup 5 giây. Timeout/crash/OOM dọn process và SVTR con trước khi reload tối đa một lần; không tự chạy lại ảnh lỗi. Nếu cleanup/recovery không xác nhận được, server unavailable và giữ tiến độ capture. Client timeout không tự hủy GPU job; server deadline thực thi trong supervisor. Không có queue hoặc cache kết quả server. Upload mặc định PNG/JPEG đúng media type, tối đa 15 MiB và 20 triệu pixels; body multipart được chặn trước spooling, overhead hữu hạn 64 KiB.

| HTTP | Ý nghĩa |
| --- | --- |
| 400 | Thiếu image/ảnh lỗi/truncated |
| 401 | Thiếu/sai Bearer key |
| 413 | Vượt giới hạn bytes/pixels/body |
| 415 | Format/media type không khớp PNG/JPEG |
| 429 | OCR đang xử lý request khác |
| 503 | Chưa ready/recovering/unavailable; request bị từ chối trước inference |
| 504 | Job hết deadline, supervisor đã xác nhận kết thúc process |
| 502 | Lỗi pipeline/model/parser, có diagnostic phù hợp |
| 500 | Lỗi nội bộ, không lộ stack trace |

Response chỉ là Document Construct JSON, không crop/base64. Error body `{"error":{"code":"...","message":"...","request_id":"..."}}`, có thể thêm diagnostics. API mới khác envelope OCR-only cũ; không trỏ client Hunyuan remote cũ sang URL này rồi coi schema tương đương. Logs mặc định chỉ stage/timing/status, không text bài thi/key.

## Parser và triển khai Colab

Parser strict mặc định, kiểm cả raw LaTeX để ngăn escape JSON hợp lệ làm đổi `\frac`, `\beta`, `\text`. `hunyuan.latex_escape_repair="guarded"` là opt-in có golden tests, chuẩn hóa trong `$…$`, `$$…$$`, `\(…\)` và `\[…\]` có ranh giới rõ, không whitelist tên lệnh. Giữ backslash JSON đã đúng và raw/fixed/repair events; encoding mơ hồ vẫn báo lỗi. Không phải parser LaTeX tổng quát. Output cắt token không thành tài liệu rỗng giả.

Notebook GPU worker chọn `guarded` cho demo; `\operatorname`, `\underbrace` và tên macro mới dùng cùng quy tắc ngữ cảnh. Capture giữ JSON từng ảnh trong `ocr/` và inventory `exam-progress.json`, xuất ZIP cả khi partial/blocked; cell **Resume captured exam** bỏ qua ảnh thành công đã kiểm hash. Chỉ tạo `exam-input.json` khi đủ mọi ảnh. Cập nhật source và config trên Colab nếu smoke ở
revision cũ báo `UNSAFE_LATEX_ESCAPE`; không bỏ kiểm tra smoke.

Notebook triển khai: [`deploy_ocr_colab.ipynb`](notebooks/deploy_ocr_colab.ipynb). Hướng dẫn weights/Drive/Git bundle/tunnel, early smoke và cleanup ở [Colab deployment](docs/ocr_colab_deployment.md). Notebook mới chỉ gọi source, không copy OCR logic. Notebook `hunyuanocr_api_colab.ipynb` là lịch sử API, không là config mặc định.

Hai preset chuẩn bị CER/WER/Formula CER, omission và latency khi có ground truth; chưa chạy toàn benchmark, không có số đo chất lượng từ mock. Checkpoint GPU ngay sau T02 và T17 **pending** vì chưa có runtime Colab kết nối trong phiên triển khai. Theo dõi [evidence](docs/ocr_refactor_validation.md), [task progress](tasks/todo.md), [architecture](docs/architecture.md) và [Construct contract](docs/document_construct.md).

## Kiểm thử local không cần model/GPU

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m src.ocr_pipeline --help
```

Dependencies API/test tách ở `requirements-ocr-api.txt`, không tải Torch/Transformers/weights khi cài test dependencies. Bộ tests dùng fake models tại ranh giới inference và chạy stage/contract thật. Môi trường baseline local có legacy Torch/MFR riêng; không coi test mock là xác minh model GPU.

## Các stage và CLI legacy

Phần dưới giữ hướng dẫn của các runner stage cũ phục vụ replay/benchmark, gồm policy Construct legacy và MFR tùy chọn. Chúng không phải default unified pipeline mới.

# VLM Pipeline — Preprocessing + HunyuanOCR + Classification + SVTR/MFR + Construct

Branch `vlm-pipeline` có preprocessing local, HunyuanOCR Remote API client
và stage Line Classification/SVTR/MFR/Document Construct chạy offline. SVTR nhận
crop text, MFR nhận crop formula; hai nhánh chạy CPU độc lập rồi ghép trong Construct.
Construct xuất JSON/Markdown/TXT,
chỉ yêu cầu review khi SVTR confidence thấp và khác Hunyuan. Chưa tích hợp
Verification đầy đủ, giao diện Human Review, RAG hoặc grading.

## Cài đặt

Dùng Python 3.10+ (runtime dùng để kiểm thử: Python 3.12.3):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

Runtime cơ bản gồm Pillow, NumPy, JSON Schema, Requests, python-dotenv và test
runner; SVTR/MFR dùng thêm dependencies/model riêng bên dưới. Remote mode
cần endpoint HunyuanOCR đang hoạt động; mock mode chạy hoàn toàn offline.

## Chạy preprocessing

Đặt ảnh PNG/JPEG/TIFF trong `data/input/`, sau đó chạy từ repository root:

```bash
.venv/bin/python -m src.preprocessing --input-dir data/input
```

Output được ghi mới tại `outputs/preprocessing/<run-id>/`: ảnh grayscale PNG,
ma trận transform, sidecar metadata, scan inventory, bundle và manifest.
Ảnh gốc không bị thay đổi. Các lần chạy cũ không bị ghi đè.

Cấu hình ở `examples/preprocessing_config.json`. Có thể thu nhỏ ảnh bằng cách
đặt `target_long_edge` thành số pixel mong muốn, ví dụ `2000`, và giữ
`allow_upscale: false`. Mặc định `target_long_edge: null` giữ nguyên kích thước.
Profile mặc định tắt denoise/deskew; vẫn xử lý EXIF. Xem [hướng dẫn chi tiết](docs/preprocessing.md)
để đặt orientation hints hoặc cấu hình deskew.

CLI trả 0 khi thành công, 2 khi có trang cần kiểm tra và 1 khi có lỗi.
Không có orientation hint có thể trả 2 nhưng vẫn lưu ảnh và metadata.

## Thành phần

| Đường dẫn | Vai trò |
| --- | --- |
| `src/preprocessing/` | Đọc ảnh, EXIF, grayscale, denoise/deskew tùy chọn, resize, transforms, batch CLI |
| `src/hunyuan_ocr/` | API client, strict response validation, bbox pixel, overlay, crop, traceability và CLI |
| `src/line_classification/` | Phân loại text/formula/mixed từ delimiter, metadata giải thích và CLI offline |
| `src/svtr/` | Import/kiểm định model, pad trắng dòng dài, Paddle CPU recognition và artifact độc lập |
| `src/mfr/` | Pix2Text MFR ONNX CPU, pad trắng giữ tỷ lệ công thức, prediction độc lập |
| `src/document_construct/` | Resolve nội dung, kiểm inventory, ghép dòng/trang và xuất JSON/MD/TXT offline |
| `examples/hunyuan_response.json` | Fixture khôi phục từ 19 dòng API thực tế người dùng cung cấp |
| `src/contracts/`, `schemas/` | Dependency xác thực metadata dùng chung; giữ contract v2 và CLI validator hiện có |
| `examples/preprocessing_*.json` | Config và sidecar fixture tổng hợp |
| `examples/pipeline_scenarios.json` | Fixture contract tổng hợp dùng bởi regression tests; không phải pipeline OCR đã triển khai |
| `examples/segmentation_bundle.json` | Fixture tổng hợp kiểm việc preprocessing mới lưu lịch sử và xóa kết quả detection cũ khỏi trạng thái hiện hành |
| `tests/` | Test preprocessing và regression tests của contract dùng chung |

Các trường OCR/formula trong canonical schema v2 được giữ để tương thích metadata.
Stage HunyuanOCR xuất sidecar/index riêng, chưa xuất canonical bundle có kết quả
verification. API Python, CLI, cấu hình và artifact preprocessing giữ nguyên.

## Chạy HunyuanOCR

Sao chép `.env.example` thành `.env`, điền URL đầy đủ đến `/ocr`, token và
timeout. Client gửi `POST` multipart field `image`, header Bearer như API Colab.

```bash
# Remote: gọi preprocessing hiện có rồi gửi normalized PNG đến API.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/input

# Offline: replay 19 dòng fixture, không gọi API và không cần token/GPU.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/input \
  --mock-response examples/hunyuan_response.json

# Offline từ kết quả online đã ghi: mỗi ảnh dùng đúng response của nó.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/bai-001 \
  --mock-recording data/mocks/hunyuan_live.json

# Tiêu thụ một preprocessing run đã hoàn tất, không preprocessing lại.
.venv/bin/python -m src.hunyuan_ocr \
  --preprocessing-manifest outputs/preprocessing/<run-id>/manifest.json
```

Output mới ở `outputs/hunyuan_ocr/<run-id>/`: raw response bytes, metadata HTTP,
OCR JSON, overlay và crop từng dòng. Text giữ nguyên, không sửa chính tả. Mock
chỉ replay fixture, không nhận dạng ảnh đầu vào. Xem [hướng dẫn HunyuanOCR](docs/hunyuan_ocr.md)
và [kế hoạch triển khai](docs/hunyuan_integration_plan.md).

`--mock-recording` kiểm SHA-256 của ảnh normalized và replay nguyên body JSON
đã nhận online; ảnh chưa có trong recording sẽ báo `MOCK_IMAGE_NOT_RECORDED`.
File `data/mocks/hunyuan_live.json` và các response riêng trong
`data/mocks/responses/` được tạo khi chạy ảnh local, nằm ngoài Git cùng `/data/`.
Kết quả kiểm tra thực tế ở [báo cáo live/offline](docs/hunyuan_live_check.md).

## Chạy Line Classification

Đọc một OCR run đã hoàn tất, không gọi API hoặc đọc `.env`:

```bash
.venv/bin/python -m src.line_classification \
  --ocr-manifest outputs/hunyuan_ocr/<ocr-run-id>/manifest.json \
  --run-id <classification-run-id>
```

Output mới tại `outputs/line_classification/<run-id>/`. Dòng có vùng toán trong
delimiter hợp lệ và không có chữ cái bên ngoài là `formula` (kể cả `$x=1$.`);
có chữ cái ngoài delimiter hoặc delimiter lỗi là `mixed`.
Không có delimiter là `text`, kể cả `x^2+2x=0`.
Delimiter lỗi kèm metadata cảnh báo. Không có nhãn `unknown`.
OCR nguồn, text, bbox, crop và thứ tự dòng được giữ nguyên. Xem
[rule, metadata và artifact](docs/line_classification.md).

## Chạy SVTR trên CPU

```bash
.venv/bin/python -m pip install -r requirements-svtr-cpu.txt

# Import bản export hiện có; chỉ cần làm một lần trên mỗi máy.
.venv/bin/python -m src.svtr.prepare \
  --source-bundle ../IT3150-3Minh/models/inference/paddle-20261205-02/svtr
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr.verify

# Chạy recognition cho label=text/mixed, giữ nguyên artifact nguồn.
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr \
  --classification-manifest outputs/line_classification/<run-id>/manifest.json

# Hoặc nhận dạng một crop độc lập.
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr --crop data/crop.png
```

Model mặc định ở `models/inference/svtr_viethtr/`, output mới tại
`outputs/svtr/<run-id>/`. Crop dài được pad trắng trên/dưới trước resize giữ tỷ lệ;
không ép ngang hoặc cắt chữ. Mỗi trang có thêm `ocr.json` tổng hợp: giữ nguyên
OCR Hunyuan, thêm label/classification và prediction `svtr` cho từng dòng.
Xem [SVTR: API, preprocessing và artifact](docs/svtr.md).

## Chạy MFR trên CPU

```bash
.venv/bin/python -m pip install torch==2.7.1+cpu --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements-mfr-cpu.txt
OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 .venv/bin/python -m src.mfr \
  --classification-manifest outputs/line_classification/<run-id>/manifest.json
```

MFR dùng bundle local ở `models/mfr/`, chỉ nhận dòng formula. Pad nền trắng cân
hai phía thành ảnh vuông rồi resize 384×384 để giữ tỷ lệ công thức. MFR và SVTR
cùng nhận classification manifest, không phụ thuộc output của nhau. Output mới
ở `outputs/mfr/<run-id>/`, có prediction và OCR enriched riêng. Xem
[hướng dẫn model, padding và ghép hai nhánh](docs/mfr.md).

## Chạy Document Construct

Đọc output đã hoàn tất, không chạy lại model hoặc gọi API:

```bash
.venv/bin/python -m src.document_construct \
  --input-manifest outputs/svtr/<run-id>/manifest.json \
  --mfr-manifest outputs/mfr/<mfr-run-id>/manifest.json \
  --artifact-root . --run-id construct-001
```

`--mfr-manifest` là tùy chọn; ghép MFR yêu cầu cùng classification run và hash
với input chính (SVTR hoặc Classification). JSON giữ cả hai prediction; Construct
không cần ảnh hoặc runtime inference.

Cũng nhận manifest HunyuanOCR/Classification và SVTR cũ chưa có `ocr.json`
tổng hợp. Mỗi run mới ở `outputs/document_construct/<run-id>/` có
`document.json`, `document.md`, `document.txt`, snapshot input và completion manifest.
JSON là nguồn có cấu trúc chính thức; MD/TXT chỉ chứa nội dung được chọn, không
chèn nhãn. Markdown chưa bảo đảm bố cục hiển thị từng dòng; Human Review nên
render từ JSON.

Ưu tiên nội dung cuối đã xác nhận, sau đó SVTR cho text; fallback Hunyuan khi
SVTR thiếu/lỗi/rỗng. Formula/mixed/unknown giữ Hunyuan. MFR chỉ bổ sung prediction; chưa tích hợp MFD.
Chỉ tạo `pending_review` cho text có SVTR thành công, confidence **<0.95** và
khác Hunyuan sau NFC; đổi ngưỡng bằng `--svtr-review-threshold`. Không tự gán
agreement hoặc reviewed, kể cả hai model giống nhau.

`is_complete` chỉ nói inventory; `is_provisional`/`is_fully_verified` nói trạng
thái xác nhận các dòng hiện diện. Dòng chưa đối chứng không tự vào hàng đợi review.
Exit `2` vẫn là export hoàn tất có cảnh báo/chưa xác nhận, không phải crash.
Exit `1` có thể có partial output; kiểm `export_completed` và manifest.
Việc chấm điểm phải kiểm riêng completeness, verification và lỗi dữ liệu.
Xem [contract, partial output và ví dụ](docs/document_construct.md).

## Kiểm thử

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m src.preprocessing --help
```

Test preprocessing dùng ảnh tổng hợp. Test OCR dùng fixture 19 dòng thực tế và
HTTP server local để kiểm upload, raw/schema, geometry/crop, timeout, mất kết
nối và no-content. Không cần GPU, không gọi Colab, chưa đo CER/WER.

## RAG CLI (development)

The RAG/grade CLI and its sample evaluation utilities are documented in
[`docs/rag_cli.md`](docs/rag_cli.md). Install its optional API/vector-store stack
with `pip install -r requirements-rag.txt`. Grading uses DeepSeek through its remote
API and does not install PyTorch. Local Hugging Face embeddings are a separate,
CPU-pinned option in `requirements-rag-local-embedding-cpu.txt`. For GPU, install
a platform-appropriate PyTorch wheel first, then use
`requirements-rag-local-embedding.txt`; see
[`docs/rag_integration_validation.md`](docs/rag_integration_validation.md) for
the dependency and license boundary. The CLI parser expects structured
`exam.md`; the web path uses approved OCR snapshots, official rubric revisions,
and question mappings.
