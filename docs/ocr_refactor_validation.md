# OCR refactor — kết quả triển khai và evidence

Ngày: 11/12/2026. **Local implementation đã hoàn tất; Hunyuan GPU/Colab chưa xác minh.**

## 1. Branch và trạng thái

Branch `feature/ocr-pipeline-colab`, nền `c3ac6e6`; code cuối trước report ở `3d0a740`. Mỗi slice đã test/commit riêng; không push/merge/xóa branch. T01–T12, T15, T16 và T18 hoàn tất; T19 kiểm local/bàn giao hoàn tất cùng report này. **T17 và checkpoint A-GPU pending** vì chưa có runtime Colab kết nối.

Working tree ngoài scope giữ nguyên: xóa `ke_hoach.pdf`, `.codex/`, hai notebook tạo dữ liệu untracked. Không đưa chúng vào commit. Source/weights/token không lẫn nhau; không có thay đổi implementation chưa commit.

## 2. Kiến trúc trước và sau

| Trước | Sau |
| --- | --- |
| Preprocessing local → Hunyuan Remote API/notebook API cũ | Unified runner không phụ thuộc Colab, Hunyuan Base in-process từ Hunyoan chuẩn |
| Text → SVTR, formula → MFR | Text → SVTR tùy chọn, formula/mixed giữ nguyên Hunyuan, không MFR mặc định |
| Construct tự chọn SVTR cho text | Policy mới giữ hai prediction, Hunyuan provisional; legacy policy vẫn đọc/benchmark được |
| Chưa có API/source deployment thống nhất | Python/CLI/FastAPI dùng chung model instances; Colab chỉ điều phối source |

`OCRPipeline(config).run(image)` dùng lại preprocessing, manifests, parser adapter, classification, SVTR và Construct hiện có. Model load một lần; API một worker/lock, busy 429, không nhả GPU slot khi công việc còn chạy. Lỗi SVTR region giữ Hunyuan/null/diagnostic; lỗi startup/config rõ ràng.

## 3. Files

Danh sách đầy đủ ở cuối report. Không xóa implementation cũ; chỉ tách MFR khỏi default inference. Weights, .env, ảnh/data/output thật không commit. Notebook chuẩn `Hunyoan.ipynb` đã được bảo toàn ở nhánh nền, source không đổi; notebook triển khai mới không chép OCR logic.

## 4. Data contract cuối

Nguồn: `schemas/document.schema.json`, `docs/document_construct.md`. Giữ artifact V1/canonical v2 và cấu trúc pages/lines hiện có; không tạo schema regions thay thế.

| Trường | Ý nghĩa |
| --- | --- |
| `run_id`, `stage="document_construct"` | ID tài liệu/run và loại artifact |
| `policy.selection_policy="preserve_predictions"` | Runner mới giữ Hunyuan provisional; vắng khóa này là legacy |
| `pages[].page_id/page_index`, `lines[].line_id/reading_order` | Identity/order nguồn; không renumber hoặc voting |
| `lines[].hunyuan_content` | Prediction Hunyuan nguyên trạng, LaTeX giữ nguyên |
| `lines[].svtr.text/confidence/status/issues/skip_reason` | Prediction độc lập; null khi skipped/failed, không ghi đè Hunyuan |
| `lines[].construct` | Selected Hunyuan, unverified/provisional; không tự final/confirmed |
| `bbox`, `bbox_normalized`, `source_polygon/source_bbox` | Pixel frame preprocessing, normalized 0–1000 và ánh xạ về gốc |
| Page transforms, input_image, raw_output/fixed_output/repair_events/generation | Provenance, raw/debug và resize/generation trace; metadata model local khi có |
| `generation.preprocessed_to_inference/inference_to_preprocessed` | Ma trận từ kích thước resize thực sau rounding |
| `source_inventory/gaps/unresolved`, trạng thái completeness/verification | Tách đầy đủ dữ liệu khỏi độ xác nhận nội dung |
| `pipeline.models/config_sha256/timings/artifacts` | Runtime/config/timing và lifetime artifacts |

Server trả JSON, không crop bytes/base64. Với `ephemeral=true`, crop paths/provenance là reference đã hết hạn sau cleanup, không phải URL tải ảnh. CLI có opt-in giữ artifacts/diagnostics; server ép không giữ ảnh.

## 5. Quyết định và phạm vi

- Exact baseline: Transformers 5.13.0, PIL backend, INLINE_PROMPT_V2 tiếng Trung, default attention, 1048576 pixels/1600/4096 tokens, no sampling, penalty 1.08, cache=True. Native BF16 kiểm loại emulation; FP16 có thể cấu hình rõ, đặc biệt T4. Không load LoRA mặc định.
- Strict parser kiểm raw/decoded để không nhận escape hợp lệ nhưng sai LaTeX. Guarded opt-in chỉ whitelist trong dollar-math có ranh giới an toàn; raw/fixed/events riêng, mơ hồ báo lỗi. Không parser LaTeX tổng quát.
- API demo chỉ auth/limits/load-once/tuần tự/error envelope. Request cap trước multipart spooling; không scheduler/queue deadlines/degraded state machine.
- Hai presets `base` và `base_svtr`; không có LLM Correction, RAG, grading, frontend hoặc strong-VLM adapter. Không có metric chất lượng giả từ mock.

## 6. Kiểm thử thực tế

| Kiểm chứng | Kết quả |
| --- | --- |
| Full suite sau code cuối | **704 tests passed, 63 subtests passed, 29.38s** |
| Warning còn lại | 1 Starlette TestClient/httpx deprecation; không suppress/skip |
| Canonical validator | Pass: schema_version 2, 6 pages, 2 formula regions, 2 text lines |
| `pip check` | No broken requirements |
| Compile source/scripts, notebook cells | Pass, notebook không outputs/secret/copied OCR definitions |
| Ruff `--select F,E9` trên code/test mới | Pass; đây là scope checks đã chạy, không phải tuyên bố toàn repo đã format/lint |
| Uvicorn TCP loopback, pipeline/stages thật + fake Hunyuan | Health 200, unauthorized 401, OCR 200/3 regions, invalid image 400; ephemeral=true; log không key/text |
| CLI replay fixture 19 regions | Exit 2 đúng nghĩa provisional/warning; schema pass, không GPU/download |
| BF16 mutation trong bản sao tạm | Đổi native check sang including_emulation=True bị bắt: 2 failed, 12 passed; source thật không đổi |
| SVTR weights thật trên CPU | 3 tensor parity cases random_0/random_1/zero pass, numeric_match/decoded_equal=true, max_abs=0; Paddle 3.0.0, không import PaddleOCR |
| Hunyuan model thật/GPU/Colab/tunnel/peak VRAM/formula separation | **Chưa chạy — pending**, không suy từ fake models |

SVTR verification chỉ là synthetic tensor parity, **không đo crop preprocessing hoặc OCR accuracy**. Export manifest SHA-256 thực đã kiểm: `ad18fee09008fe36df95eb6f4bff1cd0d173d597d72e7122558569c7e5eeb804`. CLI verify lần đầu từ chối ghi đè verification_local.json có sẵn; giữ nguyên artifact cũ và dùng cache tạm để lấy report mới. Không benchmark CER/WER/Formula CER/omission vì chưa có ground truth/quy trình đánh giá.

Các lỗi tìm thấy ở RED/review đã có test: native BF16 emulation, JSON control escape, thiếu math delimiter, nullable countercheck, resize transforms, lỗi multipart envelope và slot lifecycle. Không xóa/skip tests hoặc hạ schema để đạt xanh.

## 7. Chạy Python/CLI

Cài runtime riêng theo README, cấu hình paths/devices. Ví dụ CLI:

```bash
.venv-ocr/bin/python -m src.ocr_pipeline \
  --config examples/ocr_server_config.json --preset base_svtr \
  --input data/input/example.png --output document.json
```

`--preset base` tắt SVTR. `--mock-response examples/hunyuan_response.json --preset base` là replay offline. Exit 0/2/1 được giải thích ở README; output cũ không bị overwrite.

## 8. Chạy FastAPI

Đặt `OCR_API_KEY` trong environment/secret manager; `OCR_CONFIG` trỏ config riêng, không hardcode token:

```bash
export OCR_CONFIG="$PWD/examples/ocr_server_config.json"
.venv-ocr/bin/python -m uvicorn src.ocr_server.app:create_app \
  --factory --host 127.0.0.1 --port 8000 --workers 1
```

GET /health, POST /ocr multipart `image`, header `Authorization: Bearer ...`. Error response cùng envelope code/message/request_id; pipeline diagnostic có thể đi kèm. Client timeout không hủy công việc GPU; busy 429. Không dùng nhiều worker trên một GPU demo.

## 9. Colab

Notebook: `notebooks/deploy_ocr_colab.ipynb`. Hướng dẫn: `docs/ocr_colab_deployment.md`. Có Drive cache, clone/checkout hoặc Git bundle cho feature chưa push, dependencies riêng, early smoke subprocess, config/secrets, startup health/tunnel, sample upload và cleanup.

Lệnh source early smoke ghi raw/prompt hash/precision/VRAM/formula boxes nhưng không tự kết luận accuracy. Smoke process thoát trước server để không giữ hai bản model trên GPU.

## 10. Hạn chế và việc còn lại

- **Cần runtime Colab để chạy A-GPU/T17:** load model thật, package/model/source revisions, native/emulated precision, peak VRAM, formula separation trên phân số/ma trận/hệ phương trình, ảnh lớn/EXIF và hai presets; kiểm health/upload/tunnel/load-once/tuần tự/cleanup thật. Chưa xác minh tổ hợp Torch/Transformers/Paddle trên GPU Colab, không đổi baseline tự động nếu gặp lỗi.
- Cần pin model revision thực khi ghi benchmark evidence. Guarded parser chỉ xử lý trường hợp đã kiểm thử; output LaTeX/JSON mơ hồ vẫn bị từ chối.
- Human review/final document/RAG/grading/LLM/frontend chưa triển khai. Queue/timeout supervisor nâng cao ngoài phạm vi demo.
- Không đo độ chính xác OCR từ ảnh trắng/fake predictions hoặc tensor parity. TestClient/httpx deprecation còn tồn tại nhưng checks pass; dependency GPU khác môi trường MFR legacy local.

## Danh sách file thay đổi so với nền c3ac6e6

Tổng 50 file: 33 thêm, 17 sửa; không xóa source/implementation. Tình trạng PDF/untracked ngoài scope không tính vào diff commit.

| Trạng thái | File |
| --- | --- |
| M | `.gitignore` |
| M | `README.md` |
| M | `docs/architecture.md` |
| M | `docs/document_construct.md` |
| A | `docs/ocr_colab_deployment.md` |
| A | `docs/ocr_refactor_validation.md` |
| A | `examples/ocr_benchmark_presets.json` |
| A | `examples/ocr_server_config.json` |
| A | `notebooks/deploy_ocr_colab.ipynb` |
| M | `requirements-dev.txt` |
| A | `requirements-ocr-api.txt` |
| A | `requirements-ocr-server.txt` |
| M | `schemas/document.schema.json` |
| A | `scripts/prepare_ocr_colab_weights.py` |
| M | `src/document_construct/assembly.py` |
| M | `src/document_construct/pipeline.py` |
| M | `src/document_construct/resolver.py` |
| M | `src/document_construct/validation.py` |
| A | `src/hunyuan_ocr/images.py` |
| A | `src/hunyuan_ocr/parser.py` |
| M | `src/hunyuan_ocr/pipeline.py` |
| A | `src/hunyuan_ocr/runtime.py` |
| A | `src/hunyuan_ocr/smoke.py` |
| A | `src/ocr_pipeline/__init__.py` |
| A | `src/ocr_pipeline/__main__.py` |
| A | `src/ocr_pipeline/config.py` |
| A | `src/ocr_pipeline/errors.py` |
| A | `src/ocr_pipeline/pipeline.py` |
| A | `src/ocr_pipeline/presets.py` |
| A | `src/ocr_server/__init__.py` |
| A | `src/ocr_server/app.py` |
| A | `src/ocr_server/uploads.py` |
| M | `src/svtr/model.py` |
| M | `src/svtr/pipeline.py` |
| M | `tasks/plan.md` |
| M | `tasks/todo.md` |
| M | `tests/test_document_construct.py` |
| A | `tests/test_document_construct_optional.py` |
| A | `tests/test_hunyuan_parser.py` |
| A | `tests/test_hunyuan_runtime.py` |
| A | `tests/test_ocr_api_health.py` |
| A | `tests/test_ocr_api_serialization.py` |
| A | `tests/test_ocr_api_upload.py` |
| A | `tests/test_ocr_cli.py` |
| A | `tests/test_ocr_deployment.py` |
| A | `tests/test_ocr_geometry.py` |
| A | `tests/test_ocr_lifecycle.py` |
| A | `tests/test_ocr_pipeline.py` |
| A | `tests/test_ocr_presets.py` |
| M | `tests/test_svtr_pipeline.py` |

---

# Nhật ký checkpoint và sửa lỗi

Ngày: 11/12/2026. Branch: `feature/ocr-pipeline-colab`, nền `c3ac6e6`.

## T01

Đã tạo branch từ HEAD có đủ 5 commit source và notebook chuẩn. Baseline đã kiểm: 625 tests + 63 subtests pass; Git archive nền cũng pass.

Thay đổi ngoài scope giữ nguyên: xóa `ke_hoach.pdf`, `.codex/`, hai notebook tạo dữ liệu untracked. Không đưa chúng vào commit. `.env`, weights, data và runtime outputs bị ignore. Không push/merge.

## Checkpoint A-GPU / T17

Pending: local Torch 2.7.1+cpu, Transformers 4.52.3 phục vụ legacy MFR; chưa có runtime Colab kết nối. Không thay môi trường legacy bằng Transformers 5.13.0. OCR server dùng dependencies/môi trường riêng. Chưa chạy load/generate/precision/VRAM hoặc formula separation trên GPU trong lượt này.

## T02

RED trước implementation; 12 focused tests pass, full checkpoint A: 637 tests + 63 subtests pass (46.47s). Kiểm BF16 native loại emulation, FP16 tường minh và exact config/prompt. Checkpoint A-GPU pending: chưa có runtime Colab.

## T03

89 focused tests pass; strict bắt single-backslash JSON escapes hợp lệ nhưng sai LaTeX, guarded chỉ whitelist trong dollar math. Đã tái hiện/sửa ca thiếu delimiter bị JSON decode thành control character. Không parser LaTeX tổng quát.

## T04

84 focused tests pass; full checkpoint B 666 tests + 63 subtests pass (23.56s). Source polygon/bbox ánh xạ mọi góc, crop giữ ảnh chất lượng cao; raw/fixed/generation/repair lưu trong OCR page.

## T05

RED import guard xác nhận MFR bị import mặc định; chuyển import vào nhánh mfr_manifest. 20 tests optional/MFR legacy pass.

## T06

148 tests Construct/pipeline/MFR/optional pass tại checkpoint C. Policy mới preserve_predictions giữ originals, legacy/schema/semantic validation vẫn pass.

## T07

47 SVTR tests pass. Lỗi inference riêng region được giữ diagnostic/text null; runner có tolerate_region_errors, legacy mặc định không đổi. Device khác CPU fail trước đọc weights.

## T08

T08a schema optional metadata: 87 Construct tests pass. T08b: 7 integration/lifecycle tests pass, dùng stage thật với fake models; Base/Base+SVTR giữ LaTeX/order/geometry, SVTR failure không mất document, raw Hunyuan error giữ diagnostic. Startup lỗi propagate.

## T09

CLI/lifecycle 5 tests pass; full checkpoint D: 682 tests + 63 subtests (23.78s). CLI offline replay cùng runner, exit 0/2/1; workspace lỗi/success dọn và opt-in giữ document/artifacts.

## T10

3 health/lifespan tests pass; model factory chạy đúng một lần, missing key/weights fail startup, chưa startup trả 503, shutdown close. FastAPI 0.167.0/uvicorn 0.56.0/multipart 0.0.34 đã cài kiểm pip check; warning TestClient httpx deprecated còn ghi nhận.

## T11

10 API upload/health tests pass: auth, body cap trước multipart spool, format/MIME/bytes/pixels/truncated, JSON Construct, không log nội dung/key và cleanup. Wrapper chỉ gọi pipeline.

## T12

15 API/lifecycle tests pass, full checkpoint E: 694 tests + 63 subtests (26.09s). Busy trả 429, lock giữ trong worker sau caller timeout và chỉ nhả khi inference xong; error recovery pass. Không queue/deadline scheduler. Còn một warning deprecation TestClient/httpx.

## T15

3 preset/CLI tests pass. base/base_svtr chỉ đổi SVTR, cùng Hunyuan config/prompt, giữ originals/timings/hash và call counts. Không tạo LLM hoặc strong-VLM adapter/metric giả.

## T16

6 deployment/preset tests pass: ZIP cache checksums Hunyuan/SVTR, traversal refusal, source smoke report raw/precision/VRAM, notebook 14 cells syntax/no outputs/no copied OCR logic. Chưa chạy notebook trên Colab.

## T18

README/architecture/Construct/Colab deployment đã cập nhật theo behavior thật; CLI/smoke/cache help và canonical validator pass; git diff --check pass. T17 và early GPU smoke pending được nêu rõ, không có LLM scope.

## Review follow-up T04

Bổ sung ma trận preprocessed_to_inference và inference_to_preprocessed theo kích thước thực sau rounding. Test RED bắt thiếu metadata; 43 tests runtime/geometry/parser pass. Fake generation đi qua processor/model/recognize, kiểm EOS tại token cap, raw giữ nguyên và truncated trả 502. Không đổi baseline inference.

## Review follow-up T06

RED tái hiện AttributeError với svtr=null trong policy mới; thêm guard dict để giữ nguyên Hunyuan khi không có countercheck object. 149 tests Construct/pipeline/MFR pass, không thay policy legacy.

## Review follow-up T11

RED tái hiện multipart malformed dùng envelope FastAPI mặc định khác error contract; thêm HTTPException handler trả cùng error/code/request_id, không lộ parser internals. 13 API tests pass.

## T19

Final full suite: 704 tests + 63 subtests pass (29.38s), 1 TestClient/httpx warning. Canonical validator, pip check, source/notebook compile, scoped Ruff F/E9 pass. Uvicorn TCP + CLI replay pass; native BF16 mutation caught; real SVTR CPU 3/3 tensor parity pass. T17/A-GPU pending rõ ràng. Report đủ 10 mục và file inventory; không push/merge.

## Follow-up: dependencies Colab sau lỗi cài đặt thực tế

Requirements local (`requirements.txt`, `requirements-svtr-cpu.txt`, `requirements-ocr-server.txt`) được giữ nguyên. Overlay Colab độc lập pin Transformers 5.13.0 và bảo vệ foundation bằng snapshot/constraints; dry-run/report + kiểm consumers trước mutation, khóa resolution, kiểm before/after và pip check. Không --no-deps, không cài thêm OpenCV provider hoặc trộn Paddle CPU/GPU. Notebook kiểm imports/CUDA/Paddle kernels trong process mới và gate server bằng inference Hunyuan + SVTR parity. Runtime adapter SVTR chỉ thêm lựa chọn CPU/GPU và báo version thực; export provenance, preprocessing, CTC và data contract giữ nguyên.

| Kiểm chứng | Kết quả | Giới hạn |
| --- | --- | --- |
| Regression local | 723 tests + 63 subtests, 46.92s; 1 warning TestClient/httpx có sẵn | Không thay GPU smoke |
| Canonical validator/notebook syntax | Pass, notebook không outputs | Chưa chạy notebook end-to-end Colab |
| SVTR baseline CPU/Paddle 3.0.0 | Parity 3/3, max_abs=0 | Tensor fixtures, không đo OCR accuracy |
| Venv tạm Python 3.13.1/NumPy 2.5.5/Paddle CPU 3.3.0 | Dry-run, install, pip check, import, matmul và SVTR parity 3/3, max_abs=0 | OpenCV 5.1.0.95, Requests 2.34.2, Pillow 13.0.0; không phải Colab full environment |
| Hunyuan GPU/Paddle GPU/Colab foundation | Pending | Cần runtime thật và weights; không suy từ CPU hoặc mocks |

Môi trường probe nằm ngoài repo ở `/tmp/ocr-colab-compat-20261211/`, kết quả `parity.json`; không thay `.venv` hay requirements local. Chưa push/merge. Nếu installer cũ đã downgrade packages, phải xóa/tạo runtime Colab mới trước khi dùng notebook cập nhật. Xem README để chọn SVTR/Paddle mode và đọc evidence dependency.

## Phục hồi capture và chuẩn hóa theo ngữ cảnh — 13/12/2026

Mục này cập nhật các giới hạn V1 ghi ở các phiên trước: normalizer không còn whitelist và API hiện có supervisor/deadline/degraded health. Source/prompt/weights/parity tolerance không đổi. Người dùng đã yêu cầu thực hiện plan N01–N06/R01–R10.

- Full suite `.venv/bin/python -m pytest tests/ -q`: **1.137 passed +65 subtests, 78,70s**, một Starlette/TestClient/httpx deprecation warning có sẵn. Không skip/xóa guard để đạt xanh.
- `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`: contract hợp lệ; `git diff --check` đạt.
- Normalizer: bốn delimiter, arbitrary macro, JSON precedence, parity/idempotence, raw Unicode/fence offsets, nesting/scope và invalid/truncated giữ guard. Tests RED trước implementation; review bổ sung bắt valid escaped pairs sát delimiter và Unicode control bị skip.
- Capture: giữ success/failure/success; atomic response/progress; complete-only manifest; process capture thật bị kill giữa request2; orphan publish được nhận lại; hash/order/input/ownership mismatch bị chặn; failed/unknown retry explicit; auth/storage block. HTTP health chảy từng byte không kéo dài budget chờ. Raw lỗi bị giới hạn64KiB và scrub key/credential fields, không lưu headers.
- Worker: real subprocess với fake model kiểm load-once, private bounded JSON, startup/job/cleanup deadlines, parent death, crash/hang, registered helper sau owner crash, PID/start time, một reload, OOM, idle SVTR death, workspace ownership và cleanup lỗi không giữ lock. Hunyuan giữ nội dung khi SVTR unavailable; chỉ một restart SVTR ở ranh giới ảnh.
- Integration HTTP localhost thật + child thật + OCR stages thật (generation synthetic): ảnh2 JSON lỗi, ảnh1/3 giữ raw bytes, resume chỉ ảnh2 và manifest load được. Ca hang ảnh2 trả504 sau cleanup, ảnh3 dùng process thay thế. Raw/fixed/repair_events/parser_mode còn trong Construct. Notebook partial ZIP và Resume cell execute thành công.
- Mutation review: đổi scope row.text, all→any ở complete guard và bỏ reload-budget guard đều làm test fail; mọi source khôi phục và pyc mutation xóa trước full suite.

Giới hạn: chưa có Colab/CUDA runtime kết nối, không có bằng chứng inference GPU/parity/library/VRAM/cleanup thực; các checkpoint GPU cũ vẫn pending. Fake model không đo OCR accuracy. Không bảo đảm tự chữa driver/kernel hỏng hoặc exactly-once qua mất response; runtime không còn output cần bản sao ZIP và bước khôi phục riêng. Notebook không có tự restore ZIP vào runtime mới.

Kiểm chứng cuối trên checkout sạch của source revision `14482c4`: 1.137 tests +65 subtests pass (78,70s), không dùng thay đổi notebook cũ hoặc files chưa commit trong máy người dùng. Report notebook hiển thị index/tên/trạng thái/error code từng ảnh. `.env` không được đọc hoặc đưa vào Git.

## Startup sau báo lỗi Colab exit code 3 — 13/12/2026

Log người dùng xác nhận server nhận error frame ở bước init, nhưng supervisor thay nguyên nhân bằng `OCR pipeline stage failed`. RED bằng process thật tái hiện mất thông điệp ở OCR/SVTR, gồm SVTR lồng trong OCR và factory ném PipelineError trước khi có pipeline. Bản sửa giữ diagnostics chỉ khi init, tránh gọi describe/health trên None, che credential và giới hạn kích thước. Notebook tự hiển thị log tail khi startup fail/timeout.

Một regression riêng được tái hiện bằng thư viện native symlink tới libc: smoke subprocess nạp được qua LD_LIBRARY_PATH, nhưng OCR supervisor cũ bỏ biến này và không nạp được. Supervisor hiện giữ loader path nền cho Hunyuan; isolation của SVTR không đổi. Đây là bằng chứng local về khác biệt môi trường, chưa xác nhận là nguyên nhân trên Colab của người dùng.

- Full suite: **1.152 passed +65 subtests, 80,97s**, một warning Starlette/TestClient/httpx có sẵn; contract validator và git diff --check đạt.
- 92 tests tập trung cho startup/log/notebook/process/SVTR đạt; init failures vẫn reap child, lỗi job không phát tán arbitrary model message.
- Mutation bỏ nhánh startup diagnostics làm test factory PipelineError fail vì mất nguyên nhân; source khôi phục trước khi kiểm lại.
- Không gọi provider, không đọc .env, không thay weights/prompt/precision/dependency pins. Chưa chạy lại GPU Colab; nguyên nhân model init thực tế vẫn cần output mới từ runtime đó.
