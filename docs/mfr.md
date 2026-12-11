# MFR CPU inference

Stage `src/mfr/` nhận classification manifest hoặc một crop độc lập. Chỉ dòng
`formula` được nhận dạng; `text`/`mixed` ghi `skipped` và không mở crop. MFR và
SVTR là hai nhánh độc lập từ cùng classification run; không cần chạy SVTR trước.
Recognizer chỉ nhận bytes ảnh, không nhận nội dung Hunyuan.

## Model và runtime

Bundle đã copy ở `models/mfr/`, gồm encoder/decoder ONNX, config và tokenizer.
`src/mfr/bundle_manifest.json` giữ revision Pix2Text MFR 1.5 cùng SHA-256 của tám
file, đối chiếu từ manifest model ở worktree trước. Runtime không phụ thuộc
worktree cũ, không tải weights/tokenizer, export lại hoặc gọi API.

```bash
.venv/bin/python -m pip install torch==2.7.1+cpu \
  --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements-mfr-cpu.txt
```

Runtime: Torch CPU 2.7.1, Transformers 4.52.3, Optimum 1.26.1, ONNX Runtime
1.23.2, ONNX 1.18.0 và tokenizers 0.21.4. Không cần CUDA/Pix2Text/MFD.
Model mặc định được định vị từ repository chứa source; `--model-dir` tường minh
được hiểu từ working directory. Weights nằm ngoài Git; manifest nhỏ nằm trong source.

## Padding giữ tỷ lệ công thức

Với crop `W×H`, đặt `S=max(W,H)`, pad nền trắng RGB 255 thành `S×S`:

```python
left = (S - W) // 2
right = S - W - left
top = (S - H) // 2
bottom = S - H - top
```

Giữ nguyên toàn bộ pixel crop trong ảnh pad. Grayscale chuyển RGB; transparency
được ghép trên nền trắng. TrOCRProcessor resize ảnh vuông bằng Pillow bicubic
về `384×384`, chuyển CHW float32 và normalize `(x/255-.5)/.5` theo bundle.
Không center crop, ép tỷ lệ, cắt dòng, deskew lại hoặc chia công thức.

- `1200×100` → pad trên/dưới `550/550` → `1200×1200` → `384×384`.
- `100×1200` → pad trái/phải `550/550` → `1200×1200` → `384×384`.
- Pad lẻ: phần thừa thêm vào bên phải/dưới.

Budget mặc định `S² ≤ 40 triệu` pixel được kiểm trước khi decode/allocate ảnh
vuông; vượt budget làm dòng failed. API cho phép đặt `max_pixels` khi tạo
recognizer. Công thức dài vẫn có thể mất chi tiết do thu nhỏ; padding chỉ giữ tỷ lệ,
không bảo đảm accuracy. Đây là thay đổi preprocessing so với bundle resize trực
tiếp ban đầu, không sửa config hoặc provenance model lịch sử.

Stage lưu ảnh RGB đã pad trước resize ở `recognition_inputs/line_XXXX.png`, có
path/hash riêng. Metadata ghi policy/version, original/padded/resized size,
`padding_left_top_right_bottom`, scale, warnings, normalization và interpolation.
Crop/bbox/hash nguồn giữ nguyên. `MFR_SQUARE_PADDED` tự nó không nâng status.

## API và CLI

```bash
OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 .venv/bin/python -m src.mfr \
  --classification-manifest outputs/line_classification/<classification-id>/manifest.json \
  --artifact-root . --run-id mfr-001

OMP_NUM_THREADS=1 HF_HUB_OFFLINE=1 .venv/bin/python -m src.mfr \
  --crop data/formula.png --run-id mfr-crop-001 --max-new-tokens 1024
```

```python
from src.mfr import MFRRecognizer
from src.mfr.pipeline import run_mfr

recognizer = MFRRecognizer()
prediction = recognizer.recognize("data/formula.png")
report = run_mfr(classification_manifest, ".", "mfr-001", recognizer=recognizer)
```

Hai input CLI loại trừ nhau. Manifest và path metadata nằm trong artifact root,
kể cả sau resolve symlink. Crop độc lập được snapshot nguyên bytes và có thể
nằm ngoài root. Run ID tự sinh nếu bỏ qua; không ghi đè run có sẵn.

Generation greedy, batch 1, ONNX CPU một thread, `use_cache=False`, mặc định
1024 token; `--max-new-tokens` nhận integer 1–1024. Giữ raw LaTeX, không trim,
thêm delimiter hoặc sửa toán. Confidence luôn `null` vì chưa hiệu chuẩn.

- `ok`: output có ký tự hiển thị và kết thúc EOS.
- `uncertain`: output có chữ nhưng không có EOS, có thể bị cắt do token limit.
- `empty_prediction`: output không có ký tự hiển thị.
- `failed`: lỗi input/inference; giữ issues và metadata input nếu đã chuẩn bị được.
- `skipped`: dòng không phải formula; text/confidence/input là null.

## Artifact và lỗi

```text
outputs/mfr/<run-id>/
  started.json
  classification_manifest.json
  page_0001/
    recognition.json
    ocr.json
    recognition_inputs/line_0004.png
  manifest.json
```

Mỗi prediction giữ page/line ID, reading order, label, bbox, crop path/hash và
timing. `ocr.json` giữ nguyên Hunyuan và thêm classification cùng khối `mfr` ở
trang/dòng; không thay kết quả Hunyuan hoặc tự xác nhận agreement.

Counts gồm `recognized`, `empty`, `uncertain`, `skipped`, `failed`. Giữ status
upstream; empty/uncertain nâng thành review_required, lỗi recognition làm failed.
Chỉ load model khi có formula crop hợp lệ. Manifest sai bị từ chối trước khi tạo
run; sidecar lỗi chỉ làm trang failed, crop/inference lỗi chỉ làm dòng failed.
Lỗi model initialization hoặc ghi artifact không publish completion manifest;
`failure.json` ghi lỗi run. CLI trả 0/2/1 cho success/review_required/failed.

## Ghép với SVTR trong Construct

```bash
.venv/bin/python -m src.document_construct \
  --input-manifest outputs/svtr/<svtr-id>/manifest.json \
  --mfr-manifest outputs/mfr/<mfr-id>/manifest.json \
  --artifact-root . --run-id combined-001
```

Hoặc dùng classification manifest làm input chính để ghép riêng MFR. Hai nhánh
phải có cùng classification run ID và SHA-256 manifest. Construct join theo
`page_id`/`line_id`, kiểm metadata/hash/provenance, giữ cả hai prediction trong
`document.json` và snapshot hai manifest. Không cần ảnh/model/runtime inference.

**Formula xuất MD/TXT vẫn dùng Hunyuan hoặc final đã xác nhận.** MFR chỉ bổ sung
prediction, không tạo pending_review hoặc agreement. Policy text/SVTR giữ nguyên.
Lỗi MFR từng trang được ghi error và không ghép prediction của trang đó; các dòng
hợp lệ từ input chính vẫn được export. Manifest MFR sai bị từ chối trước tạo run.

## Kiểm thử

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_mfr_*.py tests/test_document_construct_mfr.py -q
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
```

Tests không cần model runtime. Smoke model thật dùng crop formula/classification
run đã lưu, không gọi Hunyuan hoặc suy luận CER/accuracy từ một ví dụ.

Kiểm local ngày 10/12/2026:

- Run `outputs/mfr/mfr-padding-smoke-f734d56e/` nhận dạng một formula, skip mười
  dòng text/mixed, không empty/uncertain/failed. `review_required` kế thừa upstream.
- Crop `341×57` pad trên/dưới `142/142` thành `341×341`, resize `384×384`.
  Tensor processor khớp reference square-padding + bicubic + normalization
  với `atol=1e-6`; SHA-256 crop/model/artifact nguồn không đổi.
- Chế độ crop riêng thành công ở run cùng tên có hậu tố `-crop`.
- Construct `outputs/document_construct/mfr-padding-smoke-f734d56e/` giữ cả
  prediction SVTR và MFR; MD/TXT trùng byte-for-byte với Construct trước đó.
  Công thức vẫn chọn Hunyuan, không tạo review request MFR. Các run có
  `smoke_check.json` lưu kết quả kiểm tra.
