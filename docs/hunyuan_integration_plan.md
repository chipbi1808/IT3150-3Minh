# Kế hoạch tích hợp HunyuanOCR Remote API

Lập trước khi sửa source, ngày 2026-12-10. Đã đọc `architecture.md`, core,
discovery, CLI, metadata/contract của preprocessing và các integration tests.
Working tree có thay đổi sẵn của người dùng; giữ nguyên các thay đổi đó.

| Bước | Input | Output | Tiêu chí hoàn thành |
| --- | --- | --- | --- |
| 1. Contract | JSON API thực tế do người dùng cung cấp | Response schema, fixture 19 dòng, quy tắc bbox | Giữ nguyên text/raw_output; chấp nhận original_box và warnings; không coi out-of-range là lỗi schema |
| 2. Client | PNG normalized, .env URL/token/timeout | HTTP body bytes + status hoặc lỗi có mã | POST multipart, Bearer token; timeout/connection/HTTP có đường lỗi riêng; không log credentials |
| 3. Adapter | Body JSON và dimensions normalized | Dòng có bbox pixel, reading_order | Strict JSON/schema; clip vào 0–1000, floor/ceil pixel edges; bbox đảo hoặc clip hết diện tích làm page failed, không mất dòng âm thầm |
| 4. Artifacts | Manifest preprocessing đã hoàn tất | Raw body, request/response metadata, OCR JSON, overlay và crop | Xác minh hash bundle/sidecar/image; raw lưu trước parse; không overwrite run; giữ preprocessing review và mapping nguồn |
| 5. CLI/mock | Manifest hoặc folder ảnh; fixture thực | Runner offline/remote chung adapter | Tái sử dụng scanner/process_bundle qua API hiện tại; không sửa preprocessing; offline không cần GPU hoặc token |
| 6. Tests/docs | Fixture, ảnh tổng hợp, HTTP local | Unit/integration tests, hướng dẫn chạy | Bbox vượt biên/đảo/rỗng, JSON/schema lỗi, timeout, disconnect, no-content; regression suite đạt |

## Quyết định triển khai

- `src/hunyuan_ocr/` là stage mới, chỉ tiêu thụ preprocessing artifacts; không
  thay đổi `src/preprocessing/` hoặc contract canonical v2 hiện có. Stage xuất
  sidecar/index riêng có version, chưa giả làm bundle hoàn chỉnh có verification.
- Client mặc định POST đến nguyên `HUNYUAN_OCR_API_URL` (gồm `/ocr`), multipart
  field `image`, `Authorization: Bearer ...`. Tên field cấu hình được. Người dùng
  đã xác nhận bằng curl: `-X POST .../ocr -H "Authorization: Bearer API-KEY" -F "image=@1.png"`.
- `.env` explicit, environment có ưu tiên cao hơn; URL/token/timeout bắt buộc
  ở remote mode. Không gọi endpoint thật khi chưa có cấu hình.
- `lines` là structured output có thẩm quyền. `raw_output` là model transcript,
  chỉ lưu nguyên văn, không parse lại, không sửa chính tả, Unicode hoặc whitespace.
- `[x0,y0,x1,y1]` trên normalized 0–1000 chuyển sang pixel edges `[0,W]×[0,H]`.
  Clip có warning và giữ bbox gốc. Thứ tự array là reading_order (bắt đầu 1).
- Response rỗng `lines: []` là `no_content`, không bịa text, không tạo crop.
  Preprocessing review vẫn được truyền qua. Không bỏ qua API chỉ vì ảnh uniform.
- Bbox đảo/zero-area/hoàn toàn ngoài ảnh: fail page, giữ raw, không tự đảo trục
  hoặc xóa dòng. Các trang còn lại tiếp tục. Run có lỗi trả exit 1, có review
  trả 2, còn lại 0. Mock luôn được đánh dấu rõ, không coi như OCR ảnh thật.
- Crop đúng bbox, không padding mặc định. Overlay có số dòng và rectangle trên
  bản RGB của normalized image; ảnh nguồn không bị thay đổi.
- JSON người dùng dán thiếu dấu kết thúc và lẫn shell prompt. Fixture khôi phục
  envelope hợp lệ từ 19 dòng và transcript được cung cấp; không phải byte-for-byte
  HTTP capture và không gắn với ảnh bài thi thật trong repo.
- Ngoài phạm vi: classification, SVTR, MFR, RAG, grading, verification/review UI.

## Kết quả thực hiện

Cả 6 bước đã hoàn tất. Source mới ở `src/hunyuan_ocr/`, schema ở
`schemas/hunyuan_response.schema.json`, fixture ở `examples/hunyuan_response.json`,
và hướng dẫn ở `docs/hunyuan_ocr.md`. Không chỉnh sửa `src/preprocessing/`.

Kiểm chứng ngày 2026-12-10:

- Toàn suite: **303 passed, 62 subtests passed**, gồm 88 test mới cho HunyuanOCR.
- Ruff check/format trên source và test mới, `git diff --check`, `pip check` đạt.
- CLI help và canonical contract validator hiện có vẫn chạy thành công.
- Integration dùng HTTP server local, xác nhận multipart `image`, đúng bytes ảnh
  resized, 19 crops so với pixels, hash/provenance và giữ text nguyên vẹn.
- Đã kiểm timeout trước headers/giữa body, disconnect trước/giữa body, HTTP lỗi,
  malformed JSON/schema, bbox sai/vượt biên, no-content/uniform và partial batch.
- Chưa chạy endpoint Colab thật vì không có URL/token thực trong phiên này.

## Bổ sung: chạy ảnh thật và ghi mock offline

Yêu cầu tiếp theo ngày 2026-12-10: chạy các folder trong `data/` với `.env`
hiện tại, xem ảnh/JSON/crops, rồi dùng chính response online để chạy offline.

| Bước | Input | Output | Tiêu chí hoàn thành |
| --- | --- | --- | --- |
| 1. Live runs | 8 ảnh trong 4 nhóm; .env local | Run remote và raw HTTP JSON từng ảnh | Báo số dòng/lỗi, giữ raw/provenance; không lộ token |
| 2. Kiểm tra | OCR JSON, overlay, crops | Nhận xét bbox và text thực tế | Xem kết quả trực quan; không tự sửa text hoặc orientation approval |
| 3. Recording | Manifest remote + raw responses | File JSON map normalized image SHA-256 → raw response UTF-8 | Dùng đúng body online, kiểm hash; không dùng một response cho mọi ảnh |
| 4. Offline replay | Recording và cùng ảnh/preprocessing config | Run mock-recording | Không gọi mạng, từ chối ảnh không có trong recording; so text/bbox/raw/crops với online |

Mock cũ `--mock-response` giữ nguyên để replay một fixture tùy ý. Thêm
`--mock-recording` cho replay đúng ảnh và lệnh export recording từ remote manifests.
Không chỉnh sửa preprocessing.

Đã hoàn tất phần bổ sung: 8/8 ảnh nhận HTTP 200, tổng 118 dòng/crop. Recording
thật ở `data/mocks/hunyuan_live.json`, JSON body riêng ở `data/mocks/responses/`.
Đã chạy lại cả 4 nhóm khi chặn API calls, đối chiếu raw/text/bbox/overlay và 118
crop byte-for-byte, 0 network calls. Chi tiết và lỗi bbox/chữ viết tay quan sát
được ở `docs/hunyuan_live_check.md`. Suite hiện tại: 313 tests + 62 subtests đạt.
