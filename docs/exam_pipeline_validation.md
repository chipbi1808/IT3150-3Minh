# Evidence: local → Colab → document.md

Ngày: 14/12/2026. Branch: `feature/llm-correction-local`.
Phạm vi thực hiện: runner local, tests, hướng dẫn và source bàn giao.
**Colab/GPU và DeepSeek thật được hoãn theo yêu cầu người dùng.**

## Kết quả đã kiểm

| Kiểm tra | Kết quả |
| --- | --- |
| Notebook/deployment baseline | 53 tests pass, 1.47s; Run all smoke/tunnel/startup/cleanup gates |
| Runner riêng | 50 tests pass, 3.46s; ảnh/order, HTTP, correction/export, retry/resume và lineage |
| Full regression | **1.218 tests + 65 subtests pass, 71.29s**; một warning TestClient/httpx có sẵn |
| Canonical contract CLI | Pass: v2, 6 pages, 2 formula regions, 2 text lines |
| CLI/runtime | `src.exam_pipeline --help` đạt; fresh interpreter chặn Torch/Paddle/Transformers/OpenCV vẫn import/help được |
| Mutation review | Bỏ guard yêu cầu retry correction làm regression test fail; đã khôi phục source trước full suite |
| Input thật | `data/bai-001/1.png`, `2.png`, `3.png` decode/format/bytes/pixels hợp lệ; chưa gửi model/API |
| Diff | `git diff --check` đạt; source không thêm dependency hoặc đổi baseline OCR |

Full suite chạy với source sau khi hoàn tất các sửa lỗi JPEG truncated, validation
summary trước request và CLI error `CORRECTION_RETRY_REQUIRED`. Commit chứa
source được ghi trong `source.json` của gói bàn giao; tài liệu cập nhật sau full
run không làm thay đổi source đã kiểm.

Lệnh kiểm:

```bash
.venv/bin/python -m pytest tests/test_exam_pipeline.py -q
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m src.exam_pipeline --help
git diff --check
```

## Các ca integration và phục hồi

- HTTP thật trên localhost kiểm multipart PNG, field `image`, Bearer token và
  nguyên bytes ảnh. Provider HTTP boundary được giả lập nhưng DeepSeek client,
  prompt/edit parsing, guard, batching, corrected JSON và renderer chạy thật.
- Ảnh 1 thành công / ảnh 2 lỗi 502 / ảnh 3 thành công: progress partial, giữ hai
  JSON, không gọi correction và không xuất Markdown giả hoàn chỉnh. Resume với
  retry tường minh chỉ gửi lại ảnh 2, sau đó ghép đúng thứ tự 1→2→3.
- 401 block; 429/503 xác nhận chưa nhận job mới được retry qua health idle;
  504 giữ phần đã lưu; timeout giữ unknown_outcome và không tự gửi trùng.
- Correction provider lỗi giữ original/warning và xuất Markdown exit 2. Chỉ
  artifact không warning mới exit 0; incomplete/error exit 1.
- Ngắt trước khi lưu corrected cần `--retry-correction`; corrected đã publish
  được adopt khi hash/source/guard hợp lệ. Lỗi export giữ corrected để tiếp tục
  offline; Markdown đã publish trước ngắt được kiểm bytes, không ghi đè.
- Thay ảnh/thứ tự/source/corrected/Markdown/summary hoặc symlink bị từ chối.
  Corrupt summary của run partial bị chặn trước request mới. Output directory
  lạ không bị ghi đè; runner lock ngăn hai invocation cùng điều phối một run.
- CLI chỉ đọc `.env` ở cwd, environment ưu tiên, không nội suy key `${...}`;
  tests dùng key giả và xác nhận stdout/stderr không chứa key.

Review theo correctness/readability/architecture/security/performance đã hoàn
tất: runner giữ orchestration trong `src/exam_pipeline/`, tái dùng capture/
correction/renderer; các stage cũ không đổi. Không tạo network retry hoặc rule
chọn prediction mới. Input local được kiểm trước request; JPEG được decode
thực vì riêng `verify()` không xác nhận toàn pixel stream. State được kiểm
trước resume, nguồn/hashes được đối chiếu trước khi dùng artifact đã lưu.

## Chưa xác minh bằng model/API thật

Endpoint cấu hình ở đầu phiên trả HTTP 404 tại `/health`; không có browser/
Colab runtime kết nối. Sau đó người dùng yêu cầu hoãn lượt kiểm thử thật.
`.env` có cấu hình DeepSeek; không in key, không sửa file và không gọi API trả
phí trong lượt triển khai. Không có số đo chất lượng OCR/CER/WER, VRAM hoặc
chất lượng DeepSeek thật mới từ các tests trên.

E02 và E07 vẫn pending, cùng checkpoint GPU/D07 cũ tương ứng. Việc hoàn tất
runner và docs không đóng thay các mục cần evidence thật.

## Lượt kiểm sau của người dùng

1. Mở notebook Run all đi kèm source mới; upload bundle nếu source chưa có trên
   remote, checkout revision đúng `source.json`. Chuẩn bị weights/Secrets/GPU,
   giữ smoke gates và chờ API READY.
2. Cập nhật `.env` local với URL `/ocr`; key OCR khớp Secrets, key DeepSeek giữ
   local. Chạy [lệnh cho ba ảnh PNG](exam_pipeline.md#chạy-một-đề), output mới.
3. Kiểm đủ 3 ảnh trong progress/manifest, một document.md, originals giữ nguyên;
   xem warnings và mọi edit, đối chiếu math/số với OCR và nội dung với ảnh.
4. Lưu reports GPU/parity/model/config/precision/timing/VRAM và status/batch
   DeepSeek thật. Fallback toàn bộ không chứng minh DeepSeek thành công.
5. Kiểm partial→resume chỉ gửi ảnh còn thiếu; export riêng corrected JSON khi
   tắt Colab. Đánh dấu E02/E07 hoàn tất sau khi đủ evidence, giữ lỗi chất lượng
   hoặc giới hạn bố cục trong báo cáo.

Ảnh, keys, weights và output riêng nằm ngoài Git. Gói bundle/source metadata
đặt trong `outputs/handoff-20261214-exam-pipeline/`, không tự push/merge/upload.
