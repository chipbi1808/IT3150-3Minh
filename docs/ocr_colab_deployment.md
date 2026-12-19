# Triển khai OCR trên Colab

## Run all và gửi ảnh từ local qua API

Dùng [ocr_colab_svtr_gpu_run_all.ipynb](../notebooks/ocr_colab_svtr_gpu_run_all.ipynb)
trong runtime GPU sạch. Notebook clone `develop`; bản đã cập nhật phải được công
bố trên remote trước khi người khác Run all. Không dùng notebook huấn luyện hoặc
checkpoint training thay inference export.

1. Thêm `OCR_API_KEY` và `NGROK_AUTHTOKEN` trong Colab Secrets, bật quyền truy cập.
2. Chuẩn bị Drive cache theo mục dưới. Chọn **Runtime → Run all**, chấp thuận
   mount Drive nếu Colab yêu cầu.
3. Notebook kiểm GPU/native BF16, clone source, cài base và worker SVTR riêng,
   chuẩn bị weights, smoke hai model rồi mới khởi động API và tunnel.
4. Chỉ dùng endpoint sau **API READY**. Giữ phiên Colab và tunnel hoạt động.
5. Điền `HUNYUAN_OCR_API_URL=https://.../ocr`, token trùng `OCR_API_KEY`, timeout
   `600`, file field `image` trong `.env` local; thêm DeepSeek key trên local.

Notebook không in Secrets. Run all lại dừng server/tunnel do notebook quản lý
trước khi load model mới. Có thể gọi `stop_server()` trong Colab để dừng thủ công.

## Model và cache

- Hunyuan: `/content/drive/MyDrive/models/hunyuanocr_15.zip`. ZIP có model files
  ở root. Nếu không có ZIP, notebook tải `tencent/HunyuanOCR` theo fallback sẵn có.
- SVTR: `/content/drive/MyDrive/models/svtr_viethtr.zip`, bắt buộc khi `USE_SVTR=True`.
  ZIP có `export_manifest.json`, `inference.json`, `inference.pdiparams`,
  `dictionary.txt`, `architecture.yml`, `validation_inputs.npz`, `dynamic_outputs.npz`
  và mọi file được khai báo/hash trong manifest.
- Cache runtime ở `/content/ocr-models/`. Helper kiểm checksum/path và không
  ghi đè cache khác. Không commit ZIP, weights hoặc output lên Git.

Manifest export SVTR giữ runtime lịch sử Paddle 3.0.0; worker GPU hiện chọn
Paddle 3.3.0 qua index cu130 theo notebook. Không sửa manifest để ép tương thích:
loaded-library, kernel và real tensor parity smoke phải qua trước khi mở API.
Nếu thiếu inference export hiện có, cần lấy đúng bundle của dự án; repository
không có cơ chế tải checkpoint SVTR công khai thay thế.

## Môi trường GPU

Cell dependency giữ nguyên cơ chế foundation constraints/dry-run/locked resolution
của `scripts.colab_dependencies`. Không cài requirements local vào Colab base.
Worker Paddle dùng venv `/content/svtr-gpu`, được chuẩn bị bởi
`scripts.prepare_svtr_worker`; không cài Paddle vào interpreter Hunyuan.

Notebook mặc định `USE_SVTR=True`, `SVTR_DEVICE='gpu:0'`, `WORKER_BUILD='gpu'`.
Không tự fallback CPU. Muốn CPU phải đặt rõ cấu hình tương ứng. Không hạ pin,
đổi CUDA wheel hoặc bỏ smoke chỉ để vượt lỗi cài đặt. Runtime đã bị đổi foundation
cần xóa/tạo lại; restart kernel không khôi phục package.

## Smoke, API và kết nối local

Hunyuan smoke dùng ảnh chữ tổng hợp, hoàn tất trước SVTR smoke và server startup.
SVTR smoke chạy exported tensors, kiểm numeric/decoded parity và runtime libraries.
Server chỉ mở sau các gate đó. Cell tunnel dùng HTTPS, tắt traffic inspector và
kiểm `/health` cùng `/ocr` qua URL công khai trước khi in **API READY**.

OCR API nhận PNG/JPEG multipart `image`, header `Authorization: Bearer ...` và
trả JSON Document Construct với `selection_policy=preserve_predictions`.
Mỗi lần chỉ một heavy OCR job; busy trả 429. Client timeout không tự hủy inference
hoặc chứng minh job chưa chạy. Không tự POST lại khi kết quả chưa rõ.

Local dùng [runbook](frontend_ocr_runbook.md) hoặc
[pipeline CLI](exam_pipeline.md). Notebook có ví dụ gửi ảnh local và lưu nguyên
response bytes. Khi tunnel URL thay đổi, cập nhật `.env` rồi restart local.

## Chẩn đoán

- Installer base: `/content/ocr-install.log`, `/content/ocr-dependencies/`.
- Worker installer: `/content/svtr-worker-install.log`, `/content/svtr-worker-dependencies/`.
- Model smoke: `/content/ocr-smoke.json`, `/content/ocr-svtr-smoke.json`.
- Server: `/content/ocr-server.log`; lỗi startup hiển thị log tail đã che Secrets.
- `/health` có `ready/not_ready` và `idle/busy/recovering/unavailable`.
  Recovery/deadline phải cleanup xong trước khi nhận job khác; lỗi GPU/driver
  nặng vẫn có thể cần runtime mới.

Tests orchestration chạy offline không thay thế Run all trên GPU thật, tải weights,
Paddle kernel/parity thực hoặc public tunnel. Chất lượng nhận dạng cần dữ liệu
được người kiểm; smoke không phải phép đo CER/WER.
