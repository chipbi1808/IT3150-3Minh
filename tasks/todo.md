# Checklist: OCR Pipeline và Colab

Ngày lập: 11/12/2026. Thiết kế và phạm vi: [plan.md](plan.md).
Có **17 task OCR đang hoạt động** (T01–T12, T15–T19); đã được chấp thuận, đang triển khai tuần tự. T13/T14 chuyển sang branch LLM riêng, không nằm trong checklist OCR. Nền hiện có đã được commit theo plan. Đường dẫn mới là đề xuất, đường dẫn cũ đã đối chiếu source. S = 1–2 file, M = 3–5 file; nếu phát sinh hơn 5 file thì tách task. Các lệnh dùng `.venv/bin/python` local; trên Colab thay bằng Python của runtime. Không cần chạy GPU cho unit tests.

## T01 — Tạo branch từ nền đã commit

**Mô tả:** Nền OCR đã được bảo toàn bằng 5 commit trên `vlm-pipeline` (xem plan). Khi bắt đầu refactor, kiểm lại Git và tạo `feature/ocr-pipeline-colab` từ HEAD mới nhất có cả notebook chuẩn/kế hoạch. Không commit lại toàn bộ working tree hoặc đưa thay đổi ngoài scope vào branch.

**Tiêu chí nghiệm thu:**
- [x] Branch feature xuất phát từ HEAD đã chứa đủ preprocessing/Hunyuan/classification/SVTR/Construct và notebook `Hunyoan.ipynb`; không quay về `4edea95`.
- [x] Ghi HEAD nền và inventory thay đổi còn lại; `.env`, weights, data/outputs và notebook outputs nhạy cảm không vào index.
- [x] Code nền không đổi hành vi, snapshot/commit khôi phục được; không push/merge/xóa branch hoặc làm mất thay đổi ngoài scope.

**Kiểm chứng:** `git status --short --branch`, `git log`, `git diff --check`; đối chiếu 5 commit bảo toàn và commit notebook/plan. Baseline local đã chạy: 625 tests + 63 subtests pass; chỉ chạy lại suite nếu source/nền thay đổi.
**Phụ thuộc:** Không. **File dự kiến:** `docs/ocr_refactor_validation.md` (mới, ghi branch/revision/evidence). **Cỡ:** S.

## T02 — Runtime/config đúng bản Hunyoan thành công

**Mô tả:** Trích luồng cuối `INLINE_PROMPT_V2` và loader/infer/resize cần thiết từ `notebooks/Hunyoan.ipynb` vào backend `OCRClient` in-process. Tập trung config và tách dependencies server; không dùng notebook API cũ làm baseline.

**Tiêu chí nghiệm thu:**
- [x] Pin `transformers==5.13.0`, processor `backend="pil"`, default attention không ép SDPA, Base không LoRA; giữ nguyên `INLINE_PROMPT_V2` và hash/revision.
- [x] MAX_PIXELS=1048576, MAX_SIDE=1600, MAX_NEW_TOKENS=4096, sampling tắt, penalty 1.08, cache bật; precision chỉ BF16 native (loại emulation), cho phép FP16 tường minh/T4, model path/device độc lập và SVTR toggle. Không có correction config.
- [x] Loader injection/generation metadata/describe có test, init không tải prompt động; runtime lỗi không tự đổi baseline. Ghi matrix packages/GPU đã kiểm hoặc chưa kiểm.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_runtime.py -q`; so prompt/config với cell 0/3/7/20/21 của Hunyoan (0-based), test exact loader kwargs và không ép attention. Nếu có GPU, smoke một generation, ghi dtype/device/VRAM; mock không thay evidence thật.
**Phụ thuộc:** T01. **File dự kiến:** `src/hunyuan_ocr/runtime.py`, `src/ocr_pipeline/config.py`, `examples/ocr_server_config.json`, `requirements-ocr-server.txt`, `tests/test_hunyuan_runtime.py` (mới). **Cỡ:** M.

**Evidence:** RED trước implementation; 12 focused tests pass, full checkpoint A: 637 tests + 63 subtests pass (46.47s). Kiểm BF16 native loại emulation, FP16 tường minh và exact config/prompt. Checkpoint A-GPU pending: chưa có runtime Colab.

### Checkpoint A — Nền an toàn

- [x] Branch/snapshot/source clone được xác định; không mất thay đổi cũ.
- [x] Config/loader khớp Hunyoan chuẩn, có test; tương thích GPU là evidence thực hoặc ghi pending rõ ràng.

### Checkpoint A-GPU — Ngay sau T02

**Pending:** local chỉ có Torch CPU, chưa có runtime Colab kết nối.

- [ ] Load model thật và xác nhận prompt chuẩn/hash.
- [ ] Kiểm raw output, tách formula/text, native BF16 so với emulation/FP16 và peak VRAM.
- [ ] Lưu evidence thật hoặc tiếp tục giữ pending; không tự thay baseline thiếu đối chiếu.

## T03 — Parser strict và guarded LaTeX repair

**Mô tả:** Tách parser raw JSON array khỏi envelope adapter. Lấy `repair_latex_json` notebook chuẩn làm candidate để kiểm thử có giới hạn; strict là mặc định, guarded opt-in. Ưu tiên lỗi thực tế HunyuanOCR, không xây parser LaTeX tổng quát.

**Tiêu chí nghiệm thu:**
- [x] Code fences/JSON/schema/bbox/order được kiểm nghiêm; kiểm raw math và decoded để bắt cả `\frac`/`\beta`/`\text` bị JSON decode thành ký tự điều khiển. Không bỏ row lỗi/renumber hoặc tự nhận output cắt token là thành công.
- [x] Guarded chỉ sửa escaping trong trường text/math `$…$`/`$$…$$` chắc chắn, giữ phần ngoài math và escape đúng; revalidate sau sửa, lưu raw/fixed/repair events riêng. Ca mơ hồ/không khôi phục chắc chắn phải lỗi.
- [x] Golden expected độc lập bao phủ escape JSON hợp lệ nhưng đổi LaTeX, escape không hợp lệ, nhiều span, linebreak/backslash/quote, Unicode, delimiter hỏng/truncation; strict mặc định không âm thầm sửa và guarded chưa pass thì không bật deploy.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_parser.py tests/test_hunyuan_adapter.py tests/test_hunyuan_recording.py -q`; test input raw và expected literal độc lập với helper, gồm ca strict parse thành công nhưng phải từ chối công thức hỏng.
**Phụ thuộc:** T02. **File dự kiến:** `src/hunyuan_ocr/parser.py` (mới), `src/hunyuan_ocr/runtime.py`, `tests/test_hunyuan_parser.py` (mới). **Cỡ:** M.

**Evidence:** 89 focused tests pass; strict bắt single-backslash JSON escapes hợp lệ nhưng sai LaTeX, guarded chỉ whitelist trong dollar math. Đã tái hiện/sửa ca thiếu delimiter bị JSON decode thành control character. Không parser LaTeX tổng quát.

## T04 — Tách ảnh inference khỏi ảnh crop

**Mô tả:** Dùng preprocessing hiện có, resize riêng cho Hunyuan và ghi mapping đầy đủ; crop SVTR trên ảnh preprocessing chất lượng cao.

**Tiêu chí nghiệm thu:**
- [x] Resize giữ tỷ lệ, tuân cả max pixels/max side sau rounding, không giảm ảnh nguồn dùng crop.
- [x] Giữ bbox normalized, bbox pixel, raw box và transforms giữa ba frame; crop không vượt ảnh và không mất dấu do đổi nhầm frame.
- [x] EXIF/deskew/resize và ảnh cực dài có geometry test; ảnh xoay dùng polygon/enclosing bbox đúng nghĩa.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_geometry.py tests/test_preprocessing_geometry.py tests/test_preprocessing_quality.py tests/test_hunyuan_integration.py -q` với ảnh tổng hợp có dấu/mốc góc và tọa độ kỳ vọng.
**Phụ thuộc:** T03. **File dự kiến:** `src/hunyuan_ocr/images.py` (mới), `src/hunyuan_ocr/runtime.py`, `src/hunyuan_ocr/adapter.py`, `src/hunyuan_ocr/artifacts.py`, `tests/test_ocr_geometry.py` (mới). **Cỡ:** M.

**Evidence:** 84 focused tests pass; full checkpoint B 666 tests + 63 subtests pass (23.56s). Source polygon/bbox ánh xạ mọi góc, crop giữ ảnh chất lượng cao; raw/fixed/generation/repair lưu trong OCR page.

### Checkpoint B — Hunyuan và geometry

- [x] Raw fixture → strict/guarded parser → bbox/crop giữ text/LaTeX/order; ca escape mơ hồ bị từ chối.
- [x] Regression remote client/recording/preprocessing không đổi; lỗi parser có diagnostic rõ.

## T05 — Cô lập nhánh MFR legacy

**Mô tả:** Chỉ import/chạy helper MFR khi caller legacy truyền `mfr_manifest`; giữ nguyên implementation, CLI và test benchmark cũ.

**Tiêu chí nghiệm thu:**
- [x] Import và chạy Construct không MFR thành công khi runtime MFR không có; default path không gọi hoặc import nhánh MFR.
- [x] Caller legacy với manifest MFR vẫn ghép đúng provenance và prediction.
- [x] Không xóa MFR/MFD/DB++ code/schema để làm test pass.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_document_construct_mfr.py tests/test_document_construct_optional.py -q`; import guard trong subprocess kiểm nhánh mặc định.
**Phụ thuộc:** T01. **File dự kiến:** `src/document_construct/pipeline.py`, `tests/test_document_construct_optional.py` (mới). **Cỡ:** S.

**Evidence:** RED import guard xác nhận MFR bị import mặc định; chuyển import vào nhánh mfr_manifest. 20 tests optional/MFR legacy pass.

## T06 — Construct giữ hai prediction theo policy mới

**Mô tả:** Thêm `selection_policy="preserve_predictions"` cho `construct_document` để runner mới gọi tường minh; giữ default legacy cho API/CLI Construct cũ. Thread policy qua assembly/resolver/validator, mở rộng schema có kiểm soát.

**Tiêu chí nghiệm thu:**
- [x] Policy mới không tự chọn SVTR thắng, không tạo final/verified; giữ Hunyuan/SVTR/LaTeX/IDs/order/transforms/inventory.
- [x] Schema và semantic validator kiểm đúng policy tạo artifact, artifact legacy vẫn xác thực và tái dựng được.
- [x] Formula/mixed không bị SVTR thay toàn dòng; Construct không gọi LLM hoặc model.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_document_construct.py tests/test_document_construct_pipeline.py tests/test_document_construct_mfr.py -q`; thêm ca policy mới và giữ assertion legacy có ý nghĩa.
**Phụ thuộc:** T05. **File dự kiến:** `src/document_construct/resolver.py`, `src/document_construct/assembly.py`, `src/document_construct/validation.py`, `schemas/document.schema.json`, `tests/test_document_construct.py`. **Cỡ:** M.

**Evidence:** 148 tests Construct/pipeline/MFR/optional pass tại checkpoint C. Policy mới preserve_predictions giữ originals, legacy/schema/semantic validation vẫn pass.

### Checkpoint C — Contract tương thích

- [x] Artifact legacy và policy mới cùng có test; không hạ mức xác thực schema.
- [x] MFR độc lập với luồng mặc định; không có prediction nào bị ghi đè.

## T07 — SVTR routing và cấu hình device

**Mô tả:** Tái sử dụng recognizer/weights/padding, cho phép runner truyền instance dùng lại và device cấu hình riêng; không thay model recognition.

**Tiêu chí nghiệm thu:**
- [x] Text có crop hợp lệ chạy SVTR; formula/mixed bypass, text prediction null kèm skip reason; không đoán crop text trong mixed từ character offsets.
- [x] `use_svtr=false` không import/load Paddle/weights; bật mặc định dùng CPU, device không được hỗ trợ báo rõ trước nhận request.
- [x] Giữ bundle checksum/padding và cả prediction; region SVTR lỗi thì text/confidence null, diagnostic riêng, giữ Hunyuan và tiếp tục document với warning. Startup/config/weights lỗi vẫn fail rõ; không voting/fusion.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_svtr_pipeline.py tests/test_svtr_preprocessing.py tests/test_svtr_bundle.py tests/test_svtr_enrichment.py -q`, dùng fake recognizer đếm call/device.
**Phụ thuộc:** T04. **File dự kiến:** `src/svtr/model.py`, `src/svtr/pipeline.py`, `tests/test_svtr_pipeline.py`, `tests/test_svtr_bundle.py`. **Cỡ:** M.

**Evidence:** 47 SVTR tests pass. Lỗi inference riêng region được giữ diagnostic/text null; runner có tolerate_region_errors, legacy mặc định không đổi. Device khác CPU fail trước đọc weights.

## T08 — Unified OCRPipeline dùng lại các stage

**Chia nhỏ trước implementation:** T08a mở rộng metadata schema + test (2 file); T08b runner/errors/public API + integration/lifecycle tests (5 file). Giữ tối đa 5 file code mỗi slice.

**Mô tả:** Cung cấp `OCRPipeline(config).run(image)` dùng workspace riêng mỗi lần và các runner/manifest đã có; model instances tạo ở init và dùng lại.

**Tiêu chí nghiệm thu:**
- [x] Ảnh → preprocessing → local Hunyuan → classification → SVTR tùy chọn → Construct policy mới → document JSON hoạt động với fake model.
- [x] Hai lần run dùng cùng model instance; lỗi từng stage có code/raw/issues và timing, không gọi remote API, MFR hoặc LLM ngầm.
- [x] ID/order/provenance/mapping giữ ổn định xuyên stage; pipeline không import Colab hoặc cần Drive path.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_pipeline.py tests/test_ocr_lifecycle.py -q`; kiểm counts loader/inference, text/formula/mixed, SVTR off, failure và no-content.
**Phụ thuộc:** T06, T07. **File dự kiến:** `src/ocr_pipeline/__init__.py`, `src/ocr_pipeline/pipeline.py`, `src/ocr_pipeline/errors.py`, `tests/test_ocr_pipeline.py`, `tests/test_ocr_lifecycle.py` (mới). **Cỡ:** M.

**Evidence:** T08a schema optional metadata: 87 Construct tests pass. T08b: 7 integration/lifecycle tests pass, dùng stage thật với fake models; Base/Base+SVTR giữ LaTeX/order/geometry, SVTR failure không mất document, raw Hunyuan error giữ diagnostic. Startup lỗi propagate.

## T09 — CLI và vòng đời artifacts

**Mô tả:** Thêm CLI cho runner, tùy chọn giữ artifacts local và cleanup mặc định phục vụ server.

**Tiêu chí nghiệm thu:**
- [x] `python -m src.ocr_pipeline --config ... --input ... --output ...` dùng cùng `OCRPipeline`, có help và exit code tài liệu hóa.
- [x] Tạm files/crops/ảnh/raw được dọn khi thành công/lỗi; chế độ giữ diagnostic/artifact là opt-in, không ghi đè run cũ.
- [x] JSON còn prediction/raw/error/mapping cần local; crop references ghi rõ ephemeral nếu đã dọn, không chứa ảnh/base64; logs chỉ stage/timing/status mặc định.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_cli.py tests/test_ocr_lifecycle.py -q`; chạy `--help`, fake-model CLI và kiểm workspace/logs sau lỗi.
**Phụ thuộc:** T08. **File dự kiến:** `src/ocr_pipeline/__main__.py`, `src/ocr_pipeline/pipeline.py`, `tests/test_ocr_cli.py` (mới), `tests/test_ocr_lifecycle.py`. **Cỡ:** M.

**Evidence:** CLI/lifecycle 5 tests pass; full checkpoint D: 682 tests + 63 subtests (23.78s). CLI offline replay cùng runner, exit 0/2/1; workspace lỗi/success dọn và opt-in giữ document/artifacts.

### Checkpoint D — Pipeline dùng được qua Python/CLI

- [x] Full test suite local pass hoặc có lỗi được điều tra/ghi rõ, không bỏ test để đạt xanh.
- [x] Hai request giả lập dùng lại model; Base/Base+SVTR routing và LaTeX đúng, workspace được dọn.

## T10 — FastAPI startup và health

**Chia nhỏ:** T10a dependencies API/test tách runtime model (3 file); T10b app/lifespan/health/tests (3 file).

**Mô tả:** Tạo app factory/lifespan, load một pipeline duy nhất, inject factory cho tests và công bố readiness/device thật.

**Tiêu chí nghiệm thu:**
- [x] Startup tạo model một lần; thiếu API key/config/model thì không báo ready giả; shutdown giải phóng tài nguyên.
- [x] `/health` có server status, readiness Hunyuan/SVTR và device; SVTR disabled được biểu diễn rõ.
- [x] Server source độc lập notebook, endpoint không chứa inference logic; document lifecycle dùng đúng một worker cho GPU.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_api_health.py -q` qua lifespan/TestClient với fake pipeline, gồm startup failure và shutdown.
**Phụ thuộc:** T08. **File dự kiến:** `src/ocr_server/__init__.py`, `src/ocr_server/app.py`, `tests/test_ocr_api_health.py` (mới); thêm dependency test HTTP vào `requirements-dev.txt` nếu cần. **Cỡ:** M.

**Evidence:** 3 health/lifespan tests pass; model factory chạy đúng một lần, missing key/weights fail startup, chưa startup trả 503, shutdown close. FastAPI 0.167.0/uvicorn 0.56.0/multipart 0.0.34 đã cài kiểm pip check; warning TestClient httpx deprecated còn ghi nhận.

## T11 — Endpoint upload trả Document JSON

**Mô tả:** Wrapper `/ocr` nhận ảnh, xác thực Bearer key environment, validate input và gọi pipeline dùng chung.

**Tiêu chí nghiệm thu:**
- [x] Multipart `image` hợp lệ trả JSON Construct giữ predictions/mapping, không trả ảnh/crop và không dùng envelope Hunyuan cũ.
- [x] Test thiếu/sai key, rỗng, giả MIME, ảnh lỗi/truncated, format ngoài allowlist, bytes/pixels vượt giới hạn; response theo mã lỗi trong plan.
- [x] Không ghi secret/ảnh/nội dung bài thi vào log hoặc disk bền mặc định; upload handle được đóng khi xong/lỗi.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_api_upload.py tests/test_ocr_api_health.py -q`; kiểm schema response, log capture và cleanup.
**Phụ thuộc:** T09, T10. **File dự kiến:** `src/ocr_server/app.py`, `src/ocr_server/uploads.py`, `tests/test_ocr_api_upload.py` (hai file sau mới). **Cỡ:** M.

**Evidence:** 10 API upload/health tests pass: auth, body cap trước multipart spool, format/MIME/bytes/pixels/truncated, JSON Construct, không log nội dung/key và cleanup. Wrapper chỉ gọi pipeline.

## T12 — Xử lý inference tuần tự cho demo

**Mô tả:** Một lock dùng chung trong một server worker, giữ model load-once; xử lý lỗi/busy rõ ràng. Không thêm executor/scheduler, queue hữu hạn, queue deadline, execution timeout hoặc degraded state machine.

**Tiêu chí nghiệm thu:**
- [x] Blocking fake model chứng minh chỉ một inference dùng model tại một thời điểm; request khác có thể bị từ chối busy 429 ngay, không có hàng chờ riêng.
- [x] Lock và workspace được nhả/dọn trong finally sau khi inference thực sự kết thúc, kể cả caller ngắt/chạm timeout; không mở GPU slot sớm.
- [x] Lỗi model có response rõ và không retry ngầm; docs nêu one worker, client timeout và restart runtime khi OOM/treo. Health chỉ readiness/device theo T10, không thêm quản lý trạng thái nâng cao.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_api_serialization.py tests/test_ocr_lifecycle.py -q`; dùng synchronization events, test busy/failure rồi request kế tiếp và slot còn giữ khi job vẫn chạy. Không sleep dài hoặc xây deadline scheduler để phục vụ test.
**Phụ thuộc:** T11. **File dự kiến:** `src/ocr_server/app.py`, `tests/test_ocr_api_serialization.py` (mới), `tests/test_ocr_lifecycle.py`. **Cỡ:** M.

**Evidence:** 15 API/lifecycle tests pass, full checkpoint E: 694 tests + 63 subtests (26.09s). Busy trả 429, lock giữ trong worker sau caller timeout và chỉ nhả khi inference xong; error recovery pass. Không queue/deadline scheduler. Còn một warning deprecation TestClient/httpx.

### Checkpoint E — API local

- [x] Health/upload/auth/limits/serialization/lifecycle pass với mock; API demo không lặp logic OCR.
- [x] Lock/finally giữ slot theo công việc đến lúc model dừng; không log nội dung/secret, không xây timeout scheduler.

## T15 — Hai preset Base và Base + SVTR

**Mô tả:** Chuẩn bị `base` và `base_svtr` để ablation OCR; không correction/mock LLM/E4 hoặc adapter VLM thứ hai. Không tái dùng nhãn E2 cũ cho nghĩa khác.

**Tiêu chí nghiệm thu:**
- [x] `base` chỉ HunyuanOCR Base, `base_svtr` thêm SVTR đối chứng; đổi preset không đổi prompt/resize/precision/generation của Hunyuan.
- [x] Giữ originals, timing từng stage, IDs/geometry, raw/fixed/repair/errors, model/weights/prompt/config revision; LoRA nhãn riêng, không default.
- [x] Có input/trace cần đánh giá CER/WER/Formula CER, bỏ sót region, latency về sau; không sinh metric chất lượng từ mock hoặc yêu cầu correction interface.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_presets.py -q`; cùng fixture qua hai preset, so Hunyuan input/config/output và kiểm SVTR call count 0 hoặc đúng số text regions.
**Phụ thuộc:** T09. **File dự kiến:** `examples/ocr_benchmark_presets.json`, `src/ocr_pipeline/presets.py`, `tests/test_ocr_presets.py` (mới). **Cỡ:** M.

**Evidence:** 3 preset/CLI tests pass. base/base_svtr chỉ đổi SVTR, cùng Hunyuan config/prompt, giữ originals/timings/hash và call counts. Không tạo LLM hoặc strong-VLM adapter/metric giả.

## T16 — Notebook triển khai chỉ điều phối runtime

**Mô tả:** Tạo `deploy_ocr_colab.ipynb` dùng source repo; tái dùng Drive archive/cache, bổ sung SVTR weights, secrets và tunnel demo.

**Tiêu chí nghiệm thu:**
- [x] Có đủ bước GPU → Drive → clone/checkout → dependencies → weights → env → server → tunnel → health → upload/check JSON; không có class/parser/inference/API logic chép vào notebook.
- [x] In HEAD/branch để kiểm source; hỗ trợ branch remote hoặc clone rồi fetch Git bundle local khi chưa push; không tự push hoặc tải weights vào Git.
- [x] Paths/tokens cấu hình lúc chạy, không ghi secret vào output được commit; có stop server/tunnel và cleanup artifacts; weights/cache checksum được kiểm.

**Kiểm chứng:** Đọc lại notebook JSON, compile code cells sau khi xử lý notebook magics; kiểm không chứa secret/output/model logic. Chạy thứ tự từ runtime sạch trong T17; notebook validation không thay smoke test thật.
**Phụ thuộc:** T02, T12. **File thực tế:** `notebooks/deploy_ocr_colab.ipynb`, `scripts/prepare_ocr_colab_weights.py`, `src/hunyuan_ocr/smoke.py`, `tests/test_ocr_deployment.py`. **Cỡ:** M (4 file code/test, không tính cập nhật tiến độ).

**Evidence:** 6 deployment/preset tests pass: ZIP cache checksums Hunyuan/SVTR, traversal refusal, source smoke report raw/precision/VRAM, notebook 14 cells syntax/no outputs/no copied OCR logic. Chưa chạy notebook trên Colab.

## T17 — Smoke test model thật trên Colab

**Pending:** chưa có runtime Colab GPU kết nối. Source smoke CLI và notebook đã sẵn sàng, không đánh dấu model thật/VRAM/formula separation đã kiểm. Tiếp tục T18/T19 local như plan cho phép.

**Mô tả:** Chạy notebook triển khai từ runtime sạch trên baseline Hunyoan đã chốt, xác minh model và HTTP bằng ảnh mẫu được phép sử dụng. Ghi evidence thực; không tự đổi prompt/config cũ để vượt lỗi.

**Tiêu chí nghiệm thu:**
- [ ] Ghi GPU/Python/packages/revisions, Transformers 5.13.0, PIL/default attention/dtype/device, timing/peak VRAM; server chạy từ đúng source checkout.
- [ ] Hai preset Base/Base+SVTR; ảnh tiếng Việt/formula/mixed/phân số/ma trận/hệ phương trình/ảnh lớn/EXIF kiểm reading order, không phân mảnh công thức, crop/LaTeX. Health/auth/upload, hai request load-once/tuần tự và cleanup chạy thực tế; parser repaired có raw/fixed/events.
- [ ] Evidence không chứa bài thi/secret ngoài ý muốn; thiếu GPU/Drive thì ghi chưa chạy và giữ mục pending, không công bố deploy verified. Nếu cần thay baseline, ghi phép thử so sánh/lý do trước khi thay.

**Kiểm chứng:** Chạy notebook triển khai từ đầu, gọi `/health` và `/ocr` qua localhost/tunnel, validate JSON và xem crop/overlay trong workspace tạm; kiểm ảnh tạm sau dừng. Thay code phát sinh phải chạy lại focused tests tương ứng. Không yêu cầu queue/deadline/degraded-health nâng cao.
**Phụ thuộc:** T16, T15. **File dự kiến:** `docs/ocr_refactor_validation.md`, `requirements-ocr-server.txt`, `examples/ocr_server_config.json` (hai file sau chỉ điều chỉnh sau khi có lý do/evidence, không tự đổi baseline bắt buộc). **Cỡ:** M.

### Checkpoint F — Presets và Colab

- [ ] Hai preset không phụ thuộc LLM; runtime mới chạy source Git/Bundle, không cần OCR logic trong notebook triển khai.
- [x] Model thật được ghi rõ chưa xác minh; T17/A-GPU giữ pending, không nhận mock thay evidence.

**Partial:** presets/source syntax/HTTP local đã kiểm; clone/start/tunnel/model Hunyuan trên Colab chưa có runtime để chạy.

## T18 — Hướng dẫn và kiến trúc cuối

**Mô tả:** Cập nhật tài liệu theo behavior cuối, phân biệt default pipeline mới và lệnh legacy benchmark. LLM thuộc branch sau, không là điều kiện hoàn thành OCR.

**Tiêu chí nghiệm thu:**
- [x] README có Python/CLI/FastAPI, config/env, server dependencies riêng, one-worker/load-once/xử lý tuần tự, error codes và Colab/Bundle; ghi rõ baseline Hunyoan thay notebook API cũ.
- [x] Architecture/Construct docs phản ánh policy mới/legacy, contract/geometry/raw/fixed/repair/ephemeral refs; MFR không default, guarded repair chỉ bật sau kiểm chứng.
- [x] Chỉ tài liệu hóa hai preset OCR; LLM và API nâng cao là backlog, không thêm module/schema/tests LLM hoặc hướng dẫn như đã triển khai.

**Kiểm chứng:** Chạy lệnh help/schema/import trong docs; đối chiếu ví dụ JSON/config/loader/prompt với source và notebook chuẩn. Không chạy lại model tốn kém khi chỉ sửa chữ không ảnh hưởng runtime.
**Phụ thuộc:** T15, T17 (hoặc ghi rõ evidence Colab pending). **File dự kiến:** `README.md`, `docs/architecture.md`, `docs/document_construct.md`, `docs/ocr_colab_deployment.md` (file cuối mới). **Cỡ:** M.

**Evidence:** README/architecture/Construct/Colab deployment đã cập nhật theo behavior thật; CLI/smoke/cache help và canonical validator pass; git diff --check pass. T17 và early GPU smoke pending được nêu rõ, không có LLM scope.

## T19 — Regression, review diff và bàn giao

**Mô tả:** Chạy checks cuối, rà phạm vi/secret/weights và lập báo cáo 10 mục theo yêu cầu. Chỉ commit phần liên quan sau khi checks có kết quả, giữ nguyên thay đổi ngoài scope.

**Tiêu chí nghiệm thu:**
- [x] Full suite, canonical contract validator, CLI/API smoke có kết quả thực; test mới mock không cần GPU/download, regression legacy còn nguyên.
- [x] Báo đủ branch, trước/sau, files, contract, quyết định, test, CLI/API/Colab, hạn chế; task chưa kiểm thực tế không đánh dấu xong.
- [x] Diff không có secrets/weights/notebook outputs nhạy cảm hoặc thay đổi ngoài scope; commit chọn lọc, không push/merge/xóa branch.

**Kiểm chứng:** `OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q`; `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`; `git diff --check`; xem `git diff` và `git diff --cached`, notebook source/output trước commit. Tổng hợp evidence T17, không giả lập lại số đo.
**Phụ thuộc:** T18. **File dự kiến:** `docs/ocr_refactor_validation.md` và cập nhật trạng thái `tasks/todo.md`. **Cỡ:** S.

**Evidence:** Final full suite: 704 tests + 63 subtests pass (29.38s), 1 TestClient/httpx warning. Canonical validator, pip check, source/notebook compile, scoped Ruff F/E9 pass. Uvicorn TCP + CLI replay pass; native BF16 mutation caught; real SVTR CPU 3/3 tensor parity pass. T17/A-GPU pending rõ ràng. Report đủ 10 mục và file inventory; không push/merge.

### Checkpoint cuối

- [x] Tất cả yêu cầu trong plan/spec được đối chiếu với evidence; gap được nêu cụ thể.
- [x] Người dùng đã chấp thuận kiến trúc/phạm vi và yêu cầu bắt đầu triển khai.
- [x] Không có task vượt 5 file mà chưa tách; không skip/xóa test hoặc giảm schema checks để vượt checkpoint.

## Backlog ngoài branch OCR

- **T13 cũ — Interface/schema LLM Correction:** chuyển sang branch đề xuất `feature/llm-correction-local`, lập kế hoạch riêng sau khi contract OCR ổn định. Không còn task/acceptance gate trong branch này.
- **T14 cũ — Validation/review LLM:** cùng branch LLM; giữ ràng buộc không đổi originals/ID/order/LaTeX và output ba trường của yêu cầu gốc làm đầu vào cho kế hoạch sau.
- **API nâng cao:** hàng chờ hữu hạn, queue/execution deadlines, supervisor, degraded-health và quản lý disconnect nâng cao chỉ xem xét sau demo. Demo vẫn phải giữ lock đến khi inference thật sự kết thúc.

## Follow-up — Dependencies Colab (theo lỗi runtime thực tế)

- [x] C01: requirements-colab.txt độc lập; snapshot/constraints, dry-run, chặn thay thư viện nền, Paddle CPU/GPU loại trừ nhau; tests cho conflict và không mutation khi dry-run thất bại.
- [x] C02: lựa chọn SVTR CPU/GPU ở runtime adapter; báo phiên bản thực, kiểm CUDA; giữ preprocessing/CTC/export contract; tensor parity theo thiết bị.
- [x] C03: notebook và README dùng luồng mới, pip check/import/CUDA/smoke trước server; regression local và commit chọn lọc, không push/merge.
- [ ] Colab GPU: dependency install/import/CUDA và inference Hunyuan/SVTR trên runtime thật; chưa có evidence, không đánh dấu hoàn thành.

C01 evidence: 11 focused installer tests pass; dry-run failure/replacement/cross-package conflict stop before mutation. Chưa chạy installer trên Colab; full dependency/CUDA/model checks vẫn pending.

C02 evidence: 52 focused tests pass; real SVTR CPU/Paddle 3.0.0 retained export parity 3/3, max_abs=0. GPU/Paddle 3.3.0 parity chưa chạy; notebook phải gate bằng smoke thực.

C03 evidence: full suite 723 tests + 63 subtests pass (46.92s), 1 existing TestClient/httpx deprecation warning; contract validator và notebook syntax/no-output pass. Requirements local không đổi. Trong venv tạm riêng: Python 3.13.1 + NumPy 2.5.5 + OpenCV 5.1.0.95 + Paddle CPU 3.3.0 + Requests 2.34.2 + Pillow 13.0.0 qua dry-run → install → pip check/import/matmul; SVTR retained export parity 3/3, max_abs=0, tolerance giữ nguyên. Không phải runtime Colab/Torch/Hunyuan GPU; GPU import/inference/VRAM vẫn pending.

## Follow-up — Colab thiếu Jedi trước cài

- [x] C04: thêm Jedi vào overlay Colab; ghi lỗi baseline, chỉ cho cài nếu toàn bộ prospective plan hợp lệ; giữ constraints foundation và pip check sau cài bắt buộc. Test tái hiện thiếu Jedi trước sửa, không cho unresolved conflict đi qua; requirements local giữ nguyên.

Evidence runtime từ người dùng: chỉ IPython 7.34.0 thiếu Jedi; chưa có dry-run hoặc installed.json, nên installer chưa thay đổi packages. GPU smoke vẫn pending.

C04 evidence: thiếu Jedi được tái hiện bằng 2 failing tests trước sửa; sau sửa 20 focused tests và full suite 726 tests + 63 subtests pass (44.79s, warning TestClient/httpx có sẵn). Dry-run thật trên Python 3.13.1 chỉ đề xuất Jedi 0.20.2 và Parso 0.8.8. Requirements local không đổi; Colab/model GPU smoke vẫn pending.

## Follow-up — Constraint NumPy và metadata trùng

- [x] C05: snapshot dùng active distribution theo importlib.metadata thay vì metadata xuất hiện cuối; kiểm NumPy import/version/path và Python 3.13 trước constraints. Stream/lưu log installer và đưa lỗi gốc vào traceback notebook. Giữ nguyên foundation và requirements local.

Evidence người dùng: Python 3.13/Torch 2.14.1+cu130/Torchvision 0.29.1+cu130, dry-run bị constraint NumPy 1.26.4 chặn. Đã tái hiện riêng lỗi snapshot chọn metadata cũ khi NumPy mới có ưu tiên cao hơn; người dùng sau đó xác nhận active metadata=import=2.4.6 tại /usr/local/lib/python3.13/dist-packages/numpy/__init__.py, chứng minh constraint 1.26.4 không phản ánh NumPy đang dùng. Không cần nâng NumPy hoặc tạo lại runtime này.

C05 evidence: 4 failing tests tái hiện snapshot metadata cũ, metadata/import mismatch, NumPy 1.26/Python 3.13 và traceback thiếu lỗi gốc; sau sửa 24 focused tests pass. Full suite 730 tests + 63 subtests pass (49.37s, 1 TestClient/httpx warning có sẵn); canonical contract và notebook syntax/no-output pass. Chưa chạy lại installer/model trên Colab sau bản sửa, GPU smoke vẫn pending.

## SVTR GPU worker V1 — Approved

- [ ] G01 (M): IPC/proxy và worker load-once; kiểm bytes/Unicode, timeout/crash,
  malformed response, secret/library environment và cleanup bằng process thật.
  Files: worker/proxy/protocol + tests. Verify: pytest tests/test_svtr_worker.py.
- [ ] G02 (S, sau G01): config chọn interpreter và pipeline adapter, CPU giữ nguyên;
  init failure cleanup. Files: config/pipeline + lifecycle tests. Verify focused tests.
- [ ] G03 (M, sau G01): installer venv không system packages, dry-run/lock/pip check;
  kernel + actual library + real model smoke. Files: helper/runtime + installer tests.
  Verify focused tests; GPU installation/kernel/parity pending nếu thiếu GPU.
- [ ] G04 (M, sau G02/G03): paired crop benchmark CPU/GPU và API timings/VRAM;
  tests identity/hash, agreement, metrics và unavailable telemetry. Files: benchmark,
  telemetry + tests. Verify focused tests; model GPU benchmark pending nếu thiếu GPU.
- [ ] G05 (M, sau G03/G04): notebook GPU mới điều phối source và CPU opt-in;
  gate smokes, optional benchmark, stop cleanup. Files: notebook/docs + checks.
  Verify notebook syntax/no-output and deployment tests.
- [ ] G06 (S, sau G05): full regression, contract, diff/mutation review và evidence;
  GPU installation/kernel/parity/VRAM/benchmark/API smoke pending nếu thiếu runtime.
  Files: validation report/task status. Không push/merge.

### Sửa lỗi worker/installer — 12/12/2026

- [x] Tái hiện 5 failing tests: response `status` sai kiểu làm thoát nhánh cleanup;
  installer thiếu inventory và chưa bảo toàn/kiểm chứng lock khi reuse venv.
- [x] Kiểm kiểu response trước membership check; lưu inventory/resolution theo venv,
  kiểm version/URL/SHA-256 sau install, giữ lock khi đổi thư mục evidence và từ chối drift.

Evidence: worker 9/9 tests, installer 8/8 tests; full suite **763 tests + 63 subtests
passed**, 1 warning TestClient/httpx có sẵn. Ba mutation trong bản sao tạm đều bị
tests bắt. Contract validator, source/notebook syntax/no-output và diff checks đạt.
Worker CPU chạy model thật: 3/3 tensor parity, max_abs=0, decoded text trùng;
crop thật status `ok`, process được reap sau close. GPU installation/kernel/parity,
library resolution/VRAM/benchmark/API smoke vẫn pending vì local không có CUDA GPU.

### Colab worker không tìm thấy driver — 13/12/2026

- [x] Tái hiện bằng failing test: worker dựng lại LD_LIBRARY_PATH nhưng bỏ sót
  `/usr/lib64-nvidia`, phù hợp lỗi người dùng `ImportError: libcuda.so.1` khi
  import Paddle GPU sau khi dependencies đã cài thành công.
- [x] Thêm đường dẫn driver Colab sau các library directories của venv; tiếp tục
  loại đường dẫn CUDA/cuDNN của kernel và toolkit stubs. Không đổi dependencies.

Evidence: 21 focused tests; full suite **764 tests + 63 subtests passed**, 1 warning
TestClient/httpx có sẵn; contract và diff checks đạt. Log người dùng xác nhận Hunyuan
generate trên GPU FP16, nhưng SVTR chưa qua import; cần cập nhật source và chạy
lại GPU smoke trên chính Colab để xác nhận import/kernel/parity/library isolation.

### Routing SVTR cho dòng có chữ ngoài công thức — 13/12/2026

- [x] Tái hiện việc bỏ sót `mixed` bằng 15 failing tests trước sửa; giữ classifier v2,
  mở rộng stage SVTR và benchmark crop/API sang `text`/`mixed` trên cùng crop bytes.
- [x] Kiểm Unicode, chữ trước/sau/giữa công thức, delimiter lỗi; công thức chỉ có
  số/dấu câu bên ngoài vẫn skip và không mở crop. Giữ Hunyuan/LaTeX/Construct.
- [x] Đồng bộ README, hướng dẫn SVTR/Colab, architecture, Construct và spec worker.

Evidence: 59 focused tests đạt trước bổ sung case benchmark failure; full suite cuối
**782 tests + 63 subtests passed**, 1 warning TestClient/httpx có sẵn. Contract CLI và
diff checks đạt. Mutation bỏ routing mixed trong bản sao tạm làm 10 cases thất bại,
5 formula cases vẫn đạt. `POST /ocr` với injected models trả 200, mixed/formula/mixed
có SVTR status ok/skipped/ok và giữ nội dung Construct. Deployment tests kiểm syntax/
no-output của cả hai notebook; notebook tiếp tục gọi module repo. GPU smoke trên
Colab cho revision mới chưa chạy; không suy OCR accuracy hoặc latency từ fake models.
