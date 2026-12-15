# OCR bài làm — frontend demo

React UI nối tới FastAPI local. Luồng demo: tạo/chọn kỳ thi → tải rubric và tài
liệu tham chiếu → tải PDF theo MSSV → OCR → LLM → đối chiếu ảnh, sửa/duyệt
Markdown. Workspace ba cột hiển thị sinh viên, ảnh từng trang và văn bản có các
ghi chú đối chiếu của LLM. RAG indexing/retrieval và chấm điểm chưa bật.

## Chạy

Node >=22.12; package manager được ghi trong package.json.

```bash
npm ci --ignore-scripts
npm run dev
```

Mở http://127.0.0.1:5173. Vite proxy `/api` sang FastAPI 8080. Hoặc `npm run build`
rồi dùng backend serve `dist/` cùng origin tại http://127.0.0.1:8080.
Backend nằm ở gốc repo, xem [runbook](../docs/frontend_ocr_runbook.md) và
[API contract](../docs/frontend_ocr_api.md).

Chỉ clone branch `feature/frontend-ocr-api`; frontend đã nằm trong `frontend/`.
Làm theo mục **Cài từ bản clone mới** của runbook: cài Python 3.12/Poppler,
tạo `.venv` ở gốc repo, chạy Colab với weights/Secrets, điền `.env` ở gốc rồi
dùng `scripts/run_web_demo.sh`. Backend phục vụ `frontend/dist/` ở cổng 8080;
không cần chạy Vite riêng cho cách này.

Không đặt OCR/DeepSeek key trong VITE_* hoặc file frontend. Backend đọc secrets
qua env/--env-file. `.npmrc` chặn dependency install scripts; không bật blanket scripts.

## Kiểm tra

```bash
npm test
npm run build
npm run lint
npm audit
# Chrome và backend Python/Poppler; provider OCR/LLM giả lập, không gọi Colab.
npm run test:browser -- --reporter=line
```

Có tests client non-2xx/multipart, SSR Markdown/math và panel review với HTML
không tin cậy. Bộ browser dùng API/Poppler thật trong thư mục dữ liệu tạm và
profile Chrome riêng; kiểm upload PDF, đổi kỳ thi/sinh viên, bảo vệ nháp,
duyệt/reload và mở trang từ ghi chú LLM. Không đọc `.env` hoặc dùng dữ liệu demo
đang chạy. Có thể đặt `WEB_CHROME` và `WEB_PYTHON` để đổi executable.
