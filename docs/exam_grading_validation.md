# Kiểm thử demo kỳ thi/PDF đến OCR sau LLM — 15/12/2026

Phạm vi của lượt này: tạo/chọn kỳ thi, lưu tài liệu tham chiếu/rubric, nạp PDF bài
sinh viên, chạy capture và restoration, sửa/lưu nháp/duyệt văn bản. Không nghiệm thu
RAG indexing/retrieval, grading hoặc thống kê của kế hoạch tổng thể.

**Cấu trúc hiện tại:** một branch `feature/frontend-ocr-api`, backend ở gốc
và giao diện trong `frontend/`. Các phần mô tả hai worktree/hai clone bên dưới
là lịch sử kiểm chứng trước khi gom repo; các lệnh ở mục “Chạy lại” dùng cấu trúc mới.

## Môi trường và cách cô lập

- Backend `IT3150-3Minh-web-api`, frontend `../IT3150-3Minh-frontend`.
- Python 3.12.3, Node 22.22.3, Chrome 159.0.8154.58, Poppler 24.02.0.
- Backend và browser fixture dùng SQLite/artifacts trong thư mục tạm riêng, dọn sau
  chạy; không đọc/sửa `.env` hoặc ghi vào `runtime-web/` của người dùng.
- Browser dùng Playwright và Chrome headless trong profile riêng. Không cần Chrome
  DevTools MCP; không truy cập profile hoặc tab đang đăng nhập của người dùng.
- Poppler, FastAPI và các stage capture/restoration/publication chạy thật. Provider
  OCR và LLM được inject deterministic; không phát sinh yêu cầu GPU/DeepSeek thật.

## Kết quả

| Kiểm tra | Kết quả |
| --- | --- |
| `python -m pytest tests/ -q` | **1.334 passed, 66 subtests passed** trong 111,47 giây |
| Test mới `tests/test_web_exam_demo.py` | **15 passed**; nằm trong tổng Python trên |
| Frontend `npm test` | **6 passed**, 3 file |
| Frontend `npm run test:browser -- --reporter=line` | **7 passed** trên Chrome; build và typecheck browser tests trước chạy |
| Frontend `npm run build` | Qua TypeScript và Vite |
| Frontend `npm run lint` | 0 lỗi; 1 cảnh báo Fast Refresh đã có ở `ExamContext.tsx` |
| `python -m src.contracts examples/pipeline_scenarios.json` | Qua schema_version 2 |
| `git diff --check` | Qua ở hai worktree |

Python có một cảnh báo deprecation Starlette/httpx. Không bỏ test hoặc hạ
assertion; timeout production giữ nguyên. Fixture OCR recovery dùng
`job_timeout=5` giây thay vì 1 giây để đủ cho trang tổng hợp khi CPU khởi động
nguội; ca hang giả lập 30 giây vẫn kiểm việc timeout và phục hồi child process.

## Những luồng được kiểm

Backend dùng PDF tổng hợp một/nhiều trang render qua Poppler; kiểm bytes PDF gốc,
ảnh JPEG, thứ tự qua màu trang, giới hạn cạnh 2000 px, MSSV giữ số 0 đầu, trùng
MSSV ở upload ảnh/PDF, cách ly kỳ thi và idempotency. PDF hỏng/không phải PDF/21
trang bị từ chối và không tạo bài một phần. Rubric sai JSON/cấu trúc/tổng điểm,
NaN và infinity bị từ chối, không thay kỳ thi đã lưu. Upload tài liệu giữ đúng bytes.

Kịch bản tích hợp đi từ kỳ thi mới, tài liệu và rubric đến PDF hai trang, capture,
restoration, lưu nháp, duyệt, tải Markdown, restart API rồi đọc lại kỳ thi/tài
liệu/snapshot. Bản nguồn restoration không bị sửa khi duyệt; snapshot gắn revision
của đúng kỳ thi. Các regression tests cũ còn kiểm partial/resume, unknown outcome,
hash guard, stale revision và lịch sử snapshot.

Bảy kịch bản Chrome kiểm:

1. Tạo kỳ thi bằng form, upload tham chiếu/rubric/PDF, mở ảnh, OCR, LLM, duyệt
   nguyên văn, reload đọc lại kết quả; không có JavaScript pageerror trong luồng này.
2. Sửa và lưu nháp, sau đó duyệt mà không cần sửa thêm lần nữa.
3. Khi bấm link đổi sinh viên có nháp chưa lưu, hủy thì giữ nội dung, xác nhận
   bỏ nháp thì chuyển đúng bài và xóa trạng thái nháp của sinh viên trước.
4. Một PDF thành công/một PDF lỗi; sửa MSSV của file lỗi rồi tải lại, giữ bài
   thành công và không tạo trùng.
5. Chủ động giữ response kỳ thi A, chuyển B, sau đó thả A; UI vẫn giữ B.
6. Deep link kỳ thi không tồn tại báo lỗi và không chuyển ngầm sang kỳ thi khác.
7. Mở trang chủ không có query, tạo hai kỳ thi bằng form rồi chọn lại kỳ thi cũ,
   chuyển qua lại các kỳ thi vừa tạo, Back/Forward và reload; tiêu đề, dropdown và
   exam ID trên URL luôn khớp.

Đã xem screenshot desktop 1440 px và mobile 390 px. Desktop hiện đúng ba cột;
mobile xếp các panel dọc và không tràn ngang. Screenshots nằm trong
`../IT3150-3Minh-frontend/test-results/workspace-desktop.png` và
`workspace-mobile.png` (gitignored, tạo lại mỗi lần chạy).

## Lỗi đã tái hiện và sửa

- Nút duyệt và hàm save cùng bắt buộc `dirty`, làm văn bản đúng nguyên bản hoặc
  nháp vừa lưu không thể được duyệt: cho phép duyệt bản chưa được duyệt dù không sửa.
- Link chuyển sinh viên không đi qua `beforeunload`, làm mất nháp: chặn link điều
  hướng trong app và hỏi bỏ thay đổi khi có nội dung chưa lưu; reset editor và
  trạng thái nháp khi chuyển sang sinh viên khác.
- Bài đã upload vẫn tham gia kiểm trùng và lượt retry toàn đợt: đánh dấu hoàn tất,
  khóa metadata của bài thành công, chỉ retry file còn lại và đổi intent khi sửa metadata.
- Response kỳ thi cũ ghi đè lựa chọn mới: bỏ response không thuộc lượt refresh
  mới nhất và xóa dữ liệu cũ khi bắt đầu tải kỳ thi khác; URL là nguồn examId.
- Exam ID sai bị fallback sang một kỳ thi khác: giữ ID yêu cầu và hiện lỗi 404.
- Retry cùng intent PDF render lại trước khi tra replay: đọc kết quả đã lưu trước
  khi render, vẫn kiểm lại intent/trùng trong transaction lưu.
- Response replay tài liệu trả thêm `path`: trả cùng DTO công khai như response đầu.
- Sau khi tạo hai kỳ thi từ trang chủ, chọn kỳ thi cũ bị quay về kỳ thi mới nhất:
  effect tải danh sách phụ thuộc `setParams`, mà hàm này thay đổi khi query đổi;
  logic chọn mặc định dùng query lúc mount (rỗng) nên lại chọn kỳ thi đầu danh sách.
  Tách tải danh sách khi mount khỏi chọn mặc định; chỉ chọn mặc định khi URL hiện
  tại chưa có exam ID. Test cũ mở deep link đã có exam ID nên chưa bao phủ lỗi này;
  test mới bắt đầu từ `/` đã thất bại trước sửa và qua sau sửa.

Các lỗi trên có test thất bại trước sửa và qua sau sửa.

## Chạy lại

Từ gốc repo hiện tại (backend ở gốc, frontend trong `frontend/`):

```bash
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-web.txt
.venv/bin/python -m pytest tests/ -q
```

Các lệnh frontend cũng chạy từ gốc repo:

```bash
npm --prefix frontend ci --ignore-scripts
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run test:browser -- --reporter=line
```

Lệnh browser tự build frontend và khởi động fixture server local tại cổng 8765,
dùng `frontend/tests/browser/demo_server.py`. Cần `pdfinfo`/`pdftoppm`, Chrome
và `.venv` ở gốc có requirements-dev/web. Đặt `WEB_CHROME` nếu
Chrome không nằm ở `/usr/bin/google-chrome`; đặt `WEB_PYTHON` nếu cần venv khác.
Cổng 8765 phải trống; không tái sử dụng API đang chạy của người dùng.

## Giới hạn của kết luận

Đã kiểm chứng luồng phần mềm tới kết quả sau LLM bằng provider giả lập. Chưa
đánh giá chất lượng chữ viết/công thức, DPI phù hợp trên bài thi thật, tốc độ GPU,
kết nối tunnel hay đầu ra DeepSeek thật. PDF scan tổng hợp và screenshot trang
trắng trong fixture không phải bằng chứng chất lượng nhận dạng. Chưa kiểm toàn
bộ navigation bằng nút Back/Forward (đã kiểm riêng đổi kỳ thi), performance profiling hay
đợt hơn 100 sinh viên. Các checkpoint tổng thể D01–D25 vẫn chưa nghiệm thu đầy đủ.

## Lịch sử bàn giao từ hai clone sạch — 15/12/2026

Đã clone riêng hai branch vào thư mục tạm, dùng code backend `3f48534` và
frontend `b93cfbc`. Không copy `.env`, `runtime-web`, model weights, công cụ
thử prompt hoặc dependencies từ checkout đang làm việc.

- Tạo venv Python 3.12 mới; cài `requirements-web.txt` và `requirements-dev.txt`.
  `pip check` qua; requirements dev đã bổ sung OpenCV CPU 4.11.0.86 theo pin
  sẵn có để các test SVTR không phụ thuộc ngầm vào môi trường máy phát triển.
- Bộ backend trên clone: **1.334 passed, 66 subtests passed** trong 115,76 giây.
  Không còn test bỏ qua do thiếu OpenCV; có một cảnh báo Starlette/httpx.
- `npm ci --ignore-scripts` từ lockfile cài thành công, audit báo 0 lỗ hổng.
  **10 unit tests** qua; TypeScript/Vite build qua; lint không lỗi, còn một
  cảnh báo Fast Refresh đã có ở `ExamContext.tsx`.
- **8 kịch bản Chrome** qua trên hai clone với `WEB_PYTHON` trỏ venv vừa tạo,
  gồm cả mở đúng trang từ ghi chú LLM và giữ nguyên nháp đang sửa.
- OpenAPI sinh từ môi trường mới khớp snapshot đã commit; contract OCR v2 và
  cú pháp launcher qua. Frontend build không cần key hoặc `.env` của backend.

Kiểm thử Chrome vẫn dùng provider OCR/LLM giả lập và dữ liệu tạm. Lượt bàn giao
này không chạy lại GPU Colab hoặc gọi DeepSeek thật. Người dùng cần chuẩn bị
archive SVTR trên Drive, Colab Secrets và `.env` theo runbook để chạy provider
thật. Bản bàn giao khi đó còn tách hai branch; hướng dẫn hiện tại chỉ cần
branch `feature/frontend-ocr-api` theo runbook.

## Bàn giao một branch, một checkout — 15/12/2026

Code `e07e29f` đã được clone bằng `--depth 1 --single-branch` vào thư mục tạm
có tên khác và có dấu cách. Backend ở gốc, toàn bộ frontend trong `frontend/`.
Không có checkout nằm cạnh, `.env`, dữ liệu runtime hoặc công cụ thử prompt.

- Tạo `.venv` mới và cài requirements web/dev; `pip check` qua.
- `npm --prefix frontend ci --ignore-scripts` cài từ lockfile, audit báo 0 lỗ hổng.
- **1.337 tests backend + 66 subtests** qua trong 115,37 giây, gồm test launcher
  dùng đường dẫn trong một checkout và test bootstrap notebook chọn cùng branch.
- **10 unit tests frontend**, TypeScript/Vite build và **8 kịch bản Chrome** qua.
  Browser dùng mặc định `../.venv/bin/python`, không đặt `WEB_PYTHON` hoặc
  `WEB_FRONTEND_DIST` để trỏ sang máy phát triển.
- OpenAPI khớp schema đã commit; contract OCR v2 và cú pháp launcher qua.
  Lint không lỗi, còn cảnh báo Fast Refresh cũ; Python có cảnh báo Starlette/httpx cũ.

Notebook Run all hiện lấy source `feature/frontend-ocr-api`; installer và các
smoke gates GPU giữ nguyên. Kiểm tra Colab ở đây là thực thi bootstrap/orchestration
offline, chưa chạy lại GPU Colab hoặc gọi DeepSeek thật. Hướng dẫn hiện tại chỉ
cần push/clone `feature/frontend-ocr-api` và chuẩn bị weights/Secrets/`.env`.
