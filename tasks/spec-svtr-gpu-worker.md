# Spec: SVTR GPU worker cho Colab — V1

Trạng thái: **Approved** bởi người dùng ngày 11/12/2026, gồm bổ sung bên dưới.

## Mục tiêu và giả định

Người dùng chạy notebook mới `notebooks/deploy_ocr_colab_svtr_gpu.ipynb`, giữ Hunyuan và SVTR trên GPU,
đồng thời nhận JSON Document Construct qua API hiện có. Hunyuan dùng môi trường
Colab; SVTR dùng Python venv và process riêng trên cùng máy/GPU. Một worker SVTR
load model một lần trong vòng đời server. Giả định tiếp tục dùng một Uvicorn worker
và xử lý tuần tự như hiện tại.

## Căn cứ

Runtime người dùng: Python 3.13, Torch 2.14.1+cu130, NumPy metadata/import đều
2.4.6. Installer thất bại ở dry-run, chưa thực hiện bước install.

Paddle GPU 3.3.0 cu126 yêu cầu NVRTC cu12 12.6.77, runtime giữ 12.9.86.
Metadata wheel 3.3.0 và 3.3.1 cu130 cũng không khớp foundation:

| Package | Runtime đang giữ | Paddle 3.3.x cu130 yêu cầu |
|---|---|---|
| nvidia-cuda-runtime | 13.0.96 | 13.0.88 |
| nvidia-cublas | 13.1.1.3 | 13.0.2.14 |
| nvidia-cudnn-cu13 | 9.24.0.43 | 9.13.0.50 |
| nvidia-nccl-cu13 | 2.30.7 | 2.28.3 |
| nvidia-nvjitlink | 13.5.37 | 13.0.88 |

Wheel 3.4.0 cu130 vẫn yêu cầu cuDNN 9.20.0.48, khác foundation 9.24.0.43.
Không khắc phục bằng cách chỉ đổi index hoặc bỏ constraints.

Nguồn metadata: các wheel Linux cp313 tại
https://www.paddlepaddle.org.cn/packages/stable/cu130/paddlepaddle-gpu/.

## Hợp đồng chạy

- Thêm tùy chọn `svtr.python_executable` (mặc định null). Null giữ recognizer trong
  process hiện tại; đường dẫn interpreter hợp lệ chọn recognizer qua worker.
- Proxy giữ API `describe()`, `recognize_bytes(data, input_path=...)`, `close()`.
  Không đổi thuật toán preprocess, CTC, weights, tolerance hoặc schema prediction.
- Worker nhận đúng bytes crop đã kiểm hash, không mở lại crop gốc. Metadata và
  ảnh padding tiếp tục tuân thủ artifact contract hiện có.
- Giao tiếp JSON có phiên bản và giới hạn kích thước qua kênh local riêng do
  parent tạo; không dùng pickle, shell hoặc cổng mạng. Logs không đi chung kênh
  response và không ghi bytes/nội dung crop hoặc secrets.
- Worker không nhận OCR_API_KEY hay NGROK_AUTHTOKEN. Không kế thừa Python package
  paths của kernel. Cần kiểm tra library search paths để tránh nạp CUDA/cuDNN từ
  môi trường Hunyuan vào worker.
- Init lỗi thì chặn startup; timeout, process chết hoặc protocol hỏng khiến
  proxy fail rõ ràng và đóng worker. Không tự retry hoặc fallback sang CPU.
  Lỗi inference riêng region giữ chính sách bảo toàn Hunyuan hiện tại.
- `close()` có thể gọi nhiều lần; đóng IPC, terminate/kill có thời hạn và reap
  process. Startup lỗi cũng phải dọn worker.

## Cài đặt và notebook

Helper trong `scripts/` tạo venv không dùng system-site-packages, rồi dry-run,
khóa resolution, install và pip check trong venv. GPU runtime ứng viên ban đầu:
Paddle 3.3.0 cu130; không cài Torch vào venv SVTR, không kéo requirements local
pin NumPy 1.26.4 vào Python 3.13. Không dùng `--no-deps`.

Cell dependencies cài overlay Hunyuan với SVTR off trong kernel hiện tại, sau đó
gọi helper chuẩn bị worker. Notebook chuyển đường dẫn interpreter vào config.
Chế độ CPU hiện có tiếp tục dùng được.

Trước server: chạy kernel smoke và `src.svtr.verify --device gpu:0` bằng interpreter
của worker; Hunyuan smoke vẫn chạy bằng interpreter Colab. Parity phải đạt với
rtol=1e-4, atol=1e-5 và decoded text trùng fixtures. Các process smoke thoát trước
khi server load models. Worker và Hunyuan vẫn chia sẻ VRAM, cần smoke thật để
phát hiện OOM; không coi process isolation là tăng bộ nhớ GPU.

## Source, style và lệnh kiểm chứng

Source worker/proxy ở `src/svtr/`; chọn adapter ở `src/ocr_pipeline/`;
helper cài đặt ở `scripts/`; notebook và hướng dẫn ở các vị trí hiện có.
Theo convention Python hiện tại, dùng explicit arguments và JSON dictionaries:

```python
prediction = recognizer.recognize_bytes(data, input_path=path)
```

Lệnh local dự kiến, sau khi thêm tests:

```bash
.venv/bin/python -m pytest tests/test_svtr_worker.py tests/test_svtr_worker_install.py tests/test_ocr_lifecycle.py tests/test_ocr_deployment.py -q
.venv/bin/python -m pytest tests/ -q
git diff --check
```

Lệnh parity trên Colab sau khi helper tạo môi trường:

```bash
/content/svtr-gpu/bin/python -m src.svtr.verify --model-dir /content/ocr-models/svtr --device gpu:0 --report /content/ocr-svtr-smoke.json
```

## Tiêu chí nghiệm thu và ranh giới

- RED trước sửa với pytest; tests IPC dùng process thật và fake model để kiểm
  Unicode/bytes, load-once, metadata, crash/timeout, malformed responses và cleanup.
- Tests pipeline kiểm chọn worker qua config và giữ API output/lifecycle hiện có.
- Installer tests chứng minh mọi mutation của Paddle nằm trong venv; foundation
  Colab và requirements local không đổi. Notebook syntax/no-output checks đạt.
- Chạy full suite; ghi GPU installation/kernel/parity/API smoke là pending nếu
  chưa có runtime Colab kết nối. Fake tests không chứng minh CUDA hoạt động.
- Luôn giữ model/prompt/export provenance và các kiểm tra hiện có. Không push,
  merge, commit secrets/model artifacts hoặc sửa các thay đổi ngoài scope.
- V1 không thêm service công khai, network authentication, queue, model fallback,
  cơ chế restart worker tự động hoặc nhiều GPU workers.

## Câu hỏi mở

Không có yêu cầu chức năng còn thiếu. Người dùng đã duyệt và yêu cầu implementation.
Khả năng kernel/parity/VRAM của Paddle trên GPU
Colab là điều kiện cần kiểm chứng bằng runtime thật, không phải giả định đã đạt.

## Bổ sung đã duyệt

- Smoke kiểm Paddle CUDA availability, GPU device, tensor GPU và inference thật.
- Kiểm CUDA/cuDNN thực tế qua loaded library paths và runtime version; venv không
  tự bảo đảm dynamic library isolation.
- Benchmark CPU/GPU dùng cùng ảnh, bbox, crop bytes/hash: model loading, cold,
  warm, mean per line, total SVTR, end-to-end API latency, peak VRAM từng process
  và toàn GPU, decoded text agreement. Báo rõ định nghĩa và giới hạn sampling.
- Giữ recognize_bytes(), batch size 1, inference và chế độ CPU lựa chọn tường minh;
  không fallback CPU, không batch inference.
- Không đổi Hunyuan/preprocessing/classification/Construct/JSON contract ngoài
  tích hợp worker cần thiết. Notebook cũ giữ nguyên trong lượt implementation này.
- GPU installation, kernel smoke, parity, VRAM, benchmark và end-to-end GPU API
  smoke đều pending nếu không có runtime Colab thật. Không push/merge.

## Bổ sung routing SVTR — 13/12/2026

Theo yêu cầu người dùng, mở rộng SVTR sang `mixed`: dòng có chữ cái Unicode
ngoài công thức đều chạy nhận dạng trên toàn bộ crop. Giữ nguyên classifier v2
và các delimiter hiện có; số/dấu câu ngoài công thức không đủ để đổi `formula`
thành `mixed`. Delimiter lỗi vẫn là `mixed`, được nhận dạng và giữ cảnh báo nguồn.
Các dòng `text` tiếp tục chạy như trước, kể cả nội dung rỗng hoặc chỉ có số.

`formula` được bỏ qua với `FORMULA_ONLY`; không đọc crop/load model nếu cả run
không có `text`/`mixed`. CPU/GPU và benchmark crop/API dùng cùng tập nhãn.
Worker protocol, preprocessing và policy Construct `preserve_predictions` giữ
nguyên: Hunyuan/LaTeX là nội dung provisional, SVTR prediction lưu riêng.
Notebook tiếp tục gọi module của branch; cần cập nhật source và restart server
trên Colab để nhận thay đổi. Tests phải kiểm dòng mixed, công thức có số/dấu câu,
Unicode, crop integrity, enrichment và luồng OCRPipeline như notebook sử dụng.

## Addendum phục hồi — 13/12/2026

Người dùng yêu cầu thực hiện kế hoạch R01–R10/N01–N06 trong tasks/plan.md, mở rộng non-goals V1 về deadline/restart/degraded health. FastAPI dùng supervisor giữ một OCR child + SVTR hiện có; CLI/Python API vẫn in-process. Job480s, startup/recovery360s, cleanup5s; không tự retry ảnh, tối đa một reload toàn pipeline. SVTR có riêng một restart cùng config ở ranh giới ảnh; failed thì Hunyuan giữ kết quả với warning. Child registry/PID/start time hỗ trợ cleanup đúng process sau owner crash; không kill process GPU không thuộc run. Parent health đọc lifecycle, không inference thử.

Capture có progress/resume/partial ZIP, complete-only manifest giữ contract cũ; normalizer theo ngữ cảnh không whitelist. Không thay prompt, weights, parity tolerance, CTC, GPU→CPU fallback, queue hoặc job cache. Cleanup/recovery không xác nhận thì unavailable và giữ tiến độ; CUDA driver hỏng vẫn có thể cần runtime mới. Kiểm local bằng fake models/process thật không thay bằng chứng Colab GPU.
