# SVTR CPU inference

Stage `src/svtr/` nhận crop độc lập hoặc một classification run đã hoàn tất.
Dòng `text` và `mixed` được nhận dạng; `formula` ghi `skipped` với
`skip_reason="FORMULA_ONLY"` và không đọc ảnh. Với delimiter hợp lệ, có chữ cái
Unicode ngoài công thức là `mixed`, kể cả chữ tiếng Việt hoặc nhãn `(II)`;
chỉ số, khoảng trắng, dấu câu và ký hiệu ngoài công thức vẫn là `formula`.
Ví dụ `Ta có $$x=1$$` chạy SVTR, còn `1. $$x=1$$.` được bỏ qua.
Giữ các delimiter `$...$`, `$$...$$`, `\(...\)` và `\[...\]` của classifier.
Delimiter lỗi cũng là `mixed`: chạy SVTR và giữ cảnh báo nguồn. Dòng `text`
rỗng hoặc chỉ có số vẫn chạy như trước. SVTR nhận toàn bộ crop dòng, chưa tách
riêng phần chữ ngoài công thức; Hunyuan content/LaTeX được giữ nguyên.
Không gọi API, đọc `.env`, truyền Hunyuan content vào recognizer hoặc ghi đè
artifact upstream. Chưa thực hiện comparison, verification với Hunyuan hoặc sửa chữ.

## Cài đặt và chuẩn bị model

Runtime đã kiểm trên Linux x86_64, Python 3.12.3, PaddlePaddle CPU 3.0.0,
OpenCV headless 4.11.0.86 và NumPy 1.26.4. Không cần CUDA hoặc source PaddleOCR.

```bash
.venv/bin/python -m pip install -r requirements-svtr-cpu.txt
.venv/bin/python -m src.svtr.prepare \
  --source-bundle ../IT3150-3Minh/models/inference/paddle-20261205-02/svtr
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr.verify
```

`--source-bundle` là thư mục export có sẵn, có thể thay bằng thư mục đã tải về
trên máy khác. Sau import, runtime không còn phụ thuộc repo cũ. Không export lại
checkpoint hoặc tự tải model. `--training-bundle` mặc định
`models/svtr_viethtr_bundle/`; `--model-dir` mặc định
`models/inference/svtr_viethtr/` (định vị từ repository chứa source code).

Importer kiểm hash mọi file, checkpoint nguồn, dictionary, architecture và commit
PaddleOCR so với training bundle. Giữ nguyên manifest export, dictionary và báo cáo
`verification.json` lịch sử. `import_report.json` ghi digest manifest training hiện tại
và digest lịch sử: hai digest này khác nhau trong bundle đang dùng, dù từng file
checkpoint/dictionary/architecture và revision khớp. Không ghi lại provenance cũ.
Destination có sẵn hoặc cây destination có symlink bị từ chối.

Bundle gồm `inference.json`, `inference.pdiparams`, `dictionary.txt`,
`architecture.yml`, manifest, tensor fixtures và báo cáo. Thư mục inference nằm
ngoài Git; giữ source import và training bundle ở nơi lưu model của dự án.

Verifier chạy tensor fixtures bằng predictor CPU, kiểm `allclose` với
`rtol=1e-4`, `atol=1e-5`, decoded text trùng reference và không import `ppocr`.
Report mới là `verification_local.json`, không ghi đè report cũ; kiểm lại có thể
truyền `--report <new-path>`. Đây là kiểm tensor parity, không phải OCR accuracy.

## Preprocessing cho crop dài

Với crop `W×H`, chiều cao sau pad là:

```python
padded_height = max(H, ceil(W * 48 / 800))
top = (padded_height - H) // 2
bottom = padded_height - H - top
```

Thêm trắng pixel `255` trên/dưới, giữ toàn bộ pixel crop trong ảnh mới. Chuyển
BGR ba kênh (grayscale được nhân ba kênh, transparency được ghép trên nền trắng),
resize OpenCV linear cao 48, rộng `ceil(48*W/padded_height)` ≤800. Chuyển CHW
float32, normalize `(x/255-.5)/.5`, thêm phải bằng **0 sau normalize** cho đủ 800.
Không augmentation, deskew lại, truncate, ép ngang hoặc chia dòng.

Ví dụ `2000×80` → pad trên/dưới `20/20` → ảnh `2000×120` → resize `800×48`.
Chữ giữ tỷ lệ nhưng nhỏ hơn; model vẫn chỉ có 200 timestep CTC. Padding không
bảo đảm nhận dạng được mọi dòng dài. Tổng pixel ảnh sau pad mặc định ≤40 triệu;
vượt budget làm dòng failed. API recognizer cho phép đặt `max_pixels` khi khởi tạo.

Policy thực tế `vertical_white_padding` được ghi trong metadata run, cùng version,
normalization, màu, tensor shape và budget. Manifest export lịch sử vẫn mô tả
chính sách squeeze của adapter cũ; runtime không dùng chính sách đó.

## API và CLI

```python
from src.svtr import SVTRRecognizer
from src.svtr.pipeline import run_svtr

recognizer = SVTRRecognizer()  # load một lần, CPU, batch 1, một thread
prediction = recognizer.recognize("data/crop.png")
# text, confidence, status, issues, elapsed_seconds, preprocessing, model_input

report = run_svtr(
    "outputs/line_classification/<run-id>/manifest.json",
    artifact_root=".", run_id="svtr-local-001", recognizer=recognizer,
)
```

`recognize()` không lưu ảnh mặc định; có thể truyền `input_path` để lưu ảnh pad.
Stage luôn lưu ảnh pad riêng và đọc đúng bytes đã kiểm SHA-256 qua
`recognize_bytes()`. Nhờ đó không đọc lại crop sau khi kiểm hash.

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr \
  --classification-manifest outputs/line_classification/<run-id>/manifest.json \
  --artifact-root . --run-id svtr-local-001

OMP_NUM_THREADS=1 .venv/bin/python -m src.svtr \
  --crop data/crop.png --run-id svtr-crop-001
```

Hai đầu vào loại trừ nhau. Manifest tương đối được hiểu từ `--artifact-root`;
manifest/sidecar/crop của classification phải nằm trong root, kể cả sau resolve
symlink. Crop độc lập có thể là đường dẫn tuyệt đối ngoài root và được snapshot
vào output. `--model-dir` tương đối được hiểu từ working directory, mặc định là
đường dẫn model trong repo. Run ID tự sinh bằng UTC timestamp + UUID nếu bỏ qua.

## Artifact và lỗi

```text
outputs/svtr/<run-id>/
  started.json
  classification_manifest.json        # snapshot byte-for-byte
  page_0001/
    recognition.json
    ocr.json                           # Hunyuan OCR + classification + SVTR
    recognition_inputs/line_0001.png   # chỉ khi cần vertical padding
  manifest.json                       # completion, ghi cuối
  failure.json                        # chỉ khi run-level error
```

Chế độ một crop có `source_crop` (nguyên bytes, giữ định dạng gốc),
`recognition.json` và `recognition_inputs/` ngay dưới run directory.

Mỗi prediction giữ page/line ID, reading order, bbox, crop path/hash và label;
không chứa bản sao `hunyuan_content`. Nối về nội dung OCR qua provenance
classification. `model_input` chỉ đến crop nguồn hoặc PNG đã pad và có hash.
Metadata preprocessing có kích thước gốc/padded/resized, padding trên/dưới,
valid ratio và `LONG_LINE_VERTICAL_PADDED` nếu có pad.

Sau recognition, stage tự tạo thêm `page_XXXX/ocr.json` bằng cách mở bản OCR
Hunyuan nguồn đã kiểm hash và bổ sung metadata. Giữ nguyên tất cả trường gốc,
bao gồm `run_id`, `status`, `issues`, text, bbox, transforms và thứ tự dòng.
Mỗi dòng thêm `label`, `classification` và khối `svtr` chứa `text`, `confidence`,
`status`, `issues`, timing, preprocessing và model input. Formula giữ
`svtr.status="skipped"`, text/confidence là null. Không chọn kết quả cuối hoặc
suy agreement giữa hai model.

Khối `svtr` cấp trang chứa run/model/provenance/counts/status SVTR và đường dẫn/hash
`recognition.json`. Status cấp ngoài vẫn là status OCR gốc; đọc `svtr.status`
để biết kết quả stage mới. Manifest SVTR thêm `ocr_path`, `ocr_sha256` từng trang.
Join theo line ID và đối chiếu inventory, nội dung OCR, geometry/crop reference;
nguồn thiếu/sai hash hoặc join không khớp khiến trang failed với
`SVTR_OCR_ENRICHMENT_ERROR`, không tạo JSON tổng hợp sai. `recognition.json` vẫn
giữ các prediction đã chạy. Chế độ crop độc lập không có Hunyuan nguồn nên chỉ
tạo recognition như trước.

Greedy CTC gộp token lặp liên tiếp rồi bỏ blank ID 0, dictionary giữ nguyên
401 entry và space ID 402 (403 lớp). Không trim/sửa/normalize prediction.
Confidence là mean probability token được giữ, chưa calibration. Text không có
ký tự hiển thị ghi `empty_prediction`, confidence `null`.

Manifest/sidecar được kiểm stage/version, hash, identity, reading order, nhãn,
inventory/counts và crop reference. Nhãn không được tính lại. Crop text/mixed được
kiểm bytes/hash và kích thước so với bbox; cả text có Hunyuan content rỗng vẫn chạy.

- Sai manifest: từ chối trước khi tạo run.
- Sidecar thiếu/hỏng/sai hash: trang failed; tiếp tục trang sau.
- Crop thiếu/hỏng/sai hash/sai kích thước, quá budget hoặc inference lỗi: dòng
  failed; tiếp tục dòng sau. Trang có lỗi recognition là failed.
- Prediction rỗng: trang review_required; padding warning tự nó không nâng status.
- Giữ upstream failed/review_required và issues. Trang không có text/mixed không load
  model; trường `model` là `null` nếu cả run không dùng recognizer.
- Không ghi đè run; lỗi model initialization hoặc ghi artifact không publish
  completion manifest. Không retry/fallback sang model khác.

Run có failure trả CLI 1; có review và không failure trả 2; còn lại trả 0.
`content_status` trong output trang giữ inventory của nguồn classification,
không mô tả việc SVTR có trả text hay không. Dùng `counts` và line status để đọc
kết quả SVTR: `recognized`, `empty`, `skipped`, `failed`.

## Kiểm thử

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/test_svtr_*.py -q
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
```

Tests dùng bundle nhỏ/fake predictor cho integrity, provenance, chọn dòng,
partial failures và immutable artifacts; preprocessing tests dùng OpenCV thật.
Preprocessing tests được skip khi chưa cài dependencies SVTR. Kiểm model thật
bằng verifier và smoke CLI trên classification run; không suy CER/WER từ smoke.

Kiểm tra local ngày 10/12/2026:

- CPU parity đạt cả `random_0`, `random_1` (batch 2) và `zero`, max absolute
  difference bằng 0; báo cáo ở `models/inference/svtr_viethtr/verification_local.json`.
- Run `outputs/svtr/svtr-cpu-20261210-bfac07d4/`: nhận dạng 8 dòng text,
  skip 3 dòng, không empty/failure; giữ `review_required` từ classification nguồn.
- Hai crop `1116×55` và `1112×60` được pad lần lượt `6/6` và `3/4` pixel,
  resize thành `800×48` và `797×48`. Tổng recognition timing khoảng 19.69 giây
  (không gồm model initialization); không coi là benchmark phần cứng tổng quát.
- `smoke_check.json` trong run ghi hash nguồn không đổi. Chế độ một crop
  cũng chạy thành công ở run cùng tên có hậu tố `-crop`.
- Regression sau bổ sung JSON tổng hợp: 439 tests và 62 subtests đạt.
