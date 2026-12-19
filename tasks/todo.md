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

## Chuẩn hóa JSON/LaTeX theo ngữ cảnh — triển khai local 13/12/2026

Phần tiếp theo mở rộng T03 theo yêu cầu mới, không thay hoặc đánh dấu hoàn tất
các mục GPU phía trên. Thiết kế và bảng quyết định:
[bổ sung trong plan.md](plan.md#bổ-sung-chuẩn-hóa-jsonlatex-không-phụ-thuộc-tên-lệnh--13122026).
**Đã triển khai theo yêu cầu thực hiện plan; local verified, GPU pending.** Không tạo thêm tracker
hoặc checklist trùng. Mỗi task viết test RED rồi sửa tối thiểu và kết thúc GREEN.

## N01 — Chuẩn hóa dollar-math không kiểm tra tên lệnh

**Mô tả:** Thay regex chọn text và whitelist bằng scanner có ngữ cảnh array/row,
quote và backslash; đưa đường `$…$`/`$$…$$` qua normalizer trước decode JSON.
Giữ nguyên API strict/guarded, baseline prompt và phần validation còn lại.

**Tiêu chí nghiệm thu:**
- [x] Tên lệnh bất kỳ và control symbol rõ ràng trong dollar-math được encode
  theo cùng quy tắc; `unknown`, `geqslantExtra`, `operatorname`, `myFutureMacro`
  không bị từ chối vì tên. Xóa `COMMANDS`, không thay bằng allowlist khác.
- [x] Chỉ sửa giá trị `row.text`; key, bbox, nested text, chuỗi chứa chữ `"text"`,
  văn bản ngoài math và các cặp backslash đã đúng giữ nguyên. Giữ quote boundary.
- [x] Golden expected literal độc lập và tests cũ chuyển theo behavior mới;
  strict vẫn từ chối raw cần repair, JSON/schema/geometry/truncation không bị nới.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_parser.py tests/test_hunyuan_adapter.py -q`.
Không có build riêng; kiểm import normalizer qua parser tests. So raw/fixed/decoded
trên corpus tổng hợp, không chạy model hoặc đưa bài thi vào Git.

**Phụ thuộc:** review thiết kế; T03 đã có. **Cỡ:** M, 4 file.
**File dự kiến:** `src/hunyuan_ocr/normalization.py` (mới),
`src/hunyuan_ocr/parser.py`, `tests/test_hunyuan_parser.py`,
`tests/fixtures/hunyuan_latex_normalization.json` (mới).

## N02 — Hoàn thiện delimiter và chính sách backslash mơ hồ

**Mô tả:** Mở cùng scanner sang `\(…\)`/`\[…\]`, mapping nguồn và các trường hợp
JSON escape hợp lệ trùng LaTeX theo bảng quyết định trong plan.

**Tiêu chí nghiệm thu:**
- [x] Cả bốn delimiter hỗ trợ raw singleton và cách encode đúng; literal dollar,
  nhiều span, Unicode tiếng Việt và math nhiều dòng không làm sai ranh giới.
  Sau decode, delimiter tương thích classifier v2 mà không đổi classifier.
- [x] Runs chẵn 2/4/6/8 không bị double escape; chạy normalization hai lần không
  đổi thêm. JSON quote/slash/Unicode và whitespace có precedence rõ, test riêng
  `nabla`/`nu`/`frac`/`text`/`underbrace` trước khi decode control escapes.
- [x] Runs lẻ mơ hồ từ 3, singleton cuối string, delimiter chưa đóng/mismatched,
  control/Unicode lỗi phải fail có raw; không chèn nội dung để salvage JSON.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_parser.py tests/test_line_classification.py -q`.
Dùng corpus delimiter để so normalizer/strict decoder/classifier; expected không
được tạo bằng normalizer.

**Phụ thuộc:** N01. **Cỡ:** M, tối đa 4 file như N01.

### Checkpoint A — Corpus chuẩn hóa và policy đã rõ

- [x] N01/N02 GREEN; không còn lookup tên lệnh trong production normalizer/parser.
- [x] Có bảng raw → fixed → decoded cho command mới, JSON escape đúng và ca lỗi;
  idempotence và sửa đúng phạm vi đều đạt, không thay prompt/model để vượt test.
- [x] Review chính sách JSON precedence, runs lẻ mơ hồ và bốn delimiter trước N03.

## N03 — Giữ provenance qua runtime, smoke và pipeline

**Mô tả:** Xác nhận cùng normalizer chạy ở model smoke và recognize của runtime;
raw/fixed/events đi qua artifact pipeline tới Construct mà không mất nội dung.

**Tiêu chí nghiệm thu:**
- [x] Fake generation có lệnh mới + text/formula/mixed đi qua smoke và runtime;
  strict/guarded cho kết quả đúng policy, model/prompt/generation config giữ nguyên.
- [x] Raw nguyên bản, fixed, parser mode và events giữ đúng; offset trỏ về ký tự
  raw gốc cả khi có fence/khoảng trắng/Unicode. Command trong event chỉ là metadata.
- [x] Construct giữ chữ/công thức, line IDs, thứ tự và bbox; lỗi parse vẫn có
  diagnostic thay vì document rỗng hoặc tự retry/fallback generation.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_runtime.py tests/test_ocr_deployment.py tests/test_ocr_pipeline.py -q`.
Dùng model/generation giả lập và các stage thật; ghi rõ đây không là kiểm GPU.

**Phụ thuộc:** N02 và Checkpoint A. **Cỡ:** M, tối đa 5 file.
**File dự kiến:** `src/hunyuan_ocr/runtime.py`, `src/hunyuan_ocr/smoke.py`,
`src/hunyuan_ocr/pipeline.py`, `tests/test_hunyuan_runtime.py`, `tests/test_ocr_pipeline.py`.
Chỉ sửa các entrypoint nếu tests chứng minh thiếu truyền provenance; không refactor
runtime chỉ để chạm đủ file.

## N04 — Corpus sinh và các input cố làm sai vùng sửa

**Mô tả:** Bổ sung kiểm invariant bằng dữ liệu tổng hợp có seed cố định, kiểm bộ
quét không quay về logic danh sách lệnh hay sửa ngoài vùng khi input bất thường.

**Tiêu chí nghiệm thu:**
- [x] Tên command mới sinh tại test time, JSON encode chuẩn và tổ hợp runs 1–8,
  delimiter/quote/Unicode kiểm preservation và idempotence; không thêm dependency.
- [x] Duplicate keys, nested object, quote chưa escape, array bị cắt, NaN/Inf,
  bbox sai và output truncated vẫn fail; lỗi/metadata không log nội dung hoặc key.
- [x] Input dài trong giới hạn hiện có xử lý bằng số lượt quét cố định, con trỏ
  tăng đơn điệu; không dùng regex có backtracking bùng nổ hoặc ngưỡng latency flaky.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_hunyuan_normalization_properties.py tests/test_hunyuan_parser.py tests/test_ocr_api_serialization.py -q`.
Review vòng quét để kiểm O(n); đảo một guard vùng sửa hoặc parity trong bản sao
tạm và chứng minh tests bắt được, luôn phục hồi source sau kiểm tra.

**Phụ thuộc:** N03. **Cỡ:** M, tối đa 4 file.
**File dự kiến:** `tests/test_hunyuan_normalization_properties.py` (mới),
`tests/test_ocr_api_serialization.py`, `src/hunyuan_ocr/normalization.py`,
`src/hunyuan_ocr/parser.py` nếu có lỗi tái hiện cần sửa.

### Checkpoint B — Tích hợp và các chốt kiểm tra còn tác dụng

- [x] Fake generation → runtime/smoke → Construct nhận lệnh mới mà không tra tên.
- [x] Raw/provenance, lỗi thật, schema và JSON chặt chẽ vẫn được bảo toàn.
- [x] Corpus/invariants/mutation bắt sai vùng sửa và double escape; không có skip,
  xóa assertion hoặc đổi tolerance để làm xanh.

## N05 — Đồng bộ notebook và hướng dẫn chạy demo

**Mô tả:** Thay mô tả whitelist bằng policy chuẩn hóa ngữ cảnh trong docs/notebook;
người chạy Colab cập nhật source/config rồi chạy lại smoke bằng cell nhận diện rõ.

**Tiêu chí nghiệm thu:**
- [x] Notebook GPU tiếp tục dùng `guarded`, không chứa bản sao logic parser,
  giữ gate Hunyuan/SVTR và output rỗng trong file; không đổi dependencies/weights.
- [x] Smoke lấy config từ notebook xử lý một command tự tạo chưa từng có fixture
  trước đó; invalid/truncated vẫn chặn server và không thay prompt.
- [x] Docs nêu JSON precedence, delimiters, idempotence, giới hạn runs mơ hồ và
  cách xem raw/fixed/events; không còn hướng dẫn phải thêm tên lệnh mới vào code.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_deployment.py -q`;
kiểm cú pháp/no-output notebook bằng tests, đối chiếu hướng dẫn với source từng cell.

**Phụ thuộc:** N04 và Checkpoint B. **Cỡ:** M, 5 file.
**File dự kiến:** `notebooks/deploy_ocr_colab_svtr_gpu.ipynb`,
`tests/test_ocr_deployment.py`, `README.md`, `docs/architecture.md`,
`docs/ocr_colab_deployment.md`.

## N06 — Regression và bàn giao evidence

**Mô tả:** Kiểm lại toàn pipeline, ghi kết quả thật và các phần chưa chạy; không
biến unit/fake tests thành bằng chứng inference GPU hoặc độ chính xác OCR.

**Tiêu chí nghiệm thu:**
- [x] Full suite, contract CLI và diff checks đạt; review diff không có whitelist
  trá hình, regression hoặc sửa file ngoài scope. Ghi tổng tests và limits thực tế.
- [x] Nếu có Colab, chạy lại cell **Model smoke gates**, server/POST ảnh và capture
  nhiều ảnh với command mới, kiểm raw/fixed/events. Nếu chưa có runtime thì ghi
  GPU/API smoke pending; không bỏ assertion hoặc tự tick các task GPU cũ.
- [x] Chỉ commit file liên quan nếu triển khai được duyệt; không đưa log bài thi,
  `.env`, weights/artifacts hoặc thay đổi sẵn có ngoài scope vào commit.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/ -q`;
`.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`;
`git diff --check`. Evidence model thật cần do Colab thực hiện riêng.

**Phụ thuộc:** N05. **Cỡ:** S cho evidence; sửa lỗi phát hiện thêm theo slice riêng.
**File dự kiến:** `docs/ocr_refactor_validation.md`, cập nhật trạng thái N01–N06 ở
`tasks/todo.md`; chỉ ghi ngày/lệnh/kết quả, không ghi dữ liệu bài thi nhạy cảm.

### Checkpoint cuối — Chuẩn hóa không lệ thuộc lệnh

- [x] N01–N06 được kiểm chứng; thay tên command trong input không đòi đổi code.
- [x] Các quyết định theo ngữ cảnh/encoding được review; không hứa suy ra ý định
  từ mọi output mơ hồ, không tuyên bố LaTeX đúng toán học chỉ vì JSON đã parse.
- [x] Bàn giao revision, lệnh chạy và trạng thái Colab thật; plan/checklist cũ
  không bị ghi đè, tiến độ không liên quan giữ nguyên.

## Giữ tiến độ và phục hồi OCR — triển khai local 13/12/2026

Thiết kế: [phần phục hồi trong plan.md](plan.md). **R01–R10 đã triển khai và kiểm chứng local**;
N01–N06 vẫn phụ trách normalizer, không nhân bản hoặc tự đánh dấu xong.
Mỗi task viết RED trước sửa, kết thúc focused tests GREEN. Chỉ tạo file mới khi
cần cho slice; không có build riêng, dùng pytest/schema/import/contract checks.
Source/prompt/weights/DeepSeek contract và tiến độ GPU cũ giữ nguyên trừ thay đổi
được nêu rõ trong từng task. Task R05–R07 mở rộng non-goals lifecycle V1 cũ và
cần review kiến trúc trước tích hợp, không suy là spec worker đã duyệt từ trước.

## R01 — Giữ kết quả từng ảnh khi capture chưa hoàn tất

**Mô tả:** Thêm progress contract và `capture_exam_run()` trả report complete/
partial/blocked; chuyển orchestration sang lưu từng response hợp lệ thay vì xóa
cả thư mục khi gặp lỗi một ảnh. Wrapper `capture_exam()` cũ chỉ trả Path khi đủ bài.

**Tiêu chí nghiệm thu:**
- [x] Progress schema có đủ inventory/thứ tự/hash/trạng thái/attempts; response
  nguyên bản được ghi atomic, progress cập nhật atomic sau đó; không lưu key/ảnh.
- [x] Ảnh 1 thành công, ảnh 2 trả lỗi cục bộ, ảnh 3 vẫn được gửi và lưu. Chỉ tạo
  `exam-input.json` khi tất cả ảnh hợp lệ; partial có progress và lỗi ảnh, không
  rollback JSON thành công hoặc giả document đầy đủ.
- [x] Lỗi chung auth/storage block run có progress; wrapper cũ báo incomplete
  có tham chiếu progress và giữ files. Không sửa/xóa thư mục không có ownership.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_correction_notebooks.py tests/test_capture_progress.py -q`.
Đổi tests rollback sang preservation có chủ đích; giữ tests không công bố
manifest thiếu trang, không overwrite thư mục khác hoặc leak key vào lỗi.
**Phụ thuộc:** review phần phục hồi trong plan. **Cỡ:** M, 5 file.
**File dự kiến:** `src/llm_correction/capture.py`, `src/llm_correction/capture_progress.py`
(mới), `schemas/exam_capture.schema.json` (mới), `tests/test_capture_progress.py`
(mới), `tests/test_correction_notebooks.py`.

## R02 — Resume đúng ảnh còn thiếu

**Mô tả:** Cho mở lại run được sở hữu, kiểm input và tận dụng response đã lưu;
không cần gửi lại ảnh thành công sau exception hoặc capture process chết.

**Tiêu chí nghiệm thu:**
- [x] Resume opt-in kiểm marker/schema/document ID/thứ tự/hash trước HTTP;
  response thành công được hash/schema validate rồi skip, không overwrite hoặc
  trộn input/config khác. Có khóa độc quyền run trên Colab/Linux.
- [x] Real capture process chết trước/sau atomic publish không làm mất JSON;
  response đã ghi nhưng progress chưa cập nhật được nhận lại, không gọi OCR lần hai.
- [x] `running` sau crash trở thành unknown_outcome; không tự POST lại. Ảnh
  failed/unknown chỉ chạy lại theo resume explicit khi server idle. Complete sau
  resume xuất manifest có thứ tự gốc, tương thích `load_exam()` hiện tại.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_capture_resume.py tests/test_capture_progress.py tests/test_llm_correction_inputs.py -q`.
Tests dùng process thật bị terminate và output tree tạm, không chỉ mock exception.
**Phụ thuộc:** R01. **Cỡ:** M, 4 file.
**File dự kiến:** `src/llm_correction/capture.py`, `src/llm_correction/capture_progress.py`,
`tests/test_capture_resume.py` (mới), `tests/test_capture_progress.py`.

### Checkpoint phục hồi A — Không mất công việc đã làm

- [x] Chuỗi success/failure/success giữ cả hai response đúng thứ tự và lỗi ở giữa.
- [x] Resume chỉ gọi ảnh được yêu cầu chạy lại; input đổi/tamper/concurrent run bị chặn.
- [x] Không có `exam-input.json` giả hoàn chỉnh, không sửa contract DeepSeek để nuốt thiếu trang.

## R03 — Chờ HTTP có giới hạn và xử lý kết quả chưa rõ

**Mô tả:** Tách chính sách lỗi transport khỏi vòng lưu ảnh; quyết định rõ ảnh nào
failed, trường hợp nào block và request nào được phép gửi lại mà chưa chạy inference.

**Tiêu chí nghiệm thu:**
- [x] HTTP 400/413/415/500/502 là lỗi ảnh; 401/403 block; 429/503 chỉ retry khi
  response xác nhận chưa nhận job, backoff 2 s và dùng chung budget chờ 600 s/ảnh.
- [x] Read timeout/reset/mất kết nối sau gửi là unknown_outcome, không retry mù;
  nếu chưa có health xác nhận idle thì giữ progress và pause. Trạng thái busy/
  recovering được kiểm bằng response, không coi HTTP 200 bất kỳ là idle.
- [x] Error JSON/raw response bounded được lưu không chứa Authorization/secrets;
  lỗi ghi kết quả dừng inference mới. Preflight kiểm ảnh có lỗi metadata rõ ràng
  trước khi gửi, nhưng vẫn ghi từng ảnh lỗi thay vì hủy cả bài.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_capture_transport.py tests/test_capture_progress.py -q`.
Fake clock/HTTP cho budget; không sleep nhiều phút hoặc gọi server công khai.
**Phụ thuộc:** R02; behavior health thực được nối ở R07/R08. **Cỡ:** M, 4 file.
**File dự kiến:** `src/llm_correction/capture.py`, `src/llm_correction/capture_transport.py`
(mới), `tests/test_capture_transport.py` (mới), `tests/test_capture_progress.py`.

## R04 — SVTR unavailable không làm mất Hunyuan

**Mô tả:** Đọc lifecycle thực của worker, giảm lỗi lặp từng region, cho phục hồi
có giới hạn tại ranh giới ảnh và trả health không báo ready giả.

**Tiêu chí nghiệm thu:**
- [x] Worker crash/channel đóng → Hunyuan vẫn có Document Construct hợp lệ với
  warning và SVTR unavailable; không IPC lỗi lặp mọi dòng, không fallback CPU/model.
- [x] `/health` có activity và readiness từng model; closed worker không báo
  SVTR ready. Degraded còn phục vụ Hunyuan được phân biệt với recovering/unavailable;
  giữ `status=ready/not_ready` cũ, thêm activity/degraded/reason code. Health
  không đợi inference đang giữ lock để trả kết quả.
- [x] Tối đa 1 lần phục hồi SVTR/vòng đời pipeline, chỉ giữa hai ảnh, cùng config;
  không rerun Hunyuan hoặc retry trên từng region. Startup/smoke sai vẫn chặn.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_svtr_worker.py tests/test_ocr_lifecycle.py tests/test_ocr_api_health.py tests/test_ocr_pipeline.py -q`.
Dùng worker subprocess thật với fake model; death/close/restart budget và recovery
failure có tests, không tuyên bố kiểm CUDA từ các fake này.
**Phụ thuộc:** R03. **Cỡ:** M, tối đa 5 file.
**File dự kiến:** `src/svtr/worker_proxy.py`, `src/ocr_pipeline/pipeline.py`,
`src/ocr_server/app.py`, `tests/test_svtr_worker.py`, `tests/test_ocr_api_health.py`.
Tận dụng policy tolerate-region-errors đã có, không refactor SVTR stage không cần thiết.

### Checkpoint phục hồi B — Lỗi có phạm vi và trạng thái thật

- [x] Parser theo N01–N04 đã qua checkpoint riêng; R03/R04 không che lỗi JSON thật.
- [x] 429/503 có budget; unknown outcomes không bị tự chạy lại, auth/disk block rõ.
- [x] SVTR down vẫn giữ Hunyuan/warning, health phản ánh đúng; review lifecycle mới.

## R05 — OCR process dùng lại và giao tiếp riêng

**Mô tả:** Tạo adapter cho process OCR giữ model load-once, là nền để enforce
deadline; chưa thay default FastAPI ở slice này. Giữ CLI/Python API in-process.

**Tiêu chí nghiệm thu:**
- [x] Process mới load pipeline một lần và xử lý nhiều ảnh tuần tự; parent không
  import/load Torch/Paddle. JSON frame private có ID/version/size bound, không pickle.
- [x] Tái dùng codec frame hiện có qua module chung, SVTR protocol vẫn tương thích;
  không truyền API/tunnel secrets vào child, không mở endpoint/service bên ngoài.
- [x] Startup lỗi/IPC hỏng/close nhiều lần dọn process hữu hạn; child không sống
  mồ côi sau parent chết. Contract success/error/describe giống runner hiện tại.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_server_process.py tests/test_svtr_worker.py tests/test_ocr_lifecycle.py -q`.
Real subprocess với fake model; kiểm load count, bytes/hash, malformed frames và cleanup.
**Phụ thuộc:** R04 và checkpoint B. **Cỡ:** M, 5 file.
**File dự kiến:** `src/ocr_server/pipeline_process.py` (mới),
`src/ocr_server/pipeline_worker.py` (mới), `src/contracts/ipc.py` (mới),
`src/svtr/worker_protocol.py` (giữ exports/protocol qua codec chung),
`tests/test_ocr_server_process.py` (mới).

## R06 — Deadline kết thúc được job treo

**Mô tả:** Giám sát deadline bằng monotonic, sở hữu workspace và xử lý toàn bộ
process tree trước khi cho GPU slot nhận ảnh khác; không dùng cancel thread làm recovery.

**Tiêu chí nghiệm thu:**
- [x] Budget config validate rõ: startup/recovery 360 s, job 480 s, cleanup 5 s;
  hang/crash được terminate/kill/reap cả OCR child và SVTR descendant đã xác minh
  ownership. Không overlap process/model hoặc nhả slot trước khi cleanup xác nhận.
- [x] Mỗi job có temp root thuộc supervisor; forced kill vẫn dọn đúng root có
  marker, không xóa directory ngoài ownership. Public artifact metadata giữ ephemeral.
- [x] Reload toàn pipeline tối đa 1 lần/vòng đời parent; không tự retry ảnh lỗi.
  Nếu chưa xác nhận child cũ đã chết hoặc recovery fail, báo unavailable và giữ
  tiến độ thay vì spawn thêm. Không thay prompt/device/weights để vượt lỗi.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_server_process.py tests/test_ocr_lifecycle.py -q`.
Real process hang/crash/descendant và fake timeout ngắn; kiểm process đã reap,
workspace cleanup, không còn descendant, restart budget và job kế tiếp.
**Phụ thuộc:** R05. **Cỡ:** M, 5 file.
**File dự kiến:** `src/ocr_server/pipeline_process.py`, `src/ocr_server/pipeline_worker.py`,
`src/ocr_pipeline/pipeline.py` (temp workspace parent tùy chọn),
`src/ocr_pipeline/config.py` (budget server), `tests/test_ocr_server_process.py`.

### Checkpoint phục hồi C — Deadline không chỉ là timeout phía client

- [x] Child treo → cleanup xác nhận → không model/job overlap; startup/restart cũng bounded.
- [x] CLI in-process và SVTR protocol giữ tương thích, không leak secrets/process/temp files.
- [x] Review trước khi bật supervisor trong API: scope này mở rộng non-goals V1,
  GPU lifecycle thực phải kiểm lại trên Colab, không đánh đồng với fake subprocess.

## R07 — FastAPI dùng supervisor và health phục hồi

**Mô tả:** Đưa process adapter vào factory production, giữ upload/auth/response
contract và một GPU slot; expose lifecycle để capture biết có thể gửi ảnh tiếp hay chưa.

**Tiêu chí nghiệm thu:**
- [x] Production API dùng supervisor, dependency injection test vẫn rõ ràng;
  HTTP 200 giữ Document Construct, lỗi 503/504 dùng envelope hiện có. 401 và giới
  hạn upload không đổi; không có fallback inline khi supervisor startup lỗi.
- [x] Parent health trả lời được khi child busy/hang/recovering, readiness không
  lấy từ config tĩnh; SVTR unavailable nhưng Hunyuan còn phục vụ là degraded.
- [x] Client disconnect không nhả slot sớm; deadline chỉ cho job mới sau cleanup.
  Request khi busy/recovering bị từ chối trước inference, giúp retry policy biết
  chưa nhận job. Không tạo queue hoặc job-result cache/server retention mới.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_ocr_api_health.py tests/test_ocr_api_upload.py tests/test_ocr_api_serialization.py tests/test_ocr_server_process.py -q`.
Kiểm HTTP/lifecycle bằng server real localhost + fake child trong tests tích hợp.
**Phụ thuộc:** R06 và checkpoint C. **Cỡ:** M, 5 file.
**File dự kiến:** `src/ocr_server/app.py`, `tests/test_ocr_api_health.py`,
`tests/test_ocr_api_upload.py`, `tests/test_ocr_api_serialization.py`,
`examples/ocr_server_config.json`.

## R08 — Notebook xuất kết quả và resume khi có ảnh lỗi

**Mô tả:** Dùng capture report mới, hiển thị ảnh thành công/lỗi/chưa rõ, tải ZIP
ngay cả khi chưa đủ bài và cho chọn resume trên output cũ mà không đoán thứ tự ảnh.

**Tiêu chí nghiệm thu:**
- [x] POST demo với mixed/formula-only hoặc SVTR region failure hiển thị coverage/
  warning, không assert cả cell thất bại khi tài liệu hợp lệ. Hunyuan/SVTR model
  smoke/startup gates vẫn giữ; parser lỗi thật không được báo success.
- [x] Capture in bảng progress/counts và tải ZIP complete/partial/blocked sau
  lỗi cục bộ hoặc ngắt có kiểm soát; không chỉ tạo ZIP ở đường thành công. Có thao
  tác new run/resume rõ, giữ output identity và thứ tự trang qua các lần chạy.
- [x] Chờ idle/recovery theo health mới trước ảnh tiếp sau timeout, không tự gửi
  lại ảnh unknown. Client read 600 s và wait budget không bị reset trong loop;
  không cần sửa code thư mục mỗi lần chạy lại notebook.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_correction_notebooks.py tests/test_capture_resume.py tests/test_capture_transport.py tests/test_ocr_deployment.py -q`.
Execute notebook cells với fake transport, kiểm ZIP contents, schema và no-output.
**Phụ thuộc:** R07, N05; R01–R03 là helper đã có. **Cỡ:** M, tối đa 5 file.
**File dự kiến:** `notebooks/deploy_ocr_colab_svtr_gpu.ipynb`,
`tests/test_correction_notebooks.py`, `src/llm_correction/capture.py`,
`src/llm_correction/capture_transport.py`, `tests/test_capture_resume.py`.

### Checkpoint phục hồi D — Luồng notebook chạy hết phần có thể xử lý

- [x] Success/failure/success → partial ZIP có 2 JSON và lỗi giữa, không mất inventory.
- [x] Resume → chỉ chạy phần được chọn, complete mới có manifest dùng cho DeepSeek.
- [x] Mixed/formula/SVTR warning không chặn demo hợp lệ; timeout/health không gây gửi trùng.

## R09 — Hướng dẫn vận hành và giới hạn phục hồi

**Mô tả:** Đồng bộ tài liệu theo contract progress, retry và supervisor mới, phân
biệt sửa lỗi ảnh với việc tạo lại runtime khi GPU/driver không còn hoạt động.

**Tiêu chí nghiệm thu:**
- [x] Docs có bảng complete/partial/blocked, các trạng thái ảnh, file nào tải/
  giữ và cách resume; DeepSeek chỉ đọc manifest complete, không xuất thiếu trang ngầm.
- [x] Nêu rõ deadline/restart budgets, 429/503/504, unknown outcomes và không
  exactly-once qua đứt mạng; chỉ dẫn đúng cell theo tiêu đề/dòng code, không cần đếm.
- [x] Ghi scope supervisor/restart mở rộng spec V1, privacy/cleanup và các ca
  cần runtime mới. Không đưa key/ảnh/weights vào Git, không công bố GPU verified từ mock.

**Kiểm chứng:** Đối chiếu prose với defaults/source, schema/example progress và
code cells; kiểm liên kết nội bộ và `git diff --check`. Không cần tests cho prose.
**Phụ thuộc:** R08. **Cỡ:** M, 5 file.
**File dự kiến:** `README.md`, `docs/architecture.md`, `docs/ocr_colab_deployment.md`,
`docs/deepseek_document.md`, `tasks/spec-svtr-gpu-worker.md` (addendum phạm vi đã được review).

## R10 — Fault matrix toàn luồng và evidence bàn giao

**Mô tả:** Chạy các kịch bản từng làm dừng nửa chừng trên cùng luồng capture/API/
child pipeline; ghi kết quả tests và Colab thật tách biệt.

**Tiêu chí nghiệm thu:**
- [x] Fault matrix trong plan có tests, gồm kill capture thật, lỗi ảnh thứ hai,
  malformed JSON/truncation, SVTR chết, busy/timeout, disk/auth, child hang và
  recovery fail. Không mất response đã lưu hoặc công bố complete sai.
- [x] Full suite/contract/diff/mutation review đạt; cập nhật tests policy cũ có
  lý do, không xóa/skip guard. N06 có thể dùng cùng full run tại cùng revision.
- [x] Colab thật nếu có: load-once, FP16/BF16, SVTR GPU/library/parity, memory
  cleanup/reload, ảnh nhiều trang và partial→resume. Không có runtime thì giữ
  GPU pending; bàn giao revision, phần chưa làm và điều kiện phục hồi thực tế.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/ -q`;
`.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`;
`git diff --check`. Process/HTTP integration dùng localhost, không API bên ngoài.
**Phụ thuộc:** R09, N05. Chốt N06 bằng cùng full-suite run sau khi thêm tests R10,
không dùng kết quả trước revision có tests cuối. **Cỡ:** M, tối đa 3 file evidence/tests.
**File dự kiến:** `tests/test_ocr_recovery_integration.py` (mới),
`docs/ocr_refactor_validation.md`, cập nhật trạng thái `tasks/todo.md`.

### Checkpoint cuối — Không mất kết quả khi lỗi giữa bài

- [x] R01–R10 + N01–N06 có evidence; lỗi cục bộ tiếp tục, lỗi chung pause có progress.
- [x] Không hứa chữa được GPU/runtime đã chết; resume cần input còn nguyên và output đã lưu/tải về.
- [x] Source/contract/CLI tương thích đã kiểm, các mục GPU cũ chưa có evidence không tự tick.

### Evidence thực hiện 13/12/2026

N01–N06 và R01–R10 hoàn tất phần local. Full suite **1.137 tests +65 subtests pass (78,70s)**, một warning TestClient/httpx đã có; contract CLI và git diff --check đạt. Kiểm thử thực HTTP localhost → supervisor → OCR stages dùng synthetic generation: ảnh2 lỗi, ảnh1/3 còn nguyên, resume chỉ gửi ảnh2; deadline504 rồi xử lý ảnh3 bằng process thay thế. Notebook cells execute với partial ZIP/resume, raw/fixed/events giữ qua Construct.

Review thêm đã sửa: fingerprint bỏ lifecycle availability/PID/loading; succeeded bắt buộc hash; health streaming có deadline tổng; valid JSON backslash pairs/delimiter và Unicode controls; registry child/PID/start time sau owner crash; OOM recycle; idle SVTR death; storage/cleanup lỗi không giữ lock hoặc reload chồng. Ba mutation (scope row.text, complete guard, reload budget) đều làm regression test fail; đã khôi phục source trước full run.

Điều chỉnh file dự kiến: corpus golden/invariants dùng literals độc lập trong test thay file fixture JSON mới; provenance runtime/Construct đã có nên tái dùng, bổ sung integration assertions. Thêm module nhỏ contracts/process_ownership.py cho đăng ký SVTR con trước inference để cleanup sau owner crash có căn cứ; không thêm dependency.

**GPU Colab vẫn pending:** CUDA model thật, library/parity, memory cleanup/reload và multi-image GPU demo chưa có runtime để chạy. Các checkbox GPU của kế hoạch cũ phía trên giữ nguyên. Checkbox điều kiện “nếu có runtime, nếu không ghi pending” trong N06/R10 xác nhận đã ghi giới hạn này, không xác nhận GPU hoạt động.

Kiểm chứng cuối trên checkout sạch của source revision `14482c4`: 1.137 tests +65 subtests pass (78,70s), không dùng thay đổi notebook cũ hoặc files chưa commit trong máy người dùng. Report notebook hiển thị index/tên/trạng thái/error code từng ảnh. `.env` không được đọc hoặc đưa vào Git.

## Hoàn thành local → Colab → document.md — 14/12/2026

Kế hoạch: [plan.md](plan.md#kế-hoạch-hoàn-thành-local--colab--documentmd--14122026).
E01/E03–E06 và E08 hoàn tất phần local/tài liệu. E02/E07 chờ người dùng kiểm
thật theo yêu cầu mới; giữ nguyên checkbox GPU cũ. Evidence:
[exam_pipeline_validation.md](../docs/exam_pipeline_validation.md).

## E01 — Chốt source có thể đưa lên Colab

**Mô tả:** Chốt baseline cho notebook Run all và local runner, bảo toàn working
tree hiện tại và chọn đường chuyển source bằng commit/bundle khi thực thi.

**Tiêu chí nghiệm thu:**
- [x] Inventory nêu rõ tracked/untracked, branch/revision, notebook Run all/tests mới; không đưa thay đổi ngoài scope vào commit.
- [x] Chuẩn bị source/Run all đã commit và Git bundle để checkout đúng revision; xác nhận trên Colab thật thuộc E02. Không tự push/merge.
- [x] Baseline local CLI/tests notebook đạt; lỗi phát hiện được ghi hoặc sửa bằng task nhỏ riêng, không giảm smoke gates.

**Kiểm chứng:** `git status --short`, `git rev-parse HEAD` ở hai môi trường;
`.venv/bin/python -m pytest tests/test_svtr_run_all_notebook.py tests/test_ocr_deployment.py tests/test_correction_notebooks.py -q`;
`--help` của `src.llm_correction` và `src.document_export`.
**Phụ thuộc:** Không. **Cỡ:** S, 2–3 file.
**File dự kiến:** notebook Run all nếu cần chốt revision, `docs/ocr_refactor_validation.md`, checklist này.

## E02 — Xác minh API Colab từ máy local

**Mô tả:** Kiểm rủi ro GPU thật sớm bằng notebook Run all trên runtime sạch.

**Tiêu chí nghiệm thu:**
- [ ] Installer/constraints/pip check đạt, Hunyuan inference và SVTR GPU library/kernel/parity smoke đạt với baseline hiện có.
- [ ] Server một worker và HTTPS tunnel đạt API READY; local gửi một PNG/JPEG thật, nhận Document Construct hợp lệ, giữ nguyên response bytes.
- [ ] Lưu revision, GPU/device/precision, versions/config hashes, timing/VRAM và reports; xem text/formula trên ảnh thật, không chỉ smoke tổng hợp.

**Kiểm chứng:** Chạy notebook `ocr_colab_svtr_gpu_run_all.ipynb`; đọc
`/content/ocr-smoke.json`, `/content/ocr-svtr-smoke.json` và dependency reports;
GET health và POST `/ocr` từ local. Không có runtime thì giữ task unchecked.
**Phụ thuộc:** E01. **Cỡ:** S, 1–2 file evidence.
**File dự kiến:** `docs/ocr_refactor_validation.md`, checklist này; raw reports nằm ngoài Git nếu chứa dữ liệu riêng.

### Checkpoint E-A — Source và kết nối thật

- [ ] E01–E02 đạt; revision đúng, request local qua tunnel thật thành công.
- [x] E02 pending: endpoint đầu phiên 404, người dùng hoãn kiểm thật; tiếp tục E03–E06 và bàn giao docs.

## E03 — Capture một đề từ ảnh local

**Mô tả:** Thêm CLI mỏng `src.exam_pipeline`, nhận danh sách ảnh theo thứ tự và
gọi `capture_exam_run()` hiện có; slice đầu chỉ hoàn tất đường ảnh → manifest.

**Tiêu chí nghiệm thu:**
- [x] Nhận `--images`, `--document-id`, `--output-dir`; kiểm file/order/basename trùng và giới hạn trước request; cấu hình `.env`/environment không in key.
- [x] Chuyển URL `/ocr` thành origin đúng contract capture; gửi tuần tự, giữ response bytes/hash và progress; chỉ có manifest khi đủ ảnh.
- [x] Partial/blocked trả lỗi có đường dẫn progress, giữ kết quả đã lưu; import runner không kéo model/GPU dependencies.

**Kiểm chứng:** Viết test hành vi trước; dự kiến
`.venv/bin/python -m pytest tests/test_exam_pipeline.py tests/test_capture_progress.py tests/test_capture_transport.py -q`;
CLI `--help` và local fake HTTP server kiểm multipart/Bearer/order/bytes.
**Phụ thuộc:** E01; E02 ưu tiên trước nếu có runtime. **Cỡ:** M, 3–4 file.
**File dự kiến:** `src/exam_pipeline/__init__.py`, `__main__.py`, `pipeline.py`, `tests/test_exam_pipeline.py`.

## E04 — Xuất Markdown bằng một lệnh local

**Mô tả:** Sau capture complete, runner nối Python APIs correction và export;
không thay prompt, guard hoặc renderer.

**Tiêu chí nghiệm thu:**
- [x] Hai ảnh → một manifest → corrected.json → đúng một document.md; source originals, số/công thức và thứ tự giữ nguyên.
- [x] Stage có artifact hợp lệ và warning vẫn được export; runner trả 0/2/1 theo plan, summary chứa trạng thái/đường dẫn/provenance, không chứa key.
- [x] OCR thiếu ảnh không gọi DeepSeek/export; config/output lỗi không ghi đè và không công bố file Markdown nửa chừng; correction/export CLI cũ còn dùng được.

**Kiểm chứng:** Tests với fake OCR/DeepSeek qua ranh giới HTTP, golden Markdown
độc lập; `.venv/bin/python -m pytest tests/test_exam_pipeline.py tests/test_llm_correction_pipeline.py tests/test_document_export.py -q`.
**Phụ thuộc:** E03. **Cỡ:** M, 3–4 file.
**File dự kiến:** runner `pipeline.py`, `__main__.py`, `tests/test_exam_pipeline.py`, fixture nhỏ nếu cần.

### Checkpoint E-B — Luồng local hoàn chỉnh offline

- [x] Một lệnh local trên hai ảnh synthetic sinh JSON/Markdown đúng expected, dùng transports giả lập.
- [x] Partial OCR bị chặn trước correction; warning hợp lệ vẫn xuất Markdown và exit 2.

## E05 — Tiếp tục run mà không lặp công việc đã lưu

**Mô tả:** Tái dùng resume OCR và thêm kiểm soát ở ranh giới correction/export,
đặc biệt trường hợp API đã nhận nhưng process local bị ngắt.

**Tiêu chí nghiệm thu:**
- [x] `--resume` kiểm ownership/order/bytes/hash/model-config, bỏ qua OCR succeeded; `--retry-failed` mới xét gửi lại failed/unknown sau health idle.
- [x] Corrected/Markdown đã tồn tại chỉ được dùng lại khi validation và provenance/hash khớp nguồn; output khác bị từ chối; runner lock ngăn hai process cùng điều phối một run.
- [x] Correction đã bắt đầu nhưng chưa lưu kết quả cần cờ `--retry-correction`; không tự lặp request có phí. Export lại từ corrected hợp lệ không cần Colab/DeepSeek, dùng CLI export sẵn có. Resume từ OCR partial chưa correction chỉ gọi lần đầu khi đủ ảnh.

**Kiểm chứng:** Fault tests ở trước/sau ghi OCR/corrected/Markdown; đếm request
OCR/DeepSeek, hai process tranh run, changed input/hash/config và existing output;
`.venv/bin/python -m pytest tests/test_exam_pipeline.py tests/test_capture_resume.py -q`.
**Phụ thuộc:** E04. **Cỡ:** M, 3–4 file.
**File dự kiến:** runner `pipeline.py`, module `state.py` nếu cần, `__main__.py`, `tests/test_exam_pipeline.py`.

## E06 — Kiểm chứng lỗi và regression toàn luồng local

**Mô tả:** Hoàn tất integration tests tại ranh giới mới của runner, tái dùng
fault coverage parser/supervisor/capture đã có.

**Tiêu chí nghiệm thu:**
- [x] Có test local HTTP → capture → correction → export; ảnh 2 lỗi/ảnh 1 và 3 còn nguyên, resume không gửi trùng; 401/429/503/504/timeout theo policy hiện có.
- [x] Correction fallback/invalid edits, thiếu key, Unicode/math nhiều trang, output I/O và interrupt không làm mất JSON/giả complete; expected độc lập với renderer.
- [x] Focused tests, full suite, canonical contract và diff checks đạt trên source bàn giao; không bỏ/skip tests hay giảm tolerance/schema checks.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_exam_pipeline.py -q`;
`OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q`;
`.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`;
`git diff --check`. Chỉ broad-run sau khi focused đạt, lặp khi có thay đổi cần kiểm.
**Phụ thuộc:** E05. **Cỡ:** M, 2–3 file.
**File dự kiến:** `tests/test_exam_pipeline.py`, test integration riêng nếu cần, `docs/ocr_refactor_validation.md`.

### Checkpoint E-C — Runner và phục hồi đã kiểm local

- [x] E03–E06 đạt; chạy lại không OCR trùng hoặc correction âm thầm.
- [x] Offline evidence và GPU/API thật ghi riêng, không tick thay cho nhau.

## E07 — Chạy một đề thật đến document.md

**Mô tả:** Chạy runner từ local với ít nhất hai ảnh được phép sử dụng, OCR trên
Colab thật và DeepSeek thật; kiểm file cuối cùng và đường phục hồi.

**Tiêu chí nghiệm thu:**
- [ ] Đủ trang, đúng thứ tự, một document.md; originals/ảnh đầu vào không đổi, trace từng trang/dòng về JSON nguồn được.
- [ ] DeepSeek có batch thật được chấp nhận, ghi model/config/status và xem mọi edit; số/công thức giữ nguyên so OCR, Markdown math hiển thị được và sai OCR so ảnh được ghi rõ.
- [ ] Một kịch bản ngắt/capture partial rồi resume giữ kết quả; một lần export từ corrected offline thành công; reports không lộ key/dữ liệu riêng.

**Kiểm chứng:** Chạy lệnh runner đích, đối chiếu ảnh↔JSON↔Markdown từng trang,
kiểm request count/hash khi resume; lưu evidence thực tế. Thiếu runtime/key/ảnh
thì ghi pending, không dùng fallback toàn bộ làm bằng chứng DeepSeek thành công.
**Trạng thái:** Pending theo yêu cầu người dùng kiểm thử thật sau; không bị thiếu key giả định, không gọi API thật trong lượt này.
**Phụ thuộc:** E02, E06. **Cỡ:** S, 1–2 file evidence.
**File dự kiến:** `docs/ocr_refactor_validation.md`, `docs/deepseek_document_validation.md`; output thực nằm ngoài Git.

## E08 — Bàn giao runbook từ local đến file cuối

**Mô tả:** Đồng bộ hướng dẫn để người khác chạy được từ checkout local đến file
Markdown, biết cách xem warning và tiếp tục khi lỗi.

**Tiêu chí nghiệm thu:**
- [x] README có đường chạy chuẩn: local env/ảnh → Colab Secrets/Run all/API READY → cập nhật URL → một lệnh runner → document.md.
- [x] Docs có cấu trúc outputs, exit 0/2/1, resume/retry, cách chạy riêng correction/export và giới hạn bố cục/verification; khớp CLI thực tế.
- [x] Checklist đối chiếu evidence E01–E07 và các mục GPU/D07 cũ; E02/E07/GPU thật giữ pending. Revision/source metadata nằm trong gói bàn giao.

**Kiểm chứng:** Đối chiếu từng lệnh với CLI/help/source và artifact E07; kiểm
liên kết, `git diff --check`. Prose không cần thêm tests.
**Phụ thuộc cập nhật:** E06; người dùng đã hoãn E02/E07 nên hoàn tất docs cho phần đã triển khai và ghi pending thật tường minh.
**Cỡ:** Hai increment M/S: runbook + docs sử dụng, sau đó evidence/checklist; không công bố end-to-end verified.
**File dự kiến:** `README.md`, `docs/ocr_colab_deployment.md`, `docs/deepseek_document.md`, checklist này.

### Checkpoint E-D — Hoàn thành pipeline thực tế

- [ ] E01–E08 có evidence; một đề thật local → Colab Hunyuan/SVTR GPU → DeepSeek local → document.md đã kiểm tay.
- [x] Không có checkpoint end-to-end bị che bằng test mock; E02/E07 chưa kiểm ghi pending theo yêu cầu người dùng.
- [x] Người dùng review kế hoạch và yêu cầu “Triển khai đi”; phần local/tài liệu đã hoàn tất, kiểm thật sẽ thực hiện sau.
