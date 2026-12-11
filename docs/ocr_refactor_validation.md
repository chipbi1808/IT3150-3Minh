# OCR refactor — evidence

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
