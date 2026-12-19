# Chạy demo frontend ↔ OCR

Bản demo có hai worktree cạnh checkout OCR ban đầu:

- `../IT3150-3Minh-web-api`: branch `feature/frontend-ocr-api`, FastAPI local.
- `../IT3150-3Minh-frontend`: branch `feature/frontend-ocr-ui`, React frontend.

Source OCR/LLM dùng lại từ branch `feature/llm-correction-local`. Không merge
root frontend vào root Python. Các thay đổi notebook ở checkout ban đầu được giữ nguyên.

## Chạy nhanh trên máy hiện tại

Từ checkout OCR ban đầu:

```bash
../IT3150-3Minh-web-api/scripts/run_web_demo.sh
```

Mở **http://127.0.0.1:8080**. Script dùng frontend `dist/` đã build và Python
venv ở checkout OCR hiện tại nếu backend chưa có venv riêng. Chỉ một API process
được sở hữu data directory. Không thêm `--reload` hoặc nhiều workers.

Script đọc `.env` ở checkout OCR ban đầu bằng python-dotenv, không copy file này
sang frontend. Có thể đổi `WEB_PYTHON`, `WEB_FRONTEND_DIST`, `WEB_ENV_FILE` qua
biến môi trường. Sau khi đổi URL tunnel trong `.env`, khởi động lại API local.
Secrets không đi vào biến `VITE_*`, JavaScript bundle, SQLite hoặc download.

Colab phải chạy server OCR hiện có, HTTPS tunnel còn hiệu lực và đúng key:
`HUNYUAN_OCR_API_URL`, `HUNYUAN_OCR_API_TOKEN`; correction dùng
`DEEPSEEK_API_KEY`, tùy chọn `DEEPSEEK_MODEL`. `/api/v1/health` của web chỉ báo
**config có hay chưa**, không chứng nhận Colab đã ready. Không có chế độ mock
ẩn hoặc fallback sang điểm/nội dung mẫu trong app.

## Cài lại hoặc phát triển

Python 3.10–3.12 cho requirements NumPy hiện tại; venv đã dùng kiểm chứng là Python 3.12.
Frontend yêu cầu Node >=22.12 (kiểm chứng với 22.22.3).

```bash
# Worktree backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt

# Worktree frontend
npm ci --ignore-scripts
npm run build
```

Có thể chạy API trực tiếp trong worktree backend:

```bash
.venv/bin/python -m src.web_api \
  --env-file ../IT3150-3Minh-vlm-pipeline/.env \
  --frontend-dist ../IT3150-3Minh-frontend/dist
```

Hoặc không truyền `--frontend-dist`, chạy `npm run dev` trong worktree frontend
và mở http://127.0.0.1:5173. Vite proxy `/api` về 8080; không cần CORS wildcard.
Các package install scripts bị chặn bởi `.npmrc`; lockfile là nguồn dependency.

## Luồng sử dụng

1. Tải bài làm mới, nhập mã/tên demo, chọn PNG/JPEG và sắp thứ tự trang.
2. Lưu ảnh, chọn **Chạy OCR**. Trang OCR hiển thị tiến độ từng ảnh và hai nguồn.
3. Nếu partial, **Tiếp tục ảnh chưa gửi** không tự gửi lại failed/unknown;
   **Gửi lại ảnh lỗi/chưa rõ** là thao tác retry explicit. Ảnh succeeded giữ nguyên.
4. Khi đủ OCR, chọn **Khôi phục toàn bài**, rồi **Mở văn bản để duyệt**.
5. Đối chiếu ảnh/cảnh báo, sửa Markdown, **Lưu nháp** hoặc **Duyệt & lưu**.
6. Tải `document.md` của phiên bản đã duyệt. Có thể gán toàn bộ bản đó cho một
   câu hỏi; một câu có thể dài nhiều trang. Chưa chọn câu vẫn tải được Markdown.

Giới hạn: 20 ảnh/submission, 15 MiB và 20 triệu pixel mỗi ảnh, tổng body 64 MiB;
UI giới hạn tổng file 60 MiB để chừa multipart overhead. Backend kiểm MIME,
format, full decode, kích thước và bytes; tên file gốc không dùng làm đường dẫn.

Demo dùng một kỳ thi với hai câu placeholder để thử dropdown; chưa có editor
rubric/RAG/chấm điểm. Không vẽ vùng câu hỏi, không crop/xoay thủ công hoặc sửa
OCR theo dòng. UI chỉ xem ảnh + text, không gắn bbox giả cho Markdown sau DeepSeek.

## Khi có lỗi

- `OCR_NOT_CONFIGURED`: kiểm biến môi trường ở backend, không nhập key trong browser.
- Colab `/health` trả 404 hoặc OCR HTTP error: mở lại runtime/tunnel, cập nhật URL.
- `JOB_BUSY`: có job active; GET tiến độ, không mở nhiều worker để vượt lock.
- `SOURCE_INVALID`/`SOURCE_HASH_MISMATCH`: giữ run cũ, kiểm artifacts; đừng sửa hash
  hay ảnh để ép resume. Input/model khác cần run mới.
- `STALE_REVISION`: một tab/phiên bản khác đã lưu; tải lại nội dung trước khi lưu tiếp.
- Correction unknown: không tự retry. Nút **Gọi lại DeepSeek** có thể phát sinh
  phí lần nữa nếu provider đã xử lý request cũ nhưng chưa lưu được response.

Khi restart, web đối chiếu các stage đã lưu. Complete capture/restoration hợp lệ
được nhận lại offline; stage chưa rõ kết quả chờ explicit resume/retry. Chưa có
bảo đảm exactly-once ở provider. `review_required` từ DeepSeek được giữ nguyên;
con người duyệt trong artifact riêng, không sửa JSON nguồn.

## Dữ liệu và kiểm chứng

`runtime-web/` (gitignored) giữ SQLite metadata, originals, capture response bytes,
context từng attempt, review và published `.md` + sidecar JSON. Snapshot có ID,
source fingerprint, content hash và question mapping cho RAG nối sau. Draft mới
không sửa snapshot cũ. Lịch sử gán câu hỏi được lưu riêng theo snapshot ID;
GET document trả `answerMaps` để truy lại mapping cũ. Người dùng quản lý lưu trữ local; muốn dọn một demo thì
stop API và sao lưu/di chuyển cả data directory, không xóa riêng file lock khi API chạy.

```bash
# Backend (cần requirements-dev.txt cho pytest/httpx)
.venv/bin/python -m pytest tests/test_web_*.py -q
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json

# Frontend
npm test
npm run build
npm run lint
npm audit
```

Automated tests dùng provider giả được inject trong test, chạy HTTP localhost thật;
không gọi GPU/DeepSeek trả phí. Evidence và phần chưa kiểm ở
[frontend_ocr_validation.md](frontend_ocr_validation.md).

Tài liệu chính thức đã đối chiếu: [FastAPI multipart](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/),
[Vite proxy](https://vite.dev/config/server-options#server-proxy),
[Vite migration](https://vite.dev/guide/migration),
[Vitest migration](https://vitest.dev/guide/migration/),
[react-markdown security](https://github.com/remarkjs/react-markdown#security).
