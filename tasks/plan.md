# Kế hoạch refactor OCR Pipeline và triển khai Colab

Ngày cập nhật: 13/12/2026. Trạng thái: **kiến trúc/phạm vi đã được chấp thuận; đang triển khai tuần tự**.
Nguồn yêu cầu: bản “Refactor OCR Pipeline & Colab Deployment” đính kèm và review mới nhất của người dùng. Checklist: [todo.md](todo.md). Notebook chuẩn: [Hunyoan.ipynb](../notebooks/Hunyoan.ipynb).


Phạm vi V1 trong phần nền bên dưới là lịch sử; addendum ngày 13/12 về normalizer/capture/supervisor thay thế các giới hạn timeout và degraded-health cũ.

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

**Cập nhật thiết kế 13/12/2026:** phần dưới ghi baseline T03 đã triển khai.
Yêu cầu mới của người dùng thay chính sách whitelist bằng chuẩn hóa theo ngữ cảnh;
thiết kế đề xuất và task N01–N06 ở [phần bổ sung](#bổ-sung-chuẩn-hóa-jsonlatex-không-phụ-thuộc-tên-lệnh--13122026).
Các mục khác và checkpoint GPU chưa hoàn tất giữ nguyên.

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

## Bổ sung: chuẩn hóa JSON/LaTeX không phụ thuộc tên lệnh — 13/12/2026

**Trạng thái: N01–N06 đã triển khai và kiểm chứng local; GPU Colab pending.** Đây là mở rộng T03,
không thay kế hoạch DeepSeek hoặc đánh dấu xong các task GPU còn pending.
Nguồn yêu cầu: người dùng muốn chuẩn hóa sau generation theo vùng LaTeX và cấu
trúc backslash; tên lệnh mới không được làm pipeline dừng hoặc cần cập nhật code.
Checklist triển khai duy nhất: [N01–N06 trong todo.md](todo.md#n01--chuẩn-hóa-dollar-math-không-kiểm-tra-tên-lệnh).

### Kết quả cần đạt và ranh giới

```text
Hunyuan generate (prompt/model giữ nguyên)
  → quét cấu trúc JSON thô và xác định row.text
  → xác định vùng math, lập các chỉnh sửa escape cục bộ
  → guarded: áp dụng / strict: từ chối nếu cần chỉnh sửa
  → loads_json + schema/geometry/generation validation hiện có
  → classification → SVTR → Document Construct
```

- Bỏ `COMMANDS` và mọi nhánh quyết định sửa/từ chối dựa trên danh sách tên lệnh.
  `\geqslant`, `\operatorname`, `\underbrace`, `\myFutureMacro` và tên tự sinh
  đều xử lý theo cùng một quy tắc ký tự; không kiểm lệnh có tồn tại trong TeX.
- Chỉ chỉnh các byte/ký tự escape trong giá trị `text` của object vùng ở mảng
  đầu ra. Không sửa khóa, bbox, thứ tự, chữ/số/ký hiệu, khoảng trắng hoặc công thức.
  Không gọi LLM thứ hai, sửa prompt, đổi precision/weights hoặc retry generation.
- Giữ API `parse_model_output(raw, mode=..., generation=...)`, hai mode hiện có,
  default thư viện `strict`, notebook GPU dùng `guarded` như hiện tại. Strict vẫn
  chặn output cần repair nhưng cũng không phụ thuộc vào tên lệnh.
- Lệnh chưa biết trong math có ranh giới rõ không phải lỗi. JSON thiếu cấu trúc,
  math delimiter chưa đóng/mismatched, truncation, bbox/schema sai hoặc backslash
  không xác định được cách mã hóa vẫn là lỗi; không trả document rỗng giả thành công.

### Thiết kế bộ quét và vùng được sửa

Dùng một bộ quét ký tự có trạng thái trong module nhỏ
`src/hunyuan_ocr/normalization.py`, được parser gọi trước `loads_json`.
Không dùng regex thay toàn bộ backslash hoặc regex tìm mọi substring `"text"`.

1. Quét chuỗi JSON bằng parity của dãy backslash để xác định quote mở/đóng, giữ
   span nguồn. Theo dõi array/object/key/value đủ để chỉ chọn `text` của từng row;
   chuỗi chứa chữ `"text"` và object lồng có key cùng tên không là mục tiêu sửa.
   Keys được decode bằng JSON chuẩn; không sửa key hoặc tự đoán quote bị thiếu.
2. Trong mỗi text, nhận diện `$…$`, `$$…$$`, `\(…\)`, `\[…\]`, literal dollar
   được escape và các cặp backslash. Dùng biểu diễn tạm có thông tin nguồn để
   phân biệt backslash LaTeX raw, backslash đã encode JSON và Unicode escape.
   Không decode mất raw `\frac` thành form-feed trước khi quyết định sửa.
3. Delimiter có backslash nhận cả cách encode JSON đúng và raw singleton khi
   có cặp mở/đóng chắc chắn. Giữ mapping vị trí về raw để chỉ sửa delimiter và
   escape trong vùng đó; không sửa nhầm raw `\[` thành cú pháp array bên ngoài string.
4. Tạo các edit theo vị trí raw, áp dụng một lần, rồi chạy lại JSON reader chặt
   chẽ hiện có. Bộ quét không thay vai trò của JSON decoder/schema validator.

Quy tắc delimiter phải tương thích `src/line_classification/rules.py` sau decode.
Không dùng trực tiếp tokenizer trên decoded text cho raw JSON nếu làm mất lớp
escaping. Không phân tích macro expansion, catcode hoặc tính đúng toán học.

### Quy tắc escape đề xuất

Trong bảng, các chuỗi là **ký tự trong output JSON thô**, không phải Python literals.

| Tình huống | Xử lý |
| --- | --- |
| Ngoài math, JSON escape hợp lệ như `\n`, `\t`, `\"`, `\uXXXX` | Giữ nguyên; không đoán đây là LaTeX ngoài delimiter. Escape JSON sai vẫn bị decoder từ chối. |
| Trong math, singleton `\` mở một control word bất kỳ, như `\frac`, `\newMacro`, `\underbrace` | Thêm một backslash tại vị trí đó, không tra tên; các escape JSON có policy riêng ở những hàng dưới được ưu tiên trước. Đọc toàn token trước khi quyết định, tránh coi `\nabla` là newline cộng `abla`. |
| Trong math, singleton trước control symbol không phải JSON escape, như `\%`, `\_`, `\{`, `\}`, `\,`, `\;`, `\!`, `\ ` | Encode backslash thành một cặp; không diễn giải ý nghĩa ký hiệu. |
| Run backslash chẵn đã encode đúng JSON | Giữ nguyên byte-for-byte; 2 backslash raw decode thành 1, 4 decode thành 2. Không nhân đôi lại. |
| `\"`, `\/` và Unicode escape `\uXXXX` hợp lệ, kể cả trong math | Ưu tiên cách hiểu JSON chuẩn và giữ nguyên. Surrogate/Unicode không hợp lệ vẫn bị validator từ chối. |
| `\n`, `\r`, `\t` đứng riêng trong math | Giữ nghĩa whitespace JSON; cho phép HT/LF/CR đã encode trong math nhiều dòng. Muốn biểu diễn macro cùng ký tự phải encode backslash đúng từ nguồn. |
| `\b`, `\f` đứng riêng trong math | Không đoán đây là macro hay control character; báo mơ hồ, giữ raw. Khác `\beta`, `\frac` là control word dài được sửa theo cấu trúc. |
| Run lẻ từ 3 backslash trước control word/symbol | Báo mơ hồ: không biết đang trộn lớp JSON và LaTeX; không tự đổi thành 4 hay 6. Escape quote/slash JSON đúng vẫn được xử lý theo quy tắc JSON riêng. |
| Singleton cuối string, delimiter hỏng hoặc output cắt | Lỗi rõ; không chèn quote/delimiter/row hoặc tự hoàn tất tài liệu. |

`\uXXXX`, `\n` và `\"` có thể trùng cách viết một ý định LaTeX. Không thể suy ra
ý định duy nhất từ chính những byte đó. Quy tắc JSON ưu tiên ở trên là **policy
của dự án**, không phải khả năng tự nhận biết ý định model. Chỉ các control word
dài hơn phần escape JSON, như `\text`, `\nu`, `\rho`, được nhận diện trước khi
decode control escape. Với `\u` cộng bốn hex hợp lệ, giữ nghĩa Unicode JSON kể
cả khi có thể trùng một tên macro; không hứa phục hồi mọi output mơ hồ.

Phân biệt escape JSON dựa trên [RFC 8259, mục 7](https://www.rfc-editor.org/rfc/rfc8259#section-7).
Chuẩn JSON định nghĩa escape quote, backslash, slash, control và Unicode; ưu tiên
LaTeX trong vùng math bị thiếu escape là chính sách bổ sung của normalizer.

### Bất biến và provenance

- JSON đã encode đúng cho nội dung math phải không đổi; không lấy việc
  `json.loads(raw)` thành công làm đủ bằng chứng vì raw `\frac` có thể decode sai.
- `normalize(normalize(raw)) == normalize(raw)`; sửa lại không phát sinh thêm
  backslash. Mỗi ký tự không thuộc edit giữ đúng giá trị và vị trí tương đối.
- Giữ `raw_output` nguyên bản, `fixed_output`, `repair_events`, `parser_mode` và
  generation metadata. Event tiếp tục có `offset`/`code`/`command`; tên command
  chỉ dùng chẩn đoán, không phải điều kiện cho phép. Có thể thêm thông tin span
  nếu schema hiện hành cho phép; không bắt buộc đổi public response schema.
- Offset là chỉ số ký tự trên raw string gốc, kể cả khi có khoảng trắng đầu hoặc
  code fence; thêm test Unicode để không nhầm với byte offset. Error không log
  toàn text bài thi, công thức hoặc secrets; raw ở artifact/response theo policy cũ.
- Cho phép HT/LF/CR JSON hợp lệ trong math nhiều dòng; các control không phù hợp,
  Unicode lỗi, duplicate keys, NaN/Inf, bbox lỗi và truncated vẫn phải bị bắt.

### Task, checkpoint và phạm vi

N01 → N02 → N03 → N04 → N05 → N06; xử lý tuần tự vì cùng parser và contract.

- N01: scanner cho row.text và dollar-math, bỏ whitelist, test tên mới/không sửa ngoài vùng.
- N02: đủ bốn delimiter, parity/Unicode/JSON escape và các ca mơ hồ theo bảng.
- **Checkpoint A:** corpus golden, strict/guarded và tính idempotent đạt; review policy trước tích hợp.
- N03: smoke/runtime/artifact giữ provenance và không mất vùng/reading order.
- N04: corpus sinh có seed, lỗi cấu trúc và input dài; kiểm invariants, không benchmark GPU.
- **Checkpoint B:** đường generation giả lập → normalization → Construct đạt, negative guards còn tác dụng.
- N05: đồng bộ notebook/docs, giữ smoke gates và hướng dẫn chạy lại đúng cell.
- N06: full suite/contract/review và bằng chứng Colab thực nếu có runtime.
- **Checkpoint cuối:** local checks đạt; báo rõ GPU pending nếu chưa chạy, không coi fake output là inference thật.

Mỗi task viết failing test trước sửa và kết thúc focused tests xanh; không có task
chỉ để lại suite đỏ. Test cũ từ chối `\unknown`/`\geqslantExtra` trong math kín phải
được đổi thành positive cases theo yêu cầu mới, kèm negative cases cho delimiter,
JSON và backslash thực sự mơ hồ; không xóa/skip tests để bỏ kiểm tra an toàn.

### Rủi ro, kiểm chứng và quyết định cần review

| Rủi ro | Cách kiểm chứng/giới hạn |
| --- | --- |
| Nhầm `\nabla` với JSON newline hoặc `\underbrace` với Unicode | Golden literal độc lập, kiểm toàn control word trước khi decode; Unicode escape đầy đủ có policy ưu tiên riêng. |
| Làm hỏng quote hoặc sửa key/bbox/nested text | Quét cấu trúc string và object; fixture adversarial so nguyên các span ngoài vùng sửa. |
| Linebreak LaTeX bị double escape | Test raw runs 1–8, quote/slash, matrix đã encode; run chẵn giữ nguyên, run lẻ mơ hồ bị từ chối. |
| Mở rộng delimiter làm khác classifier | Dùng cùng corpus bốn delimiter sau decode; không đổi classifier hay SVTR routing. |
| Quét lặp/backtracking trên string dài | Số lượt quét hữu hạn, con trỏ tăng đơn điệu và O(n) thời gian/bộ nhớ; input dài trong giới hạn hiện có, không thêm ngưỡng thời gian flaky. |
| Bài thi/secret lọt vào fixture | Chỉ commit ví dụ tổng hợp tối giản; log đính kèm chỉ replay tại local, không đưa vào Git. |

Review trước implementation: policy ưu tiên JSON cho `\n`/`\uXXXX`/quote, từ chối
run lẻ mơ hồ và hỗ trợ cả bốn delimiter. Đây là giới hạn về encoding, không tái
lập whitelist lệnh. Không có câu hỏi về provider/model hoặc API mới cần bổ sung.

Lệnh kiểm chứng dự kiến: focused tests theo từng task; cuối chạy
`.venv/bin/python -m pytest tests/ -q`,
`.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`,
`git diff --check`. Không cần đổi dependency hoặc cài GPU để kiểm logic chuẩn hóa.
Thiết kế được người dùng yêu cầu thực hiện; source, tests và docs đã cập nhật. Evidence local ở docs/ocr_refactor_validation.md; không coi local fake tests là GPU verification.

## Bổ sung: giữ tiến độ và phục hồi pipeline OCR — 13/12/2026

**Trạng thái: R01–R10 đã triển khai và kiểm chứng local; GPU Colab pending.** Mở rộng cùng kế hoạch OCR theo
rà soát mới của người dùng. Giữ N01–N06 cho normalizer, không tạo bản sao task.
Checklist và tiêu chí từng slice: [todo.md](todo.md).

### Mục tiêu có thể kiểm chứng

Một ảnh lỗi không làm mất JSON của ảnh trước hoặc ngăn xử lý ảnh sau khi server
còn phục vụ được. Mỗi ảnh đã khai báo phải có trạng thái; không bỏ ảnh rồi báo
toàn bài thành công. Lỗi chung như sai key, hết dung lượng hoặc GPU không thể
phục hồi được phép tạm dừng, nhưng phải giữ tiến độ và chỉ rõ cách resume.
Không hứa mọi ảnh đều OCR thành công hoặc có thể tiếp tục khi runtime Colab đã bị xóa.

### Căn cứ rà soát hiện tại

| Vấn đề đã kiểm | Quyết định xử lý |
| --- | --- |
| Ảnh 2 trả 502 → capture xóa JSON ảnh 1, không gửi ảnh 3 | Lưu tiến độ sau từng ảnh, giữ mọi thành công, tiếp tục ảnh sau với lỗi cục bộ. |
| Guarded còn whitelist, `operatorname`/`underbrace`/tên mới vẫn lỗi | Thực hiện N01–N06, không mở thêm danh sách tên lệnh. |
| Một bbox sai hoặc output Hunyuan hỏng khiến cả ảnh fail | Giữ validation của ảnh; ghi failure/raw có giới hạn và xử lý ảnh khác. Không tự bỏ region rồi coi ảnh đầy đủ. |
| Notebook chặn mixed/formula hoặc SVTR lỗi dù đã có Hunyuan | Tách kiểm coverage smoke với kết quả OCR; cảnh báo ở POST demo, giữ smoke gate model thật. |
| Timeout client không hủy job; lock giữ đến khi inference kết thúc | HTTP chờ hữu hạn và không retry mù; thêm process riêng có deadline để có thể kết thúc job treo. |
| Worker SVTR đóng nhưng health vẫn báo ready | Readiness theo lifecycle thực, Hunyuan tiếp tục kèm cảnh báo, phục hồi SVTR có giới hạn. |

Evidence audit: 87 focused tests pass và các ca tái hiện tổng hợp xác nhận các
hành vi trên. Đây không phải xác nhận GPU/Colab thật hoặc normalizer mới đã có.

### Contract lưu tiến độ và resume

Tạo `exam-progress.json` riêng, schema version 1. Không sửa schema
`exam-input.json`/Document Construct/corrected.json để chứa thiếu trang.

```text
exam-output/
  .capture-owner.json      # nhận diện run được phép cập nhật
  exam-progress.json       # inventory đủ mọi ảnh, trạng thái và attempts
  ocr/page-0001.json       # response OCR nguyên bản đã validate, ghi bất biến
  errors/image-0002/...    # lỗi và raw response có giới hạn, không có headers/key
  exam-input.json         # CHỈ tạo khi toàn bộ ảnh đều có OCR hợp lệ, đầy đủ
```

Progress có `document_id`, `run_id`, thứ tự ảnh, basename, SHA-256 bytes ảnh,
trạng thái, attempts và tham chiếu file/hash tương đối. Không lưu image bytes,
token hoặc URL chứa credential. Ghi file response atomically trước, rồi cập nhật
progress atomically; nếu process chết giữa hai bước, resume kiểm file/hash/schema
và nhận lại thành công đã ghi, không gọi OCR lại chỉ vì progress chưa cập nhật.

Trạng thái từng ảnh: `pending`, `running`, `succeeded`, `failed`,
`unknown_outcome`, `blocked`. Trạng thái run: `complete`, `partial`, `blocked`.
`review_required` của Document Construct hợp lệ vẫn là ảnh `succeeded`, giữ cảnh báo.

Resume phải opt-in trên thư mục có marker/schema hợp lệ; kiểm `document_id`, toàn
bộ thứ tự ảnh và hash trước bất kỳ request nào. Không ghi đè response thành công,
không tự dùng thư mục khác hoặc sửa ảnh/tên/thứ tự rồi trộn vào run cũ. Lưu model/
config fingerprint từ response; mismatch khi resume phải được giải thích và
tách run, không giả định mọi revision/config giống nhau. Khóa độc quyền run trên
Colab/Linux; process chết phải nhả lock, không tự xóa thư mục người khác.

API helper đề xuất: `capture_exam_run(...)` trả report tường minh gồm status,
progress path, optional exam-input path, counts và các chỉ số ảnh lỗi. Giữ
`capture_exam(...) -> Path` làm wrapper cho caller cũ: chỉ trả Path khi complete,
nếu chưa complete thì báo lỗi có progress reference, **không rollback kết quả**.
Notebook GPU dùng report mới, xuất ZIP cả khi partial/blocked. Khi partial, ZIP
có progress/results/errors nhưng không có manifest giả đủ bài. DeepSeek/export
hiện tại chỉ chạy sau khi complete; không tự renumber hoặc âm thầm xuất Markdown thiếu trang.

### Chính sách lỗi và retry

| Sự kiện | Hành động của capture |
| --- | --- |
| Ảnh hỏng/quá giới hạn, MIME sai; HTTP 400/413/415 | Ghi lỗi ảnh, không retry tự động, tiếp tục ảnh sau. Thực hiện preflight metadata/bytes trước inference để giảm công việc mất thời gian. |
| HTTP 500/502; JSON/schema/bbox/truncation không dùng được | Lưu lỗi/raw response bounded, giữ ảnh failed, tiếp tục ảnh sau khi server có thể nhận request. Không salvage region hoặc tự tăng token/đổi prompt. |
| SVTR lỗi nhưng Document Construct hợp lệ, HTTP 200/review_required | Lưu thành công có warning; không dừng capture vì countercheck thiếu. |
| HTTP 401/403 hoặc config nguồn không hợp lệ | Block run, giữ tiến độ; không gửi tiếp toàn bộ ảnh với key sai. |
| HTTP 429 hoặc 503 xác nhận request chưa được nhận chạy | Chờ có giới hạn/backoff 2 giây, dùng health lifecycle; chỉ retry request chưa được nhận. Hết budget thì block các ảnh chưa chạy, không vòng lặp vô hạn. |
| Read timeout/reset/mất kết nối hoặc client dừng sau khi đã gửi | Ghi unknown_outcome; không tự gửi lại ảnh đó. Chờ busy/recovery kết thúc rồi mới xử lý ảnh khác; nếu không xác minh được trạng thái thì pause run. |
| HTTP 504 do supervisor đã kết thúc job và xác nhận cleanup | Ghi failed, chờ server phục hồi rồi tiếp tục ảnh sau; lần chạy lại ảnh lỗi phải là thao tác resume có chủ đích. |
| Hết disk/quyền ghi/atomic write thất bại | Dừng có báo lỗi lưu trữ, không gửi thêm inference khi không thể lưu kết quả; giữ các file đã commit thành công. |

Khởi chạy lại `running` sau crash capture được coi là `unknown_outcome`, không
tự đổi thành pending rồi POST lần hai. Resume ảnh failed/unknown là hành động
explicit của người dùng và phải xác nhận server idle; không tuyên bố exactly-once
khi response bị mất. V1 không thêm job queue, endpoint job/idempotency hoặc cache
JSON phía server; muốn đảm bảo exactly-once qua đứt mạng phải thiết kế riêng.

### Worker SVTR và readiness

- Lỗi inference một region giữ Hunyuan và warning như hiện tại. Worker đã chết/
  đóng thì không gọi IPC tốn thời gian cho mọi region còn lại; trạng thái unavailable
  phải thể hiện trong diagnostics/model metadata, không tự báo SVTR thành công.
- Một lần phục hồi SVTR cùng interpreter/device/weights tại ranh giới ảnh khi
  chưa có job khác. Budget tối đa 1 lần trong vòng đời pipeline; không restart
  trên từng dòng hoặc retry lại Hunyuan. Phục hồi thất bại thì tiếp tục chế độ
  Hunyuan có cảnh báo cho các ảnh còn lại, không fallback CPU hoặc đổi model.
- Startup vẫn fail nếu cấu hình/model/smoke bắt buộc không đạt. Giữ contract cũ
  `/health.status`: `ready`/HTTP 200 khi Hunyuan còn phục vụ được, `not_ready`/
  HTTP 503 khi recovering/unavailable. Bổ sung `activity` (`idle`, `busy`,
  `recovering`, `unavailable`), `degraded` boolean và reason code; readiness
  Hunyuan/SVTR lấy từ lifecycle thực. SVTR down nhưng Hunyuan còn phục vụ trả
  `status=ready`, `degraded=true`, `readiness.svtr=false`; HTTP 200 không tự có
  nghĩa GPU đang idle. Health không gọi inference để thử sức khỏe GPU.

### Deadline có thể thực thi và vòng đời process

Chỉ bọc threadpool bằng timeout không kết thúc model đang treo. Đề xuất API parent
giữ HTTP/auth/lock và giám sát **một process OCR riêng**, process đó load Hunyuan
và SVTR như hiện tại rồi dùng lại giữa các ảnh. Python API/CLI in-process giữ nguyên.

```mermaid
flowchart LR
  C[Capture notebook + progress] --> A[FastAPI parent: auth, validate, lock, deadline]
  A --> P[OCR process: preprocessing, Hunyuan, Construct]
  P --> S[SVTR worker hiện có]
  P --> A
  A --> C
```

- Dùng JSON frame có phiên bản/ID, size limit và socket local riêng; tái dùng codec
  frame hiện có qua module chung, không pickle hoặc service công khai mới. Parent
  không load Torch/Paddle/models; truyền bytes đã validate, không kế thừa secrets
  HTTP/tunnel vào child. Một parent, một OCR process, một job, không concurrency GPU mới.
- Budget đề xuất, cấu hình rõ và validate positive finite: startup/recovery 360 s,
  toàn job 480 s, terminate/kill/reap 5 s, client read 600 s, busy/recovery wait
  tổng tối đa 600 s cho mỗi ảnh, không reset sau từng lần poll/retry. Đây là budget vận hành, không là số đo latency hay đảm bảo
  mọi bài dài đều hoàn thành. Deadline tính bằng monotonic, không reset sau mỗi chunk.
- Khi deadline/crash/OOM cần phục hồi: stop accepting mới, đánh dấu recovering,
  terminate/kill/reap OCR process **và SVTR descendant thuộc run**; xác nhận đã
  thoát trước khi nhả GPU slot hoặc spawn model mới. Không chỉ cancel Future,
  nhả lock hoặc kill mọi process nvidia-smi. Xác minh PID/start time/process ownership.
- Mỗi job có workspace cha do supervisor tạo dưới root tạm allowlist, với ownership
  marker; child dùng workspace đó cho temp artifacts nhưng public response vẫn
  `ephemeral=true`. Sau forced kill, parent chỉ dọn workspace job đã xác minh
  ownership, nằm dưới root và không phải root. Không xóa path lấy từ arbitrary response.
- Toàn OCR process tự reload tối đa 1 lần trong vòng đời API parent. Nếu không
  xác nhận process cũ đã thoát/tài nguyên được giải phóng, hoặc recovery tiếp tục
  fail: unavailable, giữ capture progress; không spawn chồng model để cố tiếp tục.
  Không retry lại ảnh timeout trong server. Budget SVTR và toàn process đều hữu hạn.
- Parent health vẫn trả lời khi child treo, báo busy/recovering thật. `/ocr` thành
  công vẫn trả Document Construct cũ; lỗi mới 504/503 dùng error envelope hiện có.
  Không lưu ảnh hay response JSON lâu dài trên server để hỗ trợ reconnect trong V1.

Phần supervisor/deadline/restart **mở rộng non-goals V1 cũ**, được triển khai theo yêu cầu thực hiện plan của người dùng; addendum ghi trong spec worker. Checkpoint lifecycle đã review bằng fault tests trước khi tích hợp API. GPU kernel/driver lỗi nặng có thể cần tạo runtime mới; kế hoạch
giữ kết quả và cho resume, không hứa tự chữa được thiết bị không còn hoạt động.

### Thứ tự triển khai và checkpoint

R01 → R02 → N01–N04 → R03 → R04 → R05 → R06 → R07 → N05 → R08 → R09 → N06/R10.
N01–N06 vẫn là task chuẩn hóa đã có; N05 chỉ parser-specific docs/smoke, R08 chỉ
workflow capture/resume và xử lý warning. N06/R10 dùng chung một full-suite run
khi cùng revision, không chạy lặp chỉ để tăng số kiểm chứng.

| Checkpoint | Kết quả phải có |
| --- | --- |
| A: R01–R02 | Ảnh 2 lỗi, ảnh 1/3 còn nguyên; restart capture không OCR lại ảnh thành công. |
| B: R03–R04 | HTTP errors có policy hữu hạn; SVTR chết không làm mất Hunyuan hoặc health báo sai. |
| C: R05–R06 | Real child process hang/crash được cleanup, không overlap; review thay đổi vòng đời GPU. |
| D: R07–R08 | API/notebook xuất partial ZIP, chờ phục hồi đúng và resume trên cùng output được. |
| Cuối: R09–R10 + N06 | Full fault matrix/contract/docs đạt; Colab thật được ghi riêng hoặc pending. |

### Kiểm chứng và giới hạn bàn giao

Fault matrix tối thiểu: ảnh 1 thành công/ảnh 2 lỗi/ảnh 3 thành công; parser command
mới; invalid bbox/truncated/JSON; mixed/formula-only; SVTR region failure/worker
crash; 401/429/503/504; client read timeout; kill capture trước/sau ghi JSON; hash/
order/config mismatch khi resume; disk/permission; model child hang và restart
fail; unknown outcomes không bị tự gửi lại. Dùng real subprocess cho lifecycle,
fake model cho determinism; không lấy fake tests làm evidence CUDA.

Unit/integration dùng pytest hiện có, schema check qua tests, contract CLI và
`git diff --check`. Expected độc lập, không xóa/skip kiểm tra để đạt xanh. Các test
rollback/xóa kết quả cũ được thay thành kiểm preservation theo yêu cầu mới, vẫn
chặn manifest hoàn chỉnh giả hoặc sửa thư mục không sở hữu.

Đã triển khai parser/capture/API/notebook và supervisor, hoàn tất kiểm chứng local: 1.137 tests + 65 subtests; contract CLI và diff checks đạt. Ba mutation có chủ đích đều bị tests bắt và source đã khôi phục. Các checkpoint Colab/GPU cũ giữ pending. Nhật ký/evidence tại docs/ocr_refactor_validation.md.

## Kế hoạch hoàn thành local → Colab → document.md — 14/12/2026

Trạng thái: **đã lập kế hoạch, chưa triển khai E01–E08**. Đây là phần tiếp nối
cùng pipeline; giữ nguyên lịch sử và các mục GPU chưa hoàn tất phía trên.
Task chi tiết nằm trong [todo.md](todo.md#e01--chốt-source-có-thể-đưa-lên-colab).
Kế thừa [kế hoạch correction](plan-deepseek-document.md) và
[contract correction/export](../docs/deepseek_document.md).

### Đích đến và giả định

Người dùng giữ ảnh trên máy local, bật Colab bằng notebook Run all, sau đó chạy
một lệnh local cho một đề nhiều ảnh. Local gửi lần lượt ảnh tới OCR API Colab,
lưu JSON từng ảnh và tiến độ ngay trên máy; khi đủ ảnh mới gọi DeepSeek ở local
và xuất **một `document.md` cho toàn đề**. Thứ tự ảnh phải khai báo rõ.
Preprocessing nằm trong OCRPipeline trên server; client gửi ảnh gốc, tránh xử lý
hai lần hoặc dùng client OCR legacy với response schema khác.

Giả định dùng Hunyuan Base + SVTR GPU worker hiện có. Bản `base` chỉ là preset
đối chiếu/chẩn đoán được chọn tường minh; không tự chuyển CPU hoặc tắt SVTR để
đánh dấu luồng mục tiêu thành công. Giữ baseline model/prompt/parser/dependencies.
Không thêm huấn luyện, MFR mặc định, frontend, RAG, grading hay phục dựng hình/bảng.

### Hiện trạng đã đọc từ checkout

| Thành phần | Có sẵn | Phần cần hoàn tất |
| --- | --- | --- |
| Source | Branch `feature/llm-correction-local`, HEAD lúc lập kế hoạch `36469df` | Chốt revision dùng thật; không coi notebook untracked đã có trên remote |
| Colab Run all | `notebooks/ocr_colab_svtr_gpu_run_all.ipynb`, tests tương ứng, ví dụ gửi một ảnh local | Đưa đúng source lên Colab và kiểm GPU/tunnel thật |
| Capture nhiều ảnh | `capture_exam_run()`, progress/hash/ownership, manifest complete, resume | CLI nhận ảnh local theo thứ tự, tái dùng helper |
| Correction | `src.llm_correction`, guard công thức/số, JSON nhiều trang | Nối vào runner, kiểm API thật và edits |
| Markdown | `src.document_export`, renderer offline, no-overwrite | Nối vào runner và kiểm file cuối với ảnh thật |
| Evidence | Báo cáo local/mock đã có | GPU Colab, local→ngrok và DeepSeek thật vẫn pending theo tài liệu repo |

Working tree có thay đổi README/docs/notebook và file mới; có cả việc xóa
`ke_hoach.pdf` ngoài phạm vi. E01 phải phân loại và bảo toàn chúng. Không tự
push/merge. Các số test cũ là evidence lịch sử, chưa chạy lại trong bước lập kế hoạch.

### Luồng và trách nhiệm

```text
LOCAL                                  COLAB
Ảnh + thứ tự trang
  → local runner ─── HTTPS /ocr ──────→ OCRPipeline
                 ← Document JSON ──── preprocessing → Hunyuan → SVTR → Construct
  → ocr/page-NNNN.json + exam-progress.json
  → đủ ảnh: exam-input.json
  → DeepSeek correction (key ở local)
  → corrected.json
  → renderer offline
  → document.md + run-summary.json
```

Tái dùng Python APIs `capture_exam_run()`, `run_correction()` và
`export_document()`. Module dự kiến `src/exam_pipeline/` chỉ điều phối;
không sao chép parser, HTTP retry, guard hoặc renderer. OCR key/ngrok secret
phục vụ Colab; DeepSeek key chỉ cần ở local. URL `.env` hiện có kết thúc bằng
`/ocr`, trong khi capture helper nhận origin: runner phải kiểm và chuyển đổi
tường minh, không nối thành `/ocr/ocr`.

Lệnh đích **dự kiến, chưa có trong source**:

```bash
.venv/bin/python -m src.exam_pipeline \
  --images data/de-001/trang-01.png data/de-001/trang-02.jpg \
  --document-id de-001 --output-dir outputs/de-001
```

Thứ tự đối số là thứ tự trang; từ chối ảnh/basename trùng, file thiếu hoặc đầu
vào vượt giới hạn trước request. Local dùng dependencies nhẹ hiện có, không tải
Torch/Paddle/weights. Giữ hai CLI correction/export độc lập cho xử lý thủ công.

Artifacts của run:

```text
outputs/de-001/
  .capture-owner.json, .capture.lock    # ownership/lock hiện có
  exam-progress.json                  # inventory OCR có hash
  ocr/page-0001.json, page-0002.json    # nguyên response bytes
  errors/                            # khi có lỗi
  exam-input.json                    # chỉ khi OCR complete
  corrected.json                     # giữ original/content/warnings
  document.md                        # một file cho cả đề
  run-summary.json                    # trạng thái, đường dẫn, provenance; không key
```

`run-summary.json` là báo cáo điều phối, không thay contract OCR hoặc corrected
document. Không tự gán human-verified. Exit runner dự kiến: **0** hoàn tất không
warning; **2** đã xuất Markdown cần review; **1** lỗi hoặc OCR chưa đủ ảnh, vẫn
giữ progress/JSON. Chỉ exit 2 của stage đã xuất artifact hợp lệ mới được tiếp tục;
không ghép các CLI bằng `&&` và làm mất bước export khi có warning.

### Task và dependency

| Task | Kết quả | Phụ thuộc | Cỡ dự kiến |
| --- | --- | --- | --- |
| E01 | Revision/bundle local–Colab tái lập được | Không | S, 2–3 file |
| E02 | Colab sạch → GPU smoke → API READY → một request local thật | E01 | S, 1–2 file evidence |
| E03 | Một lệnh capture ảnh local theo thứ tự, lưu progress | E01 | M, 3–4 file |
| E04 | Capture complete → correction → một document.md | E03 | M, 3–4 file |
| E05 | Resume an toàn ở ranh giới OCR/correction/export | E04 | M, 3–4 file |
| E06 | Integration/fault tests và regression local | E05 | M, 2–3 file |
| E07 | Chạy một đề thật local → Colab → DeepSeek → Markdown | E02, E06 | S, 1–2 file evidence |
| E08 | Runbook cuối và đối chiếu điều kiện hoàn thành | E07 | M, 4 file |

Thứ tự ưu tiên: **E01 → E02 → E03 → E04 → E05 → E06 → E07 → E08**.
Kiểm GPU sớm để phát hiện lỗi runtime trước khi hoàn thiện runner. Nếu chưa có
runtime, có thể tiếp tục E03–E06 offline; E02/E07 và kết luận end-to-end vẫn
pending. Không cần nhiều agent. Checkpoint sau E01–E02, E03–E04, E05–E06 và E07–E08.

### Phục hồi và rủi ro

| Rủi ro | Cách xử lý trong kế hoạch |
| --- | --- |
| Notebook mới chỉ ở local; clone nhận code cũ | E01 ghi commit/hash; commit chọn lọc khi triển khai, chuyển bằng Git bundle hoặc remote đã được công bố |
| Dependency/CUDA/VRAM không tương thích | E02 kiểm installer/kernel/parity/model smoke thật; lưu report, giữ gate, không hạ checks |
| Tunnel đổi URL hoặc OCR bị ngắt giữa đề | Cập nhật endpoint; dùng progress/hash và resume hiện có; không gửi lại succeeded |
| Timeout không biết server đã xử lý chưa | Giữ unknown_outcome; chỉ retry failed/unknown bằng lựa chọn tường minh và health idle |
| Correction lỗi hoặc bị ngắt sau khi API đã nhận | Không gọi lại âm thầm; giữ OCR; yêu cầu `--retry-correction` khi resume cần gọi lại; không hứa exactly-once |
| Chạy lại tạo duplicate hoặc ghi đè file | Output mới mặc định; resume kiểm ownership, input/hash và lineage của corrected/Markdown; runner lock tránh hai process cùng gọi correction |
| Formula/số bị đổi hoặc câu bị thiếu/trùng | Guard/renderer hiện có + integration expected độc lập + kiểm tay từng trang/edits ở E07 |
| Mất nội dung hình/bảng từ OCR | Ghi giới hạn trong bàn giao; hoàn thành đường xử lý không đồng nghĩa tái tạo toàn bố cục |

### Điều kiện hoàn thành

- Một đề tối thiểu hai ảnh thật trên local tạo đúng một `document.md`, đủ trang,
  đúng thứ tự; JSON nguồn giữ nguyên và có thể tra lại từng dòng.
- Đúng revision trên Colab, Hunyuan + SVTR GPU smoke/parity đạt, public API nhận
  request từ local thật; model/device/precision/config và thời gian có evidence.
- DeepSeek thật có ít nhất một batch được chấp nhận; xem mọi edit; fallback/API
  lỗi được báo, không lấy file fallback toàn bộ làm bằng chứng API thành công.
- Số/công thức/ký hiệu giữ nguyên so với OCR source; Markdown mở được bằng viewer
  hỗ trợ math. Đối chiếu với ảnh để ghi lỗi OCR còn tồn tại, không sửa ngầm số/toán.
- Resume không OCR lại ảnh thành công, không tự lặp correction có phí hoặc ghi
  đè output; partial OCR không xuất Markdown giả hoàn chỉnh.
- Focused tests, full regression phù hợp, contract CLI và diff checks đạt tại
  revision bàn giao; docs có một đường chạy từ local đến file cuối.

### Các điểm cần xác nhận khi thực thi

Không chặn việc lập kế hoạch: đường dẫn ảnh đề thật/thứ tự trang, quyền dùng dữ
liệu, Drive weights thực tế, GPU được cấp và quyền Colab Secrets. Model DeepSeek
đọc từ cấu hình hiện có; tên model/khả năng API cần kiểm lại lúc chạy thật.
Không đọc hoặc in `.env` trong bước lập kế hoạch.

Kế hoạch được người dùng chấp thuận bằng yêu cầu “Triển khai đi”. Runner local
đã triển khai và kiểm chứng; checklist/evidence bên dưới cập nhật phần hoàn tất.

### Evidence triển khai — 14/12/2026

- E01/E03–E06 đã hoàn tất local. Source gồm `src/exam_pipeline/` (CLI, pipeline,
  state) và `tests/test_exam_pipeline.py`; tái dùng capture/correction/export.
  CLI nhận ảnh theo thứ tự, tự đọc `.env`, lưu progress/lineage, giữ warning và
  resume từng stage mà không lặp correction đã lưu.
- Baseline notebook/deployment 53 tests; runner 50 tests; full suite **1.218
  tests +65 subtests pass (71,29s)**, một warning TestClient/httpx có sẵn.
  Canonical validator, CLI help, mutation guard và diff checks đạt.
- E08 hoàn tất tài liệu cho phần đã triển khai, chia hai increment: runbook/
  README/deployment/correction docs, sau đó evidence/checklist. E02/E07 không là
  điều kiện chặn bàn giao tài liệu do người dùng đã hoãn kiểm thật.
- Người dùng thay bộ ảnh sang `data/bai-001/1.png`, `2.png`, `3.png`; đã kiểm
  decode/format/bytes/pixels, chưa OCR các ảnh đó. Giữ key trong `.env`, không
  in/sửa file và không gọi DeepSeek thật trong lượt này.
- **E02/E07 pending theo yêu cầu người dùng:** endpoint đầu phiên trả 404 ở
  `/health`, không có runtime/browser Colab kết nối. Người dùng sẽ kiểm sau;
  không tick checkpoint GPU hoặc chất lượng API thật từ mocks.
- Runbook: [exam_pipeline.md](../docs/exam_pipeline.md). Evidence/review và
  bước kiểm thật sau: [exam_pipeline_validation.md](../docs/exam_pipeline_validation.md).
  Git bundle + source metadata bàn giao nằm ngoài Git trong
  `outputs/handoff-20261214-exam-pipeline/`; không tự push/merge.

Điều chỉnh chi tiết E05: chỉ correction **đã bắt đầu nhưng chưa lưu kết quả**
mới cần `--retry-correction`. Resume từ OCR partial chưa từng gọi DeepSeek được
phép gọi lần đầu khi đủ ảnh; đây không phải retry. Corrected đã có provenance
hợp lệ được dùng lại ngay, kể cả crash sau publish nhưng trước ghi summary.
Không hứa exactly-once. Lock runner đặt ở file sibling để bao trùm cả thời điểm
capture tạo output directory, bổ sung cho lock capture bên trong run.
