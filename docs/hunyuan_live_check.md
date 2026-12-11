# Chạy HunyuanOCR online và kiểm tra offline — 2026-12-10

Đã chạy 8 ảnh hiện có trong `data/` bằng API cấu hình trong `.env`, với
preprocessing config mặc định: grayscale, giữ kích thước, không denoise/deskew.
Không sửa ảnh nguồn hoặc text/bbox do model trả về. JSON label có sẵn trong
folder không được gửi làm input OCR.

Batch: `live-20261210-217ac438`. Output ảnh và dữ liệu local trong `data/`,
`outputs/` đều đang Git ignore; các đường dẫn dưới đây tồn tại trên máy này.

| Ảnh | HTTP | Số dòng/crop | Run online |
| --- | --- | --- | --- |
| `data/1/1.jpg` | 200 | 7 | `live-20261210-217ac438-1`, page_0001 |
| `data/1/2.jpg` | 200 | 5 | `live-20261210-217ac438-1`, page_0002 |
| `data/1/3.jpg` | 200 | 4 | `live-20261210-217ac438-1`, page_0003 |
| `data/bai-001/1.jpg` | 200 | 27 | `live-20261210-217ac438-bai-001`, page_0001 |
| `data/bai-001/2.jpg` | 200 | 13 | `live-20261210-217ac438-bai-001`, page_0002 |
| `data/bai-001/3.jpg` | 200 | 32 | `live-20261210-217ac438-bai-001`, page_0003 |
| `data/formula/2750930.jpeg` | 200 | 11 | `live-20261210-217ac438-formula`, page_0001 |
| `data/anh_1.png` | 200 | 19 | `live-20261210-217ac438-root`, page_0001 |
| **Tổng** | **8/8 HTTP 200** | **118** | Không có API/schema failure |

Mỗi run có `outputs/hunyuan_ocr/<run-id>/manifest.json`, từng trang có
`ocr.json`, `raw_response.bin`, `response.json`, `overlay.png` và `crops/`.
Tất cả trang là `review_required` vì preprocessing chưa có orientation hint
được người dùng xác nhận. Đây không phải lỗi kết nối hoặc lỗi parse JSON.
Ảnh `data/anh_1.png` còn có warning `bbox_clipped` ở dòng 8; bbox gốc và warning
được giữ trong response/recording.

## Nhận xét khi xem ảnh

Đã xem overlay của cả 8 ảnh và crop mẫu; đối chiếu tự động toàn bộ 118 crop.

- Đề toán in `data/formula/2750930.jpeg`: bbox quan sát bám các dòng; response
  chứa văn bản và biểu thức LaTeX. Chưa đối chứng độc lập độ đúng công thức.
- Chữ viết tay còn lỗi chính tả/nhận dạng. Ví dụ `data/1/1.jpg` trả
  `Kiên Grang`, trong khi label local ghi `Kiên Giang`. Kết quả OCR được giữ
  nguyên; không dùng label để sửa text.
- `data/1/3.jpg`, dòng 2: API trả bbox pixel `[14, 92, 527, 222]`, nhưng text là
  cả dòng dài. Overlay/crop chỉ bao phần đầu `Vùng biển và hải đảo...`, nên
  crop không chứa toàn bộ nội dung text. Đây là bbox do model trả về; adapter
  đã chuyển đúng tọa độ, không tự mở rộng khung để che mất lỗi nguồn.
- Một số bbox viết tay chồng lên dòng lân cận, có nguy cơ crop dính chữ.
  Ở `data/bai-001/1.jpg`, đoạn tự luận cuối trang có lỗi nội dung và phân dòng.
- `data/bai-001/3.jpg` còn nhận các mảnh chữ của trang bên trái và footer;
  số dòng bao gồm các vùng đó, không chỉ nội dung bài làm. Chưa lọc layout
  hoặc tái sắp xếp reading order vì nằm ngoài phạm vi tích hợp hiện tại.

Ảnh minh họa lỗi bbox:

![Overlay của data/1/3.jpg](../outputs/hunyuan_ocr/live-20261210-217ac438-1/page_0003/overlay.png)

[Crop dòng 2 bị thiếu phần còn lại](../outputs/hunyuan_ocr/live-20261210-217ac438-1/page_0003/crops/line_0002.png).

## File mock từ đúng response online

- Recording cho cả 8 ảnh: `data/mocks/hunyuan_live.json`.
- JSON response nguyên bản riêng từng ảnh: `data/mocks/responses/`.
- Index nối ảnh → JSON response/hash: `data/mocks/responses/index.json`.
- JSON nguyên bản của ảnh `data/anh_1.png`: `data/mocks/responses/anh_1.json`.

Recording chọn response theo SHA-256 của PNG normalized. Body UTF-8 và SHA-256
được lấy từ raw response online, không tạo kết quả bằng tay và không serialize
lại body. Text/bbox sai của lần online cũng được giữ nguyên khi chạy mock.
Ảnh không có recording bị từ chối thay vì nhận text của một ảnh khác.

Chạy offline khi server tắt, không cần sửa `.env`:

```bash
.venv/bin/python -m src.hunyuan_ocr --input-dir data/bai-001 \
  --mock-recording data/mocks/hunyuan_live.json
```

Có thể thay `data/bai-001` bằng `data/1`, `data/formula` hoặc `data` (ảnh ở cấp
trực tiếp; scanner không đệ quy). Giữ cùng ảnh và preprocessing config để hash
normalized khớp recording. Dùng CLI mặc định sinh run ID mới để không overwrite.

Các run replay đã kiểm:

| Input | Run offline | Ảnh/crop khớp |
| --- | --- | --- |
| `data/1` | `replay-20261210-217ac438-1` | 3 ảnh / 16 crop |
| `data/bai-001` | `replay-20261210-217ac438-bai-001` | 3 ảnh / 72 crop |
| `data/formula` | `replay-20261210-217ac438-formula` | 1 ảnh / 11 crop |
| `data` | `replay-20261210-217ac438-root` | 1 ảnh / 19 crop |

Đã chặn `requests.post` và `Session.request` trong lần kiểm offline: **0 request
mạng**. Với cả 8 ảnh: normalized PNG hash, raw response bytes, text, bbox,
warnings, overlay bytes và toàn bộ 118 crop bytes khớp lần online. SHA-256 ảnh
nguồn vẫn khớp trước và sau chạy. CLI trả exit 2 do giữ nguyên preprocessing review.

Bằng chứng máy đọc được:

- [Summary online](../outputs/hunyuan_checks/live-20261210-217ac438/summary.json).
- [Đối chiếu offline](../outputs/hunyuan_checks/live-20261210-217ac438/offline_verification.json).

Suite sau bổ sung recording: **313 passed, 62 subtests passed**. Mười test mới
kiểm export capture HTTP, replay đúng ảnh, byte identity, không gọi mạng, từ chối
ảnh lạ, tamper/hash/status/schema/duplicate và không overwrite recording.
Không đo CER/WER và không coi review_required là approval nội dung OCR.
