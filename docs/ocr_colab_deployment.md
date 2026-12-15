# Triển khai OCR demo trên Colab

Chương trình local nhiều ảnh → correction → Markdown đã có tại
[`src.exam_pipeline`](exam_pipeline.md). Notebook Run all chỉ cung cấp OCR API;
capture/resume/correction/export chạy trên máy local. Giữ key DeepSeek ở local.

Dùng `notebooks/deploy_ocr_colab.ipynb` trong GPU runtime sạch. Notebook chỉ điều phối source; tham chiếu thực nghiệm là luồng INLINE_PROMPT_V2 cuối `Hunyoan.ipynb`. Bản thực nghiệm có cell thử cũ không chạy tuần tự đầy đủ; không dùng nó làm server notebook.

## Run all và gửi ảnh từ local qua API

Dùng [`ocr_colab_svtr_gpu_run_all.ipynb`](../notebooks/ocr_colab_svtr_gpu_run_all.ipynb)
khi muốn Colab phục vụ chương trình local. Đây là notebook riêng dựa trên
`deploy_ocr_colab_svtr_gpu.ipynb`; hai notebook triển khai cũ giữ nguyên.
Notebook Run all lấy source từ branch `feature/frontend-ocr-api`, cùng branch
chứa backend ở gốc và giao diện trong `frontend/`. Cập nhật notebook đang mở
nếu nó vẫn đặt `BRANCH = 'feature/llm-correction-local'` từ bản trước.

1. Chọn GPU runtime. Trong Colab Secrets, thêm `OCR_API_KEY` và
   `NGROK_AUTHTOKEN`, cho phép notebook truy cập. Token OCR phải là chuỗi ASCII
   không có khoảng trắng, trùng `HUNYUAN_OCR_API_TOKEN` ở local.
2. Giữ ZIP SVTR tại `MyDrive/models/svtr_viethtr.zip` và cache Hunyuan tại
   `MyDrive/models/hunyuanocr_15.zip` như notebook gốc. Nếu Drive hỏi quyền mount
   lần đầu, cấp quyền; không cần upload ảnh smoke hay nhập thứ tự trang.
3. Chọn **Runtime → Run all**. Notebook kiểm Secrets, GPU, source, dependencies,
   weights; tự tạo ảnh chữ bằng Pillow, chạy Hunyuan smoke và SVTR
   kernel/library/parity smoke; khởi động Uvicorn và HTTPS tunnel. Request thử
   qua URL công khai phải trả HTTP 200 và Document Construct trước **API READY**.
4. Chép `HUNYUAN_OCR_API_URL=.../ocr` vừa in vào `.env` local, giữ token trùng
   Secrets và timeout 600 giây. Gửi multipart field `image`, Bearer token;
   ví dụ Python đọc `.env` và lưu nguyên JSON có trong cuối notebook.
   Không chạy parser Hunyuan API cũ trên response Document Construct.
5. Giữ phiên Colab kết nối; server/tunnel chạy nền sau Run all. Gửi từng ảnh
   PNG/JPEG, tối đa 15 MiB / 20 triệu pixel. Khi xong, ngắt runtime hoặc chạy
   `stop_server()` trong cell mới. Chạy lại Run all sẽ dọn server/tunnel của
   notebook trước khi load lại model.

Installer base, installer worker và cell weights được giữ nguyên từ notebook
GPU: không sửa requirements, foundation Torch/CUDA, Transformers 5.13.0, Paddle
GPU 3.3.0 cu130 hoặc venv worker. Các kiểm tra smoke vẫn chặn lỗi; không fallback
CPU hoặc hạ tolerance. Benchmark/capture/resume và cell stop tự chạy không nằm
trong luồng Run all này. DeepSeek/Markdown tiếp tục chạy local như trước.

Tunnel dùng API [pyngrok 7.x](https://github.com/alexdlaird/pyngrok/blob/7.2.0/pyngrok/ngrok.py),
HTTPS và tắt traffic inspection. Không in key/token; URL tunnel có thể đổi giữa
các phiên, cần cập nhật URL local. Smoke tổng hợp chỉ chứng minh khả năng
generate/parse/transport; độ chính xác chữ/công thức vẫn cần ảnh thật và đánh giá.
Tests local kiểm orchestration/gates/cleanup, không thay thế kiểm chứng Colab
GPU và request từ máy local qua ngrok thật; các kiểm chứng đó còn pending.

## Luồng chạy từng cell của notebook triển khai cũ

Khi bật `USE_SVTR`, cả notebook này và `notebooks/deploy_ocr_colab_svtr_gpu.ipynb`
gọi module repo để chạy SVTR trên toàn bộ crop `text`/`mixed`. Dòng có chữ cái
ngoài công thức được nhận dạng; số và dấu câu ngoài công thức chưa đủ để chọn
dòng. Quy tắc nằm trong repo, không có bản sao trong cell notebook. Sau khi đổi
source, cập nhật checkout Colab từ branch/bundle mới và dừng/khởi động lại server.
Git bundle chỉ chứa commits; thay đổi local chưa commit không được đưa vào bundle.

1. Bật GPU, kiểm name/compute support. Native BF16 được kiểm với `including_emulation=False`, ghi emulation riêng. T4 dùng FP16 tường minh. Không đổi model/prompt/resize/attention để vượt lỗi mà không có phép thử đối chiếu.
2. Mount Drive, clone repository, checkout branch/revision cần demo. Nếu branch chưa được người dùng công bố, local xuất `git bundle create /tmp/ocr-source.bundle feature/ocr-pipeline-colab`, upload bundle vào `/content/ocr-source.bundle`. Notebook clone remote rồi fetch bundle; không push hoặc merge remote.
3. Trong GPU runtime mới, chỉ cài overlay `requirements-colab.txt` qua `scripts.colab_dependencies`. Chọn USE_SVTR/SVTR_DEVICE/PADDLE_VERSION/PADDLE_INDEX trước cell dependencies. Installer snapshot/constraints foundation → ghi pip check trước (kể cả IPython thiếu Jedi) → dry-run phải giải quyết toàn bộ conflicts/kiểm consumers → cài resolution đã khóa → so before/after → pip check sau → imports/CUDA/Paddle kernel process mới. Không import local requirements, không thay phiên bản foundation hoặc dùng --no-deps. Runtime đã downgrade phải xóa/tạo lại, không chỉ restart kernel. Xem README phần Dependencies trên Colab.
4. Chuẩn bị Drive archives: Hunyuan mặc định `/content/drive/MyDrive/models/hunyuanocr_15.zip`, SVTR `/content/drive/MyDrive/models/svtr_viethtr.zip`. Sửa path theo Drive thực tế. ZIP phải chứa files ở root, không thêm thư mục bao ngoài. SVTR là export hiện có gồm inference.json/pdiparams, dictionary, architecture, validation/dynamic outputs và export_manifest; không dùng training checkpoint trực tiếp cho inference.
5. Helper `python -m scripts.prepare_ocr_colab_weights` kiểm ZIP path traversal, checksum cache và SVTR export contract, không ghi đè cache khác. Nếu Hunyuan chưa có archive, notebook tải Base về runtime; không commit weights/cache/archives lên Git.
6. Cấu hình `OCR_CONFIG`, model paths và `ocr.use_svtr`; lấy `OCR_API_KEY` từ Colab Secrets, không in key. Có thể thêm `NGROK_AUTHTOKEN` nếu bật tunnel. `latex_escape_repair` mặc định strict; guarded là opt-in có tests cho bốn kiểu delimiter và arbitrary macro; chỉ sửa escape trong row.text và math có ranh giới rõ, không sửa mọi backslash.
7. Chạy smoke command nguồn trước server, để process smoke thoát và giải phóng GPU trước khi server load model:

```bash
python -m src.hunyuan_ocr.smoke \
  --config /content/ocr-server.json \
  --image /content/ocr-demo-input.image --output /content/ocr-smoke.json
```

Báo cáo chứa prompt hash, raw/fixed output, precision/native/emulation, token truncation, elapsed time, kích thước ảnh và peak VRAM. Formula separation luôn ghi `requires_human_review`: xem text/formula boxes, phân số, ma trận và hệ phương trình có bị chia mảnh không. Exit 0 chỉ xác nhận generate/parse; exit 2 là parse diagnostic và chặn server. Khi bật SVTR, notebook chạy `src.svtr.verify --device cpu|gpu:0` và yêu cầu parity đạt trước server; không hạ tolerance để vượt lỗi. Paddle candidate mới chưa coi tương thích chỉ vì pip resolve thành công. Không dùng kết quả mock để tick checkpoint model thật.

8. Chạy Uvicorn factory một worker, health polling rồi tùy chọn tunnel demo:

```bash
python -m uvicorn src.ocr_server.app:create_app --factory \
  --host 127.0.0.1 --port 8000 --workers 1
```

Không khởi động bản model thứ hai trong cùng GPU runtime. Health 200 xác nhận startup xong, chưa xác minh độ chính xác OCR. Server startup logs ở `/content/ocr-server.log` chỉ dùng chẩn đoán runtime; không có API key hoặc nội dung bài thi trong application logs mặc định.

9. POST ảnh PNG/JPEG được phép sử dụng qua multipart `image`, Bearer key, timeout client phù hợp (notebook demo 600 giây). Chỉ nhận JSON Document Construct. Base/SVTR predictions và LaTeX/order nguyên trạng; SVTR lỗi riêng region vẫn có Hunyuan/diagnostic. Busy trả429; health activity phải idle trước request tiếp. Client timeout không tự hủy inference; supervisor áp deadline 480s, dọn child/SVTR rồi reload tối đa một lần. Startup/recovery 360s, cleanup 5s; recovery fail trả503, deadline đã cleanup trả504. Driver lỗi nặng có thể vẫn cần runtime mới. Không có queue hoặc cache JSON server.
10. Stop tunnel/server bằng cell cuối; xóa ảnh mẫu và smoke JSON. Server tự dọn workspace ảnh/crops sau mỗi job kể cả lỗi. Không lưu ảnh bài thi lâu dài trên Colab; không lưu notebook output chứa bài thi/secret vào Git. Model cache có thể giữ.

## Evidence cần ghi khi có runtime

Ngay sau T02: model load, prompt hash, raw output, formula separation, native BF16/FP16 và peak VRAM. Ở T17: thêm before/after/constraints/dry-run/pip check/import/kernel/Paddle runtime và package/model/source revisions, hai presets Base/Base+SVTR, reading order/geometry, tiếng Việt/mixed/formula/EXIF/ảnh lớn, load-once/tuần tự/auth/upload/cleanup, timing/VRAM. Thiếu runtime thì checkpoint pending, chưa có số đo hoặc cam kết model thật.

Nguồn API đã đối chiếu: [PyTorch BF16 capability](https://docs.pytorch.org/docs/stable/generated/torch.cuda.is_bf16_supported.html), [Transformers HunYuanVL processor](https://huggingface.co/docs/transformers/model_doc/hunyuan_vl), [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/lifespan/). Tài liệu Transformers hiện khuyến nghị eager như điểm bắt đầu; implementation giữ attention mặc định của notebook đã thành công theo baseline được chấp thuận, chưa tự ép eager/SDPA.


## SVTR GPU worker V1: notebook riêng

Dùng `notebooks/deploy_ocr_colab_svtr_gpu.ipynb` khi Paddle GPU không thể resolve
cùng foundation Colab. Notebook cũ giữ nguyên trong lượt triển khai worker.
Spec đã duyệt: `tasks/spec-svtr-gpu-worker.md`.

Chạy tuần tự runtime GPU → Drive → source revision → dependencies → weights →
config → model smoke → optional benchmark → server → optional tunnel → POST →
upload đề nhiều ảnh → nhập thứ tự trang → tải ZIP → stop.
Notebook mặc định fetch branch `feature/llm-correction-local` từ `origin` và đặt
repo vào đường dẫn import của kernel. `SOURCE_BUNDLE=None` giữ luồng online;
file bundle cũ trong `/content` không tự thay thế source GitHub. Muốn dùng offline
thì đặt rõ `SOURCE_BUNDLE=Path('/content/ocr-source.bundle')` trước cell source.
Notebook clone chỉ nhận source đã commit vào remote/bundle. Source mới còn local
phải được commit chọn lọc rồi đưa qua Git bundle hoặc do người dùng tự publish;
workflow này không tự push/merge. Không dùng bundle cũ thiếu các module worker.

Capture nhiều ảnh đã bật sẵn: chạy cell để chọn ảnh, rồi nhập các số thứ tự theo
danh sách notebook hiển thị. Phải liệt kê đủ mỗi ảnh đúng một lần; thư mục và ZIP
kết quả tự có tên mới mỗi lần chạy. Key DeepSeek được lưu trong `.env` trên máy
local, theo [hướng dẫn sửa chính tả](deepseek_document.md); Colab chỉ cần
`OCR_API_KEY` trong Secrets, thêm `NGROK_AUTHTOKEN` nếu chủ động bật tunnel.

Notebook GPU worker chọn `hunyuan.latex_escape_repair='guarded'` cho demo;
default của thư viện và notebook cũ vẫn là `strict`. Chế độ này chỉ escape lại
backslash trong `$…$`, `$$…$$`, `\(…\)` và `\[…\]` có delimiter đầy đủ,
không whitelist tên lệnh; `\operatorname`, `\underbrace` và tên mới theo cùng policy. Không đổi prompt/model hoặc nội dung công thức. Raw/fixed output và
repair events được lưu để đối chiếu. Encoding/delimiter mơ hồ, JSON/bbox lỗi và output
bị cắt vẫn gây lỗi smoke; không bỏ assertion để tiếp tục.

Nếu smoke cũ báo `UNSAFE_LATEX_ESCAPE` với `\geqslant`, cập nhật source bằng cell
có `REPO_URL`, rồi dùng config `guarded` và chạy lại cell upload dưới **Model
smoke gates**. Không cần cài lại dependencies hoặc giải nén lại weights cho sửa
parser này. Notebook đang mở từ revision cũ vẫn có thể ghi đè config về `strict`:
dùng cell config mới hoặc sửa đúng giá trị đó trước khi chạy lại smoke.

```python
USE_SVTR = True
SVTR_DEVICE = 'gpu:0'  # 'cpu' là lựa chọn tường minh.
WORKER_BUILD = 'gpu'  # Cùng build có thể benchmark CPU/GPU.
PADDLE_VERSION = '3.3.0'
PADDLE_INDEX = 'https://www.paddlepaddle.org.cn/packages/stable/cu130/'
```

Base installer chạy `--svtr off`, giữ nguyên constraints của Torch và NVIDIA
packages. Helper worker tạo `/content/svtr-gpu/` không system-site-packages, có
bootstrap pip riêng khi Python hệ thống thiếu ensurepip, dry-run → khóa URL/hash
wheel → install → pip check → kiểm package inventory. Không cài Torch vào worker,
không dùng `--no-deps`, không kéo requirements local pin NumPy 1.26.4 vào Python
3.13. Nếu đổi CPU/GPU build, CUDA index hoặc phiên bản Paddle, chọn venv path mới;
helper từ chối đổi selection trong venv đang có. Evidence nằm trong
`/content/svtr-worker-dependencies/`; log streaming ở `/content/svtr-worker-install.log`.

Installer lưu inventory (phiên bản và metadata nguồn wheel) cùng resolution đã
khóa trong `.svtr-installation.json` ở venv, đồng thời xuất `inventory.json` và
`resolution.txt` vào thư mục evidence. Chạy lại vẫn giữ lock đầy đủ, kể cả khi
đổi thư mục evidence và dry-run không cần cài thêm package. Inventory, nguồn
wheel hoặc resolution thay đổi sẽ chặn reuse; chọn venv path mới để cài lại.
Venv đã có dependencies từ installer cũ nhưng chưa có state kiểm chứng cũng cần
path mới. Trước khi công bố install thành công, URL và SHA-256 trong metadata
wheel đã cài phải khớp dry-run đã khóa; bước này chưa xác nhận CUDA hoạt động.

Config mới có field tùy chọn:

```json
{"svtr":{"device":"gpu:0","python_executable":"/content/svtr-gpu/bin/python"}}
```

`python_executable: null` giữ recognizer trong process hiện tại, bao gồm chế độ
CPU hiện có. Đường dẫn interpreter phải tuyệt đối; không resolve symlink executable
sang Python hệ thống vì như vậy mất prefix của venv. Muốn cài CPU-only trong
notebook mới: `WORKER_BUILD='cpu'`, `SVTR_DEVICE='cpu'`. Không fallback GPU → CPU.

Worker load model một lần, nhận crop bytes đã kiểm hash qua socketpair local;
không mở cổng mạng, không dùng pickle hoặc shell. JSON frames có phiên bản,
request ID, size limit và timeout. stdout native của Paddle không đi chung IPC.
Worker không nhận API/tunnel secrets, PYTHONPATH, PYTHONHOME hoặc LD_PRELOAD;
LD_LIBRARY_PATH được dựng từ library directories của venv và driver hệ thống.
Driver search path có `/usr/lib64-nvidia` cho Colab; CUDA/cuDNN trong venv vẫn
đứng trước các đường dẫn hệ thống. Không kế thừa toàn bộ LD_LIBRARY_PATH của
kernel hoặc thêm CUDA toolkit stubs. Nếu gặp `ImportError: libcuda.so.1` sau khi
cài dependencies thành công, cập nhật source worker và chạy lại SVTR smoke;
không cần cài lại Paddle chỉ để sửa đường dẫn driver.
Crash/timeout/protocol failure đóng/reap worker, không retry inference. Startup
lỗi chặn server; stop pipeline đóng worker. Linux parent-death signal cũng kết
thúc worker khi API parent bị kill. Pipeline cho phép một lần restart cùng cấu hình tại ranh giới ảnh; thất bại thì giữ Hunyuan và cảnh báo, không fallback CPU hoặc retry từng dòng. Supervisor toàn OCR có một reload budget riêng.

Venv chỉ tách Python packages. Smoke thực tế phải chạy tensor inference/parity
rồi kiểm `/proc/self/maps`: libcudart/cuDNN và các CUDA compute libraries đã nạp
phải thuộc venv, libcuda của driver hệ thống được phép. Runtime gọi
`cudaRuntimeGetVersion` và `cudnnGetVersion` từ đúng paths đã nạp, ghi cả build
versions và runtime versions. Thiếu library evidence hoặc nạp library ngoài venv
là lỗi chặn smoke. Sau inference GPU đầu tiên, worker cũng kiểm library paths.
Smoke kiểm Paddle compiled CUDA, device availability/name, tensor matmul thực
trên GPU và toàn bộ export fixtures với tolerance gốc. Model/CTC/preprocessing
và batch size 1 giữ nguyên. Một số CUDA packaging/layout khác có thể bị gate từ
chối; cần điều tra evidence, không bỏ gate để tiếp tục.

```bash
python -m scripts.prepare_svtr_worker --venv /content/svtr-gpu \
  --output /content/svtr-worker-dependencies --device gpu:0
python -m src.svtr.worker_smoke --python /content/svtr-gpu/bin/python \
  --model-dir /content/ocr-models/svtr --device gpu:0 \
  --report /content/ocr-svtr-smoke.json
```

Các lệnh module chạy từ repository. Smoke report dùng exclusive creation: muốn
chạy lại dùng tên mới hoặc xóa đúng report runtime cũ như notebook thực hiện.
Hunyuan và SVTR vẫn dùng chung VRAM; process/venv isolation không làm tăng VRAM.

### Benchmark CPU/GPU

Bật `RUN_BENCHMARK=True` khi đã pass smokes và server đang dừng. GPU worker build
cần sẵn có cho cả hai chế độ. Notebook chạy Hunyuan/classification một lần để
snapshot crop ledger, rồi dùng đúng bbox/crop bytes/hash đó cho CPU và GPU. Mỗi
chế độ có worker mới; benchmark không chạy parity/tensor warmup trong worker trước
cold timing. Một cold pass và mặc định ba warm passes, từng crop batch size 1.
Cold sau smoke ở process trước vẫn có thể hưởng OS/driver cache; không gọi đây là
cold machine/disk-cache benchmark.

| Metric | Định nghĩa |
|---|---|
| Model loading | Thời gian constructor recognizer trong worker; gồm bundle checks, Paddle import, predictor initialization |
| Worker startup | Wall time spawn + imports + model load + IPC init |
| Cold inference | Lần recognize_bytes đầu tiên của worker mới |
| Warm inference | Mean per-line latency từng warm pass; đồng thời lưu từng dòng |
| Mean latency per line | Mean tất cả dòng của các warm passes |
| Total SVTR | Wall duration từng full pass, không gồm load; crop benchmark không ghi ảnh pad ra disk |
| End-to-end API | POST → nhận/parse JSON; cold POST đầu và các warm POST, không gồm server startup |
| VRAM | nvidia-smi sampled peak theo pid@GPU-UUID và toàn GPU theo UUID, kèm khoảng lấy mẫu và lỗi |
| Agreement | Exact decoded string equality từng crop/pass; ghi thêm CPU/GPU stability, không phải OCR accuracy |

GPU memory sampler lấy mẫu mặc định 50 ms cộng thời gian query; báo actual maximum
sample gap. Đây là lower bound của peak, có monitoring overhead; global memory
bao gồm Colab kernel/background processes. Không có NVSMI hoặc N/A thì ghi
unavailable; thiếu PID entry không phải đo được 0. Paddle peak allocated/reserved
là allocator counters bổ sung, không thay toàn bộ VRAM của Inference engine.

API benchmark khởi động fresh server CPU rồi GPU tuần tự, dùng cùng bytes ảnh.
Báo PID Hunyuan/server và worker để đối chiếu sampled process peaks. So bbox/crop
hash trên từng response; nếu Hunyuan trả geometry/crops khác, ghi not comparable,
không diễn giải chênh lệch API latency như phép so sánh giữ nguyên đầu vào SVTR.
Không override output Hunyuan để ép pairing. Reports giữ fingerprints agreement,
không dump text dự đoán. Fixture/timing fake trong tests không là số đo GPU thật.

```bash
python -m src.svtr.worker_benchmark --artifact-root /path/to/workspace \
  --classification-manifest outputs/line_classification/RUN/manifest.json \
  --python /content/svtr-gpu/bin/python --model-dir /content/ocr-models/svtr \
  --warm-runs 3 --report /content/svtr-cpu-gpu-benchmark.json
python -m src.svtr.worker_api_benchmark --config /content/ocr-server.json \
  --image /content/ocr-demo-input.image --python /content/svtr-gpu/bin/python \
  --warm-runs 3 --report /content/svtr-api-benchmark.json
```

Snapshot benchmark được dọn bằng TemporaryDirectory; server vẫn không giữ exam
images. Cell stop dọn input/smoke/benchmark reports; lưu report được phép trước
khi dọn nếu cần evidence. Không commit ảnh/weights/secrets/notebook outputs.

Nguồn API: [Python venv](https://docs.python.org/3/library/venv.html),
[Python subprocess/pass_fds](https://docs.python.org/3/library/subprocess.html),
[Paddle synchronize](https://www.paddlepaddle.org.cn/documentation/docs/en/api/paddle/device/synchronize_en.html),
[NVIDIA selective queries](https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options).

**Chưa có evidence GPU Colab:** GPU installation, kernel smoke, parity, actual
GPU library resolution, VRAM, CPU/GPU benchmark và end-to-end GPU API smoke đều
pending đến khi chạy thật. CPU verification không thay các checkpoint này.

## Chạy capture và resume theo tên cell

Sau **Model smoke gates**, chạy cell mở đầu `assert SMOKES_PASSED`, rồi cell `response = requests.post` để xem một ảnh. Mixed/formula-only hoặc SVTR warning không làm thất bại tài liệu hợp lệ; smoke model bắt buộc vẫn giữ. Tiếp theo:

1. **Xuất một đề gồm nhiều ảnh**: chạy `CAPTURE_EXAM = True`, chọn tất cả ảnh.
2. Chạy cell `from uuid import uuid4`, nhập thứ tự trang. Cell in report complete/partial/blocked và tự tải ZIP, gồm cả khi lỗi ảnh.
3. Nếu partial/blocked: sửa nguyên nhân key/server/storage nếu có, chạy **Resume captured exam**, chọn run; nhập `RETRY` để chạy lại failed/unknown. Ảnh thành công đã kiểm hash không gửi lại. Giữ nguyên input/tên/thứ tự và model/config.
4. Chỉ khi complete mới dùng `exam-input.json` với DeepSeek local. Tải ZIP trước **Stop and remove demo input/diagnostics**. Không xóa runtime khi chưa giữ output.

Health giữ status ready/not_ready; activity cho biết idle/busy/recovering/unavailable, degraded/readiness.svtr cho biết countercheck có sẵn. HTTP200 chưa đủ để kết luận GPU idle. 429/503 chỉ retry request đã bị từ chối trước inference; timeout/reset thành unknown_outcome. Tổng budget chờ 600s/ảnh không reset theo poll/retry. Đổi runtime/model/config phải tạo run mới hoặc thực hiện khôi phục có kiểm chứng; notebook chưa tự restore ZIP sang runtime mới.

## Chẩn đoán lỗi startup

Cell `assert SMOKES_PASSED` tự in exit code và tối đa 80 dòng cuối log khi server thoát hoặc chưa ready hết thời gian chờ. Lỗi khởi tạo Hunyuan/SVTR được chuyển từ process con về server, giữ loại lỗi, thông điệp và traceback có giới hạn; credential được che trước khi hiển thị. Lỗi xử lý ảnh vẫn dùng error contract hiện có.

Process Hunyuan dùng cùng interpreter với smoke và kế thừa `LD_LIBRARY_PATH` nền để không mất đường tìm thư viện native khi bật supervisor. SVTR tiếp tục dựng đường thư viện riêng của worker environment. Nếu smoke pass nhưng startup fail, đọc nguyên nhân mới trong output của cell; chưa thể suy ra lỗi driver, weights hay dependency chỉ từ exit code 3.
