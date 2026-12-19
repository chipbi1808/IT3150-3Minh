# Kiểm chứng demo frontend ↔ OCR — 14/12/2026

## Revision và nơi chạy

- Backend: `../IT3150-3Minh-web-api`, branch `feature/frontend-ocr-api`, code adapter `927e8c6`, launcher `1a5a00b`.
- Frontend: `../IT3150-3Minh-frontend`, branch `feature/frontend-ocr-ui`, code `afa91a0`.
- Backend dựa trên pipeline `9184a90`; frontend dựa trên `origin/frontend` `f26d22f`.
- Hai branch giữ riêng lịch sử Python/React; chưa push hoặc merge. Checkout/notebook
  đang sửa của người dùng không bị checkout đè. Không copy `.env` sang frontend.
- [Runbook](frontend_ocr_runbook.md), [API](frontend_ocr_api.md).

## Kết quả tự động

| Kiểm tra | Kết quả |
| --- | --- |
| `python -m pytest tests/test_web_*.py -q` | 14 passed; 1 cảnh báo Starlette/httpx deprecation |
| Full Python suite sau thay đổi cuối | 1.319 passed, 66 subtests passed trong 101,78s; 1 cảnh báo deprecation |
| `python -m src.contracts examples/pipeline_scenarios.json` | Valid schema_version 2: 6 pages, 2 formula regions, 2 text lines |
| Ruff `--select F` cho adapter và web tests | Qua |
| Frontend `npm test` | 6 passed: API errors/multipart, safe math preview, OCR filters |
| Frontend `npm run build` | Qua; TypeScript + Vite production build |
| Frontend `npm run lint` | 0 error; 1 warning Fast Refresh do module ExamContext export provider và hook |
| Frontend `npm audit` | 0 vulnerabilities |
| Cài lại bằng `npm ci --ignore-scripts` | Qua; lockfile và `.npmrc` giữ install scripts bị chặn |
| `git diff --check` | Qua ở hai worktree |

Full suite từng có 2 failure ở legacy OCR recovery tests với deadline 1 giây khi
chạy đồng thời build frontend. Hai test chạy riêng đều qua; full suite chạy tuần
tự sau đó đạt 1.319 tests + 66 subtests. Không sửa deadline, không bỏ test hay
hạ assertion. Lượt cuối sau bổ sung mapping history chạy riêng, không build song song.

Test mới được chạy RED trước implementation. Rà soát có mutation thử đảo điều kiện
revision của document-review: test publication bắt được lỗi; khôi phục source rồi
14 web tests qua lại. Kiểm hash raw source, stale revision, sai question/hash,
snapshot history, mapping history sau publish/restart đều có assertion.

## HTTP và artifact

`tests/test_web_flow.py` mở Uvicorn trên loopback port tự cấp và gửi HTTP thật qua
requests: upload hai ảnh cùng tên → OCR partial → explicit resume → complete →
restoration → sửa/duyệt → tải đúng bytes → restart → đọc lại snapshot. Provider
OCR/LLM được inject deterministic trong test; các stage capture và correction dùng
implementation hiện có. Không gọi GPU hoặc API trả phí trong automated tests.

`test_web_recovery.py` kiểm startup reconciliation, capture/restoration complete
được nhận lại từ artifact hợp lệ, stage unknown cần thao tác retry rõ ràng.
Test khác kiểm duplicate intent/global busy, image validation trước persistence,
body giới hạn, cross-origin rejection, generic error không lộ nội dung, API 404
không bị SPA fallback và historical exports không bị ghi đè.

Smoke với app mặc định (không inject provider), frontend dist và `.env` server-side:

- `/` trả HTML 200 với title tiếng Việt.
- Deep link `/documents/check-deep-link` trả HTML 200.
- `/api/v1/health` và danh sách submission trả JSON 200.
- Health chỉ phản ánh biến config, không xác nhận model hoạt động.

## Rà soát implementation

Tự rà soát theo năm trục; chưa có review độc lập hoặc xác nhận bằng browser:

- Correctness: stable IDs/revisions, idempotency, explicit unknown retry, source/hash
  validation, immutable snapshot và lịch sử mapping theo snapshot; có test regression.
- Readability: adapter chia store/jobs/documents/DTO; UI chia upload/OCR/document,
  dùng lại pipeline gốc, không thêm scheduler hoặc RAG stub cho demo.
- Architecture: input OCR là originals; restoration đọc raw predictions đã lưu;
  human edits và publication ở artifact riêng. Snapshot/hash/questionId là ranh giới
  cho RAG nối sau; grading/index/retrieval chưa triển khai.
- Security: loopback/same origin, kiểm MIME/full decode/size/pixels, path do server
  sinh, SQL parameters, raw HTML/tracking images bị chặn, KaTeX trust=false;
  API keys chỉ backend. Dependency upgrades được đối chiếu migration/audit, không dùng --force.
- Performance: một worker inference, POST dispatch nền, GET polling không inference,
  list pagination, giới hạn body/ảnh, document renderer tải theo route.

## Còn chờ kiểm thủ công/live

- Người dùng xác nhận **Colab chưa chạy**. Chưa chứng minh luồng GPU/Colab và
  DeepSeek thật từ UI. Cần khởi động runtime, cập nhật URL tunnel trong `.env`,
  restart local API rồi chạy demo có chủ đích theo runbook.
- Môi trường hiện không có browser surface để kiểm UI thật. Chưa xác nhận visual,
  keyboard, mobile, navigation và download qua browser. SSR preview tests và
  HTTP smoke không thay cho những kiểm tra này.
- Demo không vẽ vùng câu hỏi hoặc overlay bbox. Chọn một câu cho toàn bộ snapshot;
  crop/xoay, sửa từng dòng, knowledge sources/index/RAG/grading giữ ở backlog mở rộng.

Các checkpoint live/browser trong checklist vẫn để pending; không nhận automated
provider giả làm evidence model thật.
