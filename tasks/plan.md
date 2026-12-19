# Kế hoạch refactor OCR Pipeline và triển khai Colab

Ngày cập nhật: 11/12/2026. Trạng thái: **kiến trúc/phạm vi đã được chấp thuận; đang triển khai tuần tự**.
Nguồn yêu cầu: bản “Refactor OCR Pipeline & Colab Deployment” đính kèm và review mới nhất của người dùng. Checklist: [todo.md](todo.md). Notebook chuẩn: [Hunyoan.ipynb](../notebooks/Hunyoan.ipynb).

## Mục tiêu và giới hạn

Tạo `feature/ocr-pipeline-colab` từ HEAD mới nhất của `vlm-pipeline`. Đưa cấu hình HunyuanOCR Base đã thử thành công vào source; tái dùng preprocessing → Hunyuan → parser/classification → SVTR tùy chọn → Document Construct V1. Có Python API, CLI và FastAPI wrapper; Colab chỉ chuẩn bị runtime, weights và gọi source.

Branch OCR chỉ xuất JSON giữ prediction/metadata cho local dùng về sau. **T13/T14 về LLM được chuyển toàn bộ sang branch riêng**, đề xuất `feature/llm-correction-local`; không tạo interface, schema, prompt, provider, validation hoặc tests LLM trong branch này. Benchmark hiện tại chỉ gồm HunyuanOCR Base và Base + SVTR. API ưu tiên demo một người: API key, giới hạn ảnh, load model một lần, xử lý tuần tự, lỗi rõ ràng; chưa làm scheduler, queue hữu hạn, execution timeout hoặc degraded-health.

Không thêm MFR/MFD/DB++/VLM thứ hai vào default inference. Giữ code/test legacy cho benchmark. Không fine-tune, xây multi-agent, frontend, RAG hoặc grading. Người dùng đã chấp thuận kiến trúc/phạm vi và yêu cầu triển khai. Branch `feature/ocr-pipeline-colab` đã được tạo; tiến độ/evidence thực tế ở `todo.md` và `docs/ocr_refactor_validation.md`. Không tự push/merge/xóa branch.

## Hiện trạng và commit bảo toàn

Phần implementation trước đây nằm trong working tree đã được commit có chọn lọc, không đổi logic inference:

| Commit | Phần được bảo toàn |
| --- | --- |
| `116eee2` | Preprocessing, geometry, metadata contracts/validators và tests |
| `ee1c925` | Hunyuan remote client, adapter, recording và classification |
| `b7f075c` | SVTR CPU, padding/crop, bundle provenance và tests |
| `d0bb966` | Document Construct V1, MFR legacy, fixtures/tests |
| `fa720fb` | README/architecture hiện hành và notebook API cũ đã bỏ output |

T01 lấy HEAD mới nhất có cả commit kế hoạch/notebook chuẩn làm nền, không quay về `4edea95` thiếu implementation. Không commit `.env`, weights/data/runtime outputs hoặc các notebook tạo dữ liệu ngoài scope. Việc xóa `ke_hoach.pdf` và `.codex/` có sẵn không thuộc commit OCR này. Bản sao source trước commit được giữ ngoài repository tại `/tmp/ocr-precommit-20261211-asbupjmz/`; đây là backup tạm, Git mới là nơi bảo toàn source lâu dài.

| Module hiện có | Tái sử dụng / thay đổi cần thiết |
| --- | --- |
| `src/preprocessing/` | `normalize_image`, `process_bundle`, discovery và transforms; giữ ảnh chất lượng cao riêng với ảnh Hunyuan |
| `src/hunyuan_ocr/` | Giữ `OCRClient`, `APIResponse`, `run_preprocessed`, `parse_response`, `adapt_lines`, `pixel_box`; thêm model backend in-process |
| `src/line_classification/` | Giữ `classify_content` text/formula/mixed và kiểm delimiter; không thay bằng rule hai nhãn đơn giản cuối notebook |
| `src/svtr/` | Giữ `SVTRRecognizer`, weights VietHTR, Paddle 3.0 CPU, checksum/padding và recognizer injection |
| `src/document_construct/` | Giữ contract `pages[].lines[]`; thêm policy giữ Hunyuan provisional, không tự chọn SVTR thắng |
| `src/mfr/` | Giữ benchmark legacy; chỉ import nhánh ghép MFR khi caller yêu cầu |

## Baseline HunyuanOCR bắt buộc

Nguồn chuẩn là `notebooks/Hunyoan.ipynb` do người dùng chỉ định. Trước khi bỏ output, file trùng byte với bản Downloads: SHA-256 `b0f274c1031e0571c00ce83582036281b7003749dd54f3ddc133c600b2c82d7c`. Bản commit chỉ bỏ output/execution metadata, giữ nguyên source từng cell. Cell numbers bên dưới tính từ 0.

| Tham số | Cấu hình lấy từ luồng thử nghiệm thành công |
| --- | --- |
| Transformers — cell 0 | **`transformers==5.13.0`** |
| Processor — cell 3 | **`backend="pil"`**, `trust_remote_code=True`; không thay bằng `use_fast=False` |
| Model — cell 3 | `tencent/HunyuanOCR`, `dtype=DTYPE`, `device_map="auto"`, `.eval()`; **không ép `attn_implementation`/SDPA** |
| Precision — cell 3 | BF16 chỉ khi GPU hỗ trợ native (`including_emulation=False`), nếu không FP16; cho phép ép FP16, ghi native/emulation/device/dtype thực tế |
| Resize — cell 20 | **MAX_PIXELS=1048576**, **MAX_SIDE=1600**, không upscale, LANCZOS, kích thước `max(1, int(size * scale))` |
| Generate — cell 7 | 4096 tokens, `do_sample=False`, `repetition_penalty=1.08`, **`use_cache=True`** |
| Prompt — cell 21 | **Nguyên văn `INLINE_PROMPT_V2` tiếng Trung**, tách text và formula, kể cả inline formula |
| Parser tham chiếu | `repair_latex_json` cell 21 và `parse_boxes` cell 9; phải thay hành vi bỏ row lỗi bằng diagnostic rõ ràng |

Prompt chuẩn:

```text
检测并识别图中的文字和数学公式。
文字和公式必须分别输出坐标。
行内公式也必须使用独立的边界框。
不要将公式和文字合并到同一个边界框。

按照阅读顺序输出JSON数组：
[
    {"box": [x1, y1, x2, y2], "text": "文字"},
    {"box": [x1, y1, x2, y2], "text": "$数学公式$"}
]

坐标归一化到 [0, 1000]。
```

Khi trích source, giữ chính xác chuỗi prompt, kể cả newline đầu/cuối, và lưu hash/revision. Notebook là bản thử nghiệm có nhiều cell cũ: `CUSTOM_PROMPT` detection-only, cell tải prompt từ GitHub `main`, tham chiếu `INLINE_PROMPT` chưa khai báo và helper trùng lặp. Chỉ trích luồng cuối `INLINE_PROMPT_V2` cùng các hàm nó gọi; không coi notebook là deployment chạy tuần tự từ đầu đến cuối. Không tải prompt động trong server.

`notebooks/hunyuanocr_api_colab.ipynb` chỉ là lịch sử API/client. Prompt line-level, Transformers version range, processor `use_fast=False` và SDPA của notebook đó **không còn là baseline**. Nếu cài đặt/runtime lỗi, điều tra trên cấu hình chuẩn; không tự quay lại cấu hình từng gây phân mảnh công thức. Bất kỳ thay đổi nào cần phép thử so sánh riêng và ghi lý do.

## Kiến trúc và config

```text
Python / CLI / FastAPI
  → OCRPipeline(config) [model instances dùng lại]
  → preprocessing hiện có [ảnh chất lượng cao + transforms]
  → resize riêng cho Hunyuan → HunyuanOCR Base
  → raw output + generation metadata → parser/classification
      text    → crop ảnh chất lượng cao → SVTR nếu bật
      formula → giữ Hunyuan LaTeX, SVTR text = null
      mixed   → giữ nguyên Hunyuan, bypass SVTR mặc định
  → Document Construct V1 [hai prediction, chưa xác nhận]
  → JSON

Giai đoạn sau, branch riêng: JSON → LLM → validation/human review → final document
```

Ưu tiên `LocalHunyuanOCRClient` triển khai `OCRClient` hiện có để dùng lại `run_preprocessed`; không gọi ngược `/ocr`. Runner ghép stage qua artifact/manifest trong workspace tạm riêng mỗi run. Không viết lại toàn bộ stage thành pipeline in-memory. CLI được opt-in giữ artifacts; server dọn sau khi lấy JSON.

Config JSON tập trung, ví dụ `examples/ocr_server_config.json`, gồm đầy đủ baseline phía trên, model paths/revisions, device/precision, `ocr.use_svtr`, preprocessing, parser mode, upload limits và diagnostic retention. Dùng JSON như config hiện có để tránh thêm YAML dependency. Hunyuan mặc định GPU, SVTR CPU; devices cấu hình độc lập. SVTR off không import/load Paddle hoặc weights SVTR. Device không hỗ trợ phải lỗi rõ, không âm thầm đổi device. Model load một lần khi tạo pipeline/startup. LoRA chỉ benchmark, không tự load adapter.

Tách `requirements-ocr-server.txt` khỏi local và legacy MFR; pin Transformers `5.13.0` ngay theo baseline, kiểm Torch/processor/GPU/precision/Paddle cùng runtime và ghi version thực của các package còn lại. `pyngrok` chỉ dành notebook demo. Không hardcode Drive paths trong source.

### Checkpoint A-GPU ngay sau T02

Nếu có runtime Colab: load model thật, kiểm prompt chuẩn/hash, raw output, tách text/formula, precision native/emulation và peak VRAM trước khi tiếp tục. Nếu không có runtime thì ghi **pending**, không nhận test mock thay thế; tiếp tục các task local và kiểm lại ở T17. Hiện local Torch 2.7.1 CPU, chưa có runtime Colab kết nối.

## Parser strict và sửa escape có giới hạn

Phân biệt raw model JSON array với envelope `{raw_output, lines, ...}` của backend Hunyuan cũ và document JSON API mới. Parser bỏ đúng code fence ngoài cùng, decode nghiêm ngặt, giữ array order làm reading order. Không sort theo tọa độ, bỏ row lỗi hoặc renumber phần còn lại.

Ưu tiên lỗi output thực tế của HunyuanOCR và golden cases từ notebook; không phát triển parser LaTeX tổng quát.

**Strict là mặc định.** JSON parse thành công chưa đủ: raw single-backslash `\frac`, `\beta`, `\text`, `\nu`, `\rho` có thể bị decode thành form-feed/backspace/tab/newline/carriage-return. Cần kiểm raw math strings và decoded text trước khi chấp nhận. Nếu có dấu hiệu escape làm đổi công thức mà không thể đối chiếu an toàn thì báo lỗi, giữ raw, không trả công thức hỏng như dữ liệu hợp lệ.

**Guarded repair là opt-in**, ví dụ `latex_escape_repair="guarded"`, mặc định tắt. Dùng `repair_latex_json` notebook làm candidate/golden reference để kiểm chứng, không chép nguyên regex rồi mặc định mọi input đều an toàn:

- Chỉ sửa raw JSON string của trường `text`, trong math spans `$…$`/`$$…$$` có ranh giới chắc chắn. Không sửa bbox/keys, phần text ngoài toán hoặc toàn tài liệu.
- Giữ escaping đúng, escaped quote và các cặp backslash có nghĩa rõ ràng. Chỉ sửa trường hợp whitelist đã có expected độc lập; xét cả strict-decode thất bại và strict-decode thành công nhưng làm đổi lệnh LaTeX. Khôi phục từ raw, không đoán ngược từ chuỗi đã mất thông tin.
- Sau repair strict-parse/schema-validate lại; lưu raw, fixed, vị trí/lý do sửa và trạng thái repaired riêng, không ghi đè raw. Thiếu delimiter, string boundary mơ hồ, command ngoài policy, linebreak/backslash không phân biệt được hoặc output cắt token → lỗi rõ, không sửa gần đúng.

Golden cases: raw `\frac`/`\beta`/`\text` có thể parse nhưng hỏng; `\alpha` làm JSON escape lỗi; command đã escape đúng; nhiều math spans; `\\`/LaTeX linebreak; escaped quotes/literal backslash; Unicode tiếng Việt và text ngoài toán; delimiter/JSON bị cắt. Expected không được tạo bằng chính repair helper. Với `\(...\)`/`\[...\]`, strict giữ nguyên nếu JSON hợp lệ; chưa mở rộng repair ngoài cú pháp notebook nếu chưa có kiểm chứng.

Box theo policy notebook API cũ đã kiểm: chỉ clamp overflow nhỏ [-10,1010] về [0,1000], lưu original/warning; overflow lớn, đảo/rỗng, boolean, NaN/Inf → lỗi. Generation metadata phải phát hiện token truncation, lưu raw/issues; không coi output chưa hoàn tất là thành công, không retry sinh văn bản khác ngầm. Guarded chỉ bật trong config triển khai sau khi test an toàn pass và ca mơ hồ bị từ chối.

## Geometry, classification và Construct

Phân biệt ba frame: ảnh gốc → ảnh preprocessing chất lượng cao → ảnh Hunyuan đã resize. Normalized bbox 0–1000 ánh xạ bằng kích thước thực sau rounding và transform chain; crop trên ảnh preprocessing, không trên ảnh Hunyuan nhỏ. Giữ `floor_min_ceil_max`, transforms và kích thước ảnh. Khi có xoay, lưu polygon góc và enclosing bbox ảnh gốc, không hứa rectangle ánh xạ ngược chính xác tuyệt đối.

Giữ classification text/formula/mixed đã có, không thay bằng rule hai nhãn cuối notebook. Formula không chạy SVTR/MFR và giữ nguyên LaTeX. Mixed giữ Hunyuan và bypass SVTR trừ khi có geometry text riêng đủ an toàn; không suy bbox từ character offsets. Kiểm mẫu phân số, ma trận, hệ phương trình còn nguyên, không bị chia thành token/crop rời do đổi prompt/config.

Giữ Document Construct V1 `pages[].lines[]`, `line_id`/`page_id`/reading order, bbox normalized/pixel, `hunyuan_content`, `svtr.text`, transforms/provenance/inventory/gaps/unresolved. Không đổi ID chuỗi thành số hoặc tạo mảng regions trùng dữ liệu chỉ để giống schema minh họa. SVTR skipped/disabled/formula/mixed có text null và skip reason. Nếu inference SVTR lỗi riêng một region, giữ nguyên Hunyuan, đặt SVTR text/confidence null, lưu diagnostic và tiếp tục tài liệu với warning; không biến lỗi model đối chứng thành document failed. Lỗi startup/config/weights phải fail rõ trước nhận request.

Runner mới gọi tham số dự kiến `construct_document(..., selection_policy="preserve_predictions")`: Hunyuan là nội dung provisional, không chọn SVTR thắng hoặc tạo final/verified. Giữ default legacy của API/CLI Construct cũ; validator/schema nhận policy đã tạo artifact, artifact cũ thiếu policy theo legacy. Không sửa assertion legacy thành policy mới để che regression. Construct không thực hiện correction.

API trả document JSON đầy đủ metadata, không ảnh/crop bytes/base64. Crop/provenance paths có thể là reference đã hết hạn sau cleanup; đánh dấu ephemeral để local không coi đó là URL tải ảnh. Raw/fixed/error/repair diagnostic giữ trong JSON hoặc diagnostic object gắn response, không log nội dung bài thi mặc định. Lưu diagnostic bền chỉ khi bật rõ ràng với retention; ảnh/crops không lưu lâu trên Colab.

## API demo một người

`GET /health`: server status, model readiness và device thực. `POST /ocr`: multipart field `image`, Bearer key từ environment, gọi pipeline đã load. Không nhận prompt/token tùy ý từ request. Server một worker, một lock inference; request khác có thể trả busy 429 ngay, không cần hàng chờ/scheduler.

Startup lỗi rõ nếu thiếu key/config/model. Validate bytes trước decode và pixels trước load đầy đủ; allowlist PNG/JPEG cho demo. Mặc định tham chiếu 15 MiB và 20 triệu pixels, cấu hình được. Mã lỗi có tài liệu: 401 auth, 400 ảnh lỗi, 413 vượt giới hạn, 415 format không hỗ trợ, 429 busy, 503 chưa ready, 502 generation/parser lỗi, 500 nội bộ; không stack trace/secret. Warning document có status rõ vẫn có thể trả 200; parse failure không giả thành document rỗng hợp lệ.

Lock/workspace thuộc công việc inference và chỉ được nhả/dọn khi công việc thực sự kết thúc. Caller timeout/disconnect không đồng nghĩa CUDA/Paddle đã dừng. Chỉ cần khóa tuần tự và finally cleanup; không làm queue deadlines, execution timeout cưỡng bức, supervisor hoặc degraded state machine. Document client timeout và restart runtime khi OOM/kernel treo. Transport field/auth của client cũ còn dùng được, nhưng document API response mới khác envelope Hunyuan cũ; không đổi URL rồi coi hai schema tương đương.

## Colab và benchmark

Notebook mới chỉ thực hiện GPU/runtime → Drive → clone/checkout → dependencies → weights → env → server → tunnel → health → upload/check JSON. Tái dùng Drive archive/cache, thêm SVTR checksum; không chép inference/parser/API vào notebook. Không commit weights/zip/secrets/ảnh/output nhạy cảm. Notebook `Hunyoan.ipynb` là tham chiếu thực nghiệm, khác notebook triển khai mỏng sẽ tạo.

Không tự push. Notebook có thể clone branch đã được người dùng công bố riêng, hoặc clone remote rồi fetch Git bundle chứa commit feature local đã kiểm. Phải in/kiểm branch và revision trước startup; clone không thể nhận code còn untracked. Drive paths chỉ ở notebook/env/config runtime.

T15 chỉ có hai preset `base` và `base_svtr`; không dùng lại nhãn E2 cũ cho nghĩa khác để tránh nhầm thí nghiệm có LLM. Giữ originals, model/weights/prompt/config revisions, timing từng stage, raw/fixed/repair/errors và geometry để đánh giá CER/WER/Formula CER, bỏ sót region và latency về sau. Chưa cần chạy toàn benchmark; metric chất lượng cần ground truth. LoRA giữ cho benchmark riêng, không default. Thí nghiệm LLM, tỷ lệ correction sai và E4/strong VLM ngoài phạm vi branch này.

## Task và dependency

Giữ ID cũ để đối chiếu review. **17 task OCR đang hoạt động**: T01–T12, T15–T19. T13/T14 được hoãn sang branch LLM, không phải dependency hoặc điều kiện Done OCR.

```mermaid
flowchart TD
  T01[01 Branch từ nền đã commit] --> T02[02 Runtime/config đúng Hunyoan]
  T02 --> T03[03 Strict + guarded parser]
  T03 --> T04[04 Geometry/crop]
  T01 --> T05[05 MFR legacy tùy chọn]
  T05 --> T06[06 Construct giữ predictions]
  T04 --> T07[07 SVTR routing]
  T06 --> T08[08 Unified pipeline]
  T07 --> T08
  T08 --> T09[09 CLI/artifacts]
  T08 --> T10[10 Startup/health]
  T10 --> T11[11 Upload OCR]
  T09 --> T11
  T11 --> T12[12 Xử lý tuần tự]
  T09 --> T15[15 Base và Base+SVTR presets]
  T12 --> T16[16 Notebook triển khai]
  T16 --> T17[17 Smoke test Colab]
  T15 --> T17
  T15 --> T18[18 Tài liệu]
  T17 --> T18
  T18 --> T19[19 Regression/bàn giao]
```

Task chi tiết nằm duy nhất trong [todo.md](todo.md). Mỗi task S/M, tối đa khoảng 5 file; tách trước nếu lớn hơn. Checkpoint sau 01–02, 03–04, 05–06, 07–09, 10–12, 15–17 và cuối 19. Có thể làm 05–06 độc lập với 03–04 sau khi chốt contract; không yêu cầu nhiều agent.

## Kiểm chứng, rủi ro và Done

| Rủi ro | Kiểm chứng / xử lý |
| --- | --- |
| Quay lại cấu hình gây phân mảnh công thức | Golden config/prompt từ Hunyoan, exact pin/PIL/default attention, kiểm phân số/ma trận/hệ phương trình |
| Strict decode thành công nhưng đổi LaTeX | So raw math strings với decoded; guarded whitelist có expected độc lập, reject ambiguous |
| Repair regex sửa ngoài ý muốn | Chỉ text/math spans, lưu raw/fixed/events, test negative cases và flag repaired |
| Resize nhầm frame làm crop mất dấu | Giữ ảnh chất lượng cao, test EXIF/rotation/rounding/transform |
| Policy Construct mới phá artifact cũ | Policy explicit, schema/validator và regression cho cả legacy/new |
| Caller timeout rồi inference overlap | Lock/finally theo vòng đời công việc; blocking fake model chứng minh không overlap |
| Runtime GPU/Paddle không tương thích | Smoke trên baseline chính xác, ghi version/device/precision/peak VRAM; không tự đổi baseline |
| Source local chưa có trên remote | Selective commits đã có, checkout revision/Git bundle; không tự push |
| Lưu ảnh/token/output notebook | Ignore weights, dọn notebook outputs, workspace tạm, logs mặc định chỉ timing/status |

Mỗi task logic có test hành vi bằng mock trước sửa, focused tests sau mỗi slice. Giữ tests contracts/preprocessing/remote/recording/legacy Construct/MFR. Không có build command riêng hiện hành; dùng schema validator/import/CLI smoke/pytest. Không giảm schema hoặc xóa/skip test để đạt xanh.

Full suite: `OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q`. Contract: `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`. GPU smoke: ảnh tiếng Việt, formula-only, mixed, phân số/ma trận/hệ phương trình, ảnh lớn/EXIF; hai preset; health/auth/upload/load-once/tuần tự/crop mapping/cleanup, timing và peak VRAM. Thiếu GPU/Drive thì ghi test thật chưa chạy, không công bố deployment đã xác minh.

Done OCR: unified runner, Base/SVTR đúng vai trò, LaTeX/IDs/order giữ nguyên, default không MFR, Construct tương thích, CLI/FastAPI hoạt động, notebook triển khai mỏng, source không Colab dependency, hai benchmark presets, tests/docs/evidence. **Không phụ thuộc LLM hoặc cơ chế API nâng cao.** T19 báo đủ branch, kiến trúc trước/sau, files, contract, quyết định, test thật, CLI/API/Colab và hạn chế; chỉ commit file liên quan, không push/merge/xóa branch.

## Baseline trước triển khai

Đã chạy lại suite trên nền hiện có: **625 tests passed, 63 subtests passed, 45.51 giây**. Bản xuất riêng bằng `git archive` từ commit nền `fa720fb` cũng đạt **625 tests, 63 subtests, 34.86 giây**, không dựa vào source/fixtures untracked hoặc weights local. Canonical contract validator pass. Một mutation điều kiện bbox trong bản sao tạm bị suite adapter bắt (9 failed, 34 passed); source thật không bị sửa. Đã rà danh sách commit để loại secret/weights và dọn output notebook OCR; source notebook giữ nguyên, code cells kiểm syntax, chưa thực thi GPU. Đã kiểm 17 task có ba tiêu chí mỗi task, dependency đúng thứ tự, liên kết nội bộ và prompt khớp notebook. Đây là baseline trước refactor, không phải bằng chứng pipeline/server theo kế hoạch đã có. Chưa chạy HunyuanOCR model thật/GPU hoặc deploy Colab trong lượt này; SVTR CPU tensor parity đã được kiểm ở giai đoạn triển khai, xem evidence.

## Tiến độ triển khai cuối local

T01–T12, T15, T16, T18/T19 đã được kiểm và commit; full suite 704 tests + 63 subtests pass. Checkpoint A-GPU và T17 vẫn pending vì chưa có runtime Colab. Báo cáo cuối: [ocr_refactor_validation.md](../docs/ocr_refactor_validation.md). Không push/merge; LLM/RAG/grading/frontend không được triển khai.

## Sửa dependencies Colab sau lần chạy thực tế

Giữ nguyên requirements local. Colab dùng requirements-colab.txt độc lập và constraints sinh từ thư viện nền; dry-run và kiểm kế hoạch trước cài đặt. Không đổi Torch/Torchvision/NumPy/Requests/Pillow/OpenCV, không dùng --no-deps. Paddle CPU/GPU chọn riêng, kiểm Python/NumPy/CUDA thay vì mặc định tương thích 3.0.0. Adapter SVTR chỉ mở thiết bị/phiên bản runtime, giữ export/CTC/preprocessing/contract và chạy tensor parity trước server. T17/model thật giữ pending đến khi có evidence GPU.

## SVTR GPU worker V1 — spec đã duyệt 11/12/2026

Thực hiện theo `tasks/spec-svtr-gpu-worker.md` và bảy bổ sung của người dùng.
Dependency: G01 IPC/lifecycle → G02 adapter/config → G03 isolated installer và
library/kernel smoke → G04 benchmark → G05 notebook riêng/docs → G06 regression.
G01–G03 là checkpoint isolation; G04–G06 là checkpoint integration/evidence.
Giữ notebook cũ ở trạng thái trước lượt implementation; không đổi foundation,
Hunyuan hoặc contract. Worker chỉ nhận bytes đã kiểm, dùng socket local riêng,
JSON framing bounded, deadline và cleanup. Smoke/benchmark cần GPU thật sẽ pending.
