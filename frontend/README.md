# Giao diện OCR và chấm bài thi

React/TypeScript nối FastAPI local: quản lý kỳ thi, chuẩn bị đề/rubric, PDF nhiều
trang, OCR/LLM, nháp, mapping, chấm RAG hoặc rubric-only, review/chốt và bảng điểm.

## Chạy từ develop

Cài backend ở gốc repo theo [runbook](../docs/frontend_ocr_runbook.md). Dùng Node
>=22.12 và package manager ghi trong `package.json`.

```bash
npm ci --ignore-scripts
npm run build
```

Từ gốc repo chạy `./scripts/run_web_demo.sh`, mở http://127.0.0.1:8080.
Để phát triển, chạy backend ở 8080 và `npm run dev` trong `frontend/`;
Vite tại http://127.0.0.1:5173 proxy `/api` về backend.

Khóa OCR/DeepSeek chỉ đặt trong `.env` ở gốc hoặc môi trường backend.
`.npmrc` chặn install scripts; giữ lockfile khi cài dependency.

## Luồng demo

Mặc định dùng một nút **Tạo rubric nháp**, **Nhận dạng bài làm** (OCR và hiệu
chỉnh), tự gợi ý gán câu rồi **Duyệt và chấm**, cuối cùng **Lưu và chốt điểm**.
Công cụ riêng nằm trong **Thao tác thủ công**, **Chỉnh từng câu** và **Chi tiết**.
Giao diện đọc cờ workflow từ API, giữ luồng thủ công khi automation tắt. Không
tự duyệt nội dung hoặc chốt điểm.

## Kiểm tra

```bash
npm test
npm run lint
npm run build
npm run test:browser
```

Browser tests cần Python backend, Poppler và Chrome. `WEB_PYTHON` và `WEB_CHROME`
cho phép chỉ định executable. Fixture dùng dữ liệu tạm và provider giả, không
đọc `.env` hoặc gọi Colab/DeepSeek. Helpers trong `tests/` và `rag_tests/` ở gốc
repository là dependency của fixture browser.
