# VLM Pipeline — Preprocessing + HunyuanOCR + Classification + SVTR/MFR + Construct

Branch `vlm-pipeline` có preprocessing local, HunyuanOCR Remote API client
và stage Line Classification/SVTR/MFR/Document Construct chạy offline. SVTR nhận
crop text, MFR nhận crop formula; hai nhánh chạy CPU độc lập rồi ghép trong Construct.
Construct xuất JSON/Markdown/TXT,
chỉ yêu cầu review khi SVTR confidence thấp và khác Hunyuan. Chưa tích hợp
Verification đầy đủ, giao diện Human Review, RAG hoặc grading.

## Cài đặt

Dùng Python 3.10+ (runtime dùng để kiểm thử: Python 3.12.3):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

Runtime cơ bản gồm Pillow, NumPy, JSON Schema, Requests, python-dotenv và test
runner; SVTR/MFR dùng thêm dependencies/model riêng bên dưới. Remote mode
cần endpoint HunyuanOCR đang hoạt động; mock mode chạy hoàn toàn offline.

## Chạy preprocessing

Đặt ảnh PNG/JPEG/TIFF trong `data/input/`, sau đó chạy từ repository root:

```bash
.venv/bin/python -m src.preprocessing --input-dir data/input
```

Output được ghi mới tại `outputs/preprocessing/<run-id>/`: ảnh grayscale PNG,
ma trận transform, sidecar metadata, scan inventory, bundle và manifest.
Ảnh gốc không bị thay đổi. Các lần chạy cũ không bị ghi đè.

Cấu hình ở `examples/preprocessing_config.json`. Có thể thu nhỏ ảnh bằng cách
đặt `target_long_edge` thành số pixel mong muốn, ví dụ `2000`, và giữ
`allow_upscale: false`. Mặc định `target_long_edge: null` giữ nguyên kích thước.
Profile mặc định tắt denoise/deskew; vẫn xử lý EXIF. Xem [hướng dẫn chi tiết](docs/preprocessing.md)
để đặt orientation hints hoặc cấu hình deskew.

CLI trả 0 khi thành công, 2 khi có trang cần kiểm tra và 1 khi có lỗi.
Không có orientation hint có thể trả 2 nhưng vẫn lưu ảnh và metadata.

## Thành phần

| Đường dẫn | Vai trò |
| --- | --- |
| `src/preprocessing/` | Đọc ảnh, EXIF, grayscale, denoise/deskew tùy chọn, resize, transforms, batch CLI |
| `src/hunyuan_ocr/` | API client, strict response validation, bbox pixel, overlay, crop, traceability và CLI |
| `src/line_classification/` | Phân loại text/formula/mixed từ delimiter, metadata giải thích và CLI offline |
| `src/svtr/` | Import/kiểm định model, pad trắng dòng dài, Paddle CPU recognition và artifact độc lập |
| `src/mfr/` | Pix2Text MFR ONNX CPU, pad trắng giữ tỷ lệ công thức, prediction độc lập |
| `src/document_construct/` | Resolve nội dung, kiểm inventory, ghép dòng/trang và xuất JSON/MD/TXT offline |
| `examples/hunyuan_response.json` | Fixture khôi phục từ 19 dòng API thực tế người dùng cung cấp |
| `src/contracts/`, `schemas/` | Dependency xác thực metadata dùng chung; giữ contract v2 và CLI validator hiện có |
| `examples/preprocessing_*.json` | Config và sidecar fixture tổng hợp |
| `examples/pipeline_scenarios.json` | Fixture contract tổng hợp dùng bởi regression tests; không phải pipeline OCR đã triển khai |
| `examples/segmentation_bundle.json` | Fixture tổng hợp kiểm việc preprocessing mới lưu lịch sử và xóa kết quả detection cũ khỏi trạng thái hiện hành |
| `tests/` | Test preprocessing và regression tests của contract dùng chung |

Các trường OCR/formula trong canonical schema v2 được giữ để tương thích metadata.
Stage HunyuanOCR xuất sidecar/index riêng, chưa xuất canonical bundle có kết quả
verification. API Python, CLI, cấu hình và artifact preprocessing giữ nguyên.

## Chạy HunyuanOCR

Sao chép `.env.example` thành `.env`, điền URL đầy đủ đến `/ocr`, token và
timeout. Client gửi `POST` multipart field `image`, header Bearer như API Colab.

```bash
# Remote: gọi preprocessing hiện có rồi gửi normalized PNG đến API.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/input

# Offline: replay 19 dòng fixture, không gọi API và không cần token/GPU.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/input \
  --mock-response examples/hunyuan_response.json

# Offline từ kết quả online đã ghi: mỗi ảnh dùng đúng response của nó.
.venv/bin/python -m src.hunyuan_ocr --input-dir data/bai-001 \
  --mock-recording data/mocks/hunyuan_live.json

# Tiêu thụ một preprocessing run đã hoàn tất, không preprocessing lại.
.venv/bin/python -m src.hunyuan_ocr \
  --preprocessing-manifest outputs/preprocessing/<run-id>/manifest.json
```

Output mới ở `outputs/hunyuan_ocr/<run-id>/`: raw response bytes, metadata HTTP,
OCR JSON, overlay và crop từng dòng. Text giữ nguyên, không sửa chính tả. Mock
chỉ replay fixture, không nhận dạng ảnh đầu vào. Xem [hướng dẫn HunyuanOCR](docs/hunyuan_ocr.md)
và [kế hoạch triển khai](docs/hunyuan_integration_plan.md).

`--mock-recording` kiểm SHA-256 của ảnh normalized và replay nguyên body JSON
đã nhận online; ảnh chưa có trong recording sẽ báo `MOCK_IMAGE_NOT_RECORDED`.
File `data/mocks/hunyuan_live.json` và các response riêng trong
`data/mocks/responses/` được tạo khi chạy ảnh local, nằm ngoài Git cùng `/data/`.
Kết quả kiểm tra thực tế ở [báo cáo live/offline](docs/hunyuan_live_check.md).

## Chạy Line Classification

Đọc một OCR run đã hoàn tất, không gọi API hoặc đọc `.env`:

```bash
.venv/bin/python -m src.line_classification \
  --ocr-manifest outputs/hunyuan_ocr/<ocr-run-id>/manifest.json \
  --run-id <classification-run-id>
```

Output mới tại `outputs/line_classification/<run-id>/`. Dòng có vùng toán trong
delimiter hợp lệ và không có chữ cái bên ngoài là `formula` (kể cả `$x=1$.`);
có chữ cái ngoài delimiter hoặc delimiter lỗi là `mixed`.
Không có delimiter là `text`, kể cả `x^2+2x=0`.
Delimiter lỗi kèm metadata cảnh báo. Không có nhãn `unknown`.
OCR nguồn, text, bbox, crop và thứ tự dòng được giữ nguyên. Xem
[rule, metadata và artifact](docs/line_classification.md).

## Chạy SVTR trên CPU

```bash
.venv/bin/python -m pip install -r requirements-svtr-cpu.txt

# Import bản export hiện có; chỉ cần làm một lần trên mỗi máy.
.venv/bin/python -m src.svtr.prepare \
  --source-bundle ../IT3150-3Minh/models/inference/paddle-20261205-02/svtr
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr.verify

# Chỉ chạy recognition cho label=text, giữ nguyên artifact nguồn.
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr \
  --classification-manifest outputs/line_classification/<run-id>/manifest.json

# Hoặc nhận dạng một crop độc lập.
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr --crop data/crop.png
```

Model mặc định ở `models/inference/svtr_viethtr/`, output mới tại
`outputs/svtr/<run-id>/`. Crop dài được pad trắng trên/dưới trước resize giữ tỷ lệ;
không ép ngang hoặc cắt chữ. Mỗi trang có thêm `ocr.json` tổng hợp: giữ nguyên
OCR Hunyuan, thêm label/classification và prediction `svtr` cho từng dòng.
Xem [SVTR: API, preprocessing và artifact](docs/svtr.md).

## Chạy MFR trên CPU

```bash
.venv/bin/python -m pip install torch==2.7.1+cpu --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements-mfr-cpu.txt
OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 .venv/bin/python -m src.mfr \
  --classification-manifest outputs/line_classification/<run-id>/manifest.json
```

MFR dùng bundle local ở `models/mfr/`, chỉ nhận dòng formula. Pad nền trắng cân
hai phía thành ảnh vuông rồi resize 384×384 để giữ tỷ lệ công thức. MFR và SVTR
cùng nhận classification manifest, không phụ thuộc output của nhau. Output mới
ở `outputs/mfr/<run-id>/`, có prediction và OCR enriched riêng. Xem
[hướng dẫn model, padding và ghép hai nhánh](docs/mfr.md).

## Chạy Document Construct

Đọc output đã hoàn tất, không chạy lại model hoặc gọi API:

```bash
.venv/bin/python -m src.document_construct \
  --input-manifest outputs/svtr/<run-id>/manifest.json \
  --mfr-manifest outputs/mfr/<mfr-run-id>/manifest.json \
  --artifact-root . --run-id construct-001
```

`--mfr-manifest` là tùy chọn; ghép MFR yêu cầu cùng classification run và hash
với input chính (SVTR hoặc Classification). JSON giữ cả hai prediction; Construct
không cần ảnh hoặc runtime inference.

Cũng nhận manifest HunyuanOCR/Classification và SVTR cũ chưa có `ocr.json`
tổng hợp. Mỗi run mới ở `outputs/document_construct/<run-id>/` có
`document.json`, `document.md`, `document.txt`, snapshot input và completion manifest.
JSON là nguồn có cấu trúc chính thức; MD/TXT chỉ chứa nội dung được chọn, không
chèn nhãn. Markdown chưa bảo đảm bố cục hiển thị từng dòng; Human Review nên
render từ JSON.

Ưu tiên nội dung cuối đã xác nhận, sau đó SVTR cho text; fallback Hunyuan khi
SVTR thiếu/lỗi/rỗng. Formula/mixed/unknown giữ Hunyuan. MFR chỉ bổ sung prediction; chưa tích hợp MFD.
Chỉ tạo `pending_review` cho text có SVTR thành công, confidence **<0.95** và
khác Hunyuan sau NFC; đổi ngưỡng bằng `--svtr-review-threshold`. Không tự gán
agreement hoặc reviewed, kể cả hai model giống nhau.

`is_complete` chỉ nói inventory; `is_provisional`/`is_fully_verified` nói trạng
thái xác nhận các dòng hiện diện. Dòng chưa đối chứng không tự vào hàng đợi review.
Exit `2` vẫn là export hoàn tất có cảnh báo/chưa xác nhận, không phải crash.
Exit `1` có thể có partial output; kiểm `export_completed` và manifest.
Việc chấm điểm phải kiểm riêng completeness, verification và lỗi dữ liệu.
Xem [contract, partial output và ví dụ](docs/document_construct.md).

## Kiểm thử

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m src.preprocessing --help
```

Test preprocessing dùng ảnh tổng hợp. Test OCR dùng fixture 19 dòng thực tế và
HTTP server local để kiểm upload, raw/schema, geometry/crop, timeout, mất kết
nối và no-content. Không cần GPU, không gọi Colab, chưa đo CER/WER.
