# HunyuanOCR Remote API integration

Stage mới trong `src/hunyuan_ocr/`, nối sau preprocessing qua manifest đã hoàn
tất. Không thay đổi source, API hoặc artifact của preprocessing. Phạm vi hiện
tại: nhận line bbox/text, validate, đổi tọa độ, vẽ overlay và lưu crop.
[Line Classification](line_classification.md) là stage riêng sau OCR, không sửa
output này. Chưa tích hợp SVTR, MFR, verification, RAG hoặc grading.

## Cấu hình và request

```bash
cp .env.example .env
```

Sửa `.env` local:

```dotenv
HUNYUAN_OCR_API_URL=https://your-colab-tunnel/ocr
HUNYUAN_OCR_API_TOKEN=your-api-key
HUNYUAN_OCR_API_TIMEOUT=180
HUNYUAN_OCR_FILE_FIELD=image
```

URL/token/timeout bắt buộc trong remote mode. Timeout tính bằng giây, hữu hạn
và dương. Tên upload field mặc định `image`, khớp curl người dùng đã xác nhận:

```bash
curl -X POST "https://your-link/ocr" \
  -H "Authorization: Bearer API-KEY" -F "image=@normalized.png"
```

URL là endpoint đầy đủ, client không tự nối `/ocr`. URL không nhận user/password,
query hoặc fragment; credentials chỉ đi qua header. `.env` bị Git ignore;
`.env.example` chỉ chứa placeholder. Environment variables ưu tiên hơn `.env`,
không mutate `os.environ`, không expand `${...}` trong token. Token không xuất
hiện trong repr/config artifact hoặc error message do client tạo.

Client dùng [Requests multipart upload và timeouts](https://requests.readthedocs.io/en/latest/user/quickstart/),
không tự retry inference và không follow redirect. Timeout áp dụng cho kết nối
và thời gian chờ dữ liệu đọc, không phải deadline tổng thời gian request. `.env`
được đọc bằng [python-dotenv dotenv_values](https://bbc2.github.io/python-dotenv/#load-configuration-without-altering-the-environment).

## CLI

Chạy từ repository root, sau khi cài `requirements-dev.txt`:

```bash
# Preprocessing từ folder ảnh rồi OCR remote.
.venv/bin/python -m src.hunyuan_ocr \
  --input-dir data/input --run-id bai-001

# Dùng preprocessing artifact có sẵn (không xử lý ảnh lại).
.venv/bin/python -m src.hunyuan_ocr \
  --preprocessing-manifest outputs/preprocessing/bai-001/manifest.json \
  --run-id bai-001-ocr

# Replay dữ liệu API thực tế offline, không đọc .env hoặc gọi mạng.
.venv/bin/python -m src.hunyuan_ocr \
  --input-dir data/input \
  --mock-response examples/hunyuan_response.json --run-id bai-001-mock
```

Ngoài fixture một response, có thể replay chính xác kết quả online cho nhiều ảnh:

```bash
.venv/bin/python -m src.hunyuan_ocr --input-dir data/bai-001 \
  --mock-recording data/mocks/hunyuan_live.json
```

`--mock-recording` và `--mock-response` loại trừ nhau. Cả hai đều không đọc
`.env` và không gọi mạng. Recording chọn response theo SHA-256 của PNG đã
preprocessing, không theo thứ tự request hoặc tên file. Ảnh không có recording
trả `MOCK_IMAGE_NOT_RECORDED`; không dùng response của ảnh khác làm fallback.

`--artifact-root` mặc định `.`. Input images và preprocessing artifact phải
nằm trong root; manifest tương đối được hiểu từ root. `--env-file` mặc định
`.env` tính từ working directory. `--mock-response` tính từ working directory.
`--preprocessing-config` và `--orientation-hints` dùng với folder input qua API
preprocessing hiện có. Không có run ID thì sinh ID từ UTC timestamp + UUID.
Muốn retry phải dùng run ID mới; run hoàn tất hoặc dở đều không bị ghi đè.

CLI trả 0 nếu mọi trang OCR thành công/no-content và preprocessing không cần
review; 2 nếu có review nhưng không có failure; 1 nếu có failure hoặc input/config
không hợp lệ. `bbox_clipped` từ API hoặc adapter cũng đưa trang vào review.
Preprocessing orientation/quality review luôn được giữ, không tự xác nhận ảnh.

## Response contract và tọa độ

Schema ở `schemas/hunyuan_response.schema.json`. Envelope bắt buộc:

```json
{
  "raw_output": "model transcript, giữ nguyên",
  "lines": [{"box": [26, 12, 908, 94], "text": "text nguyên văn"}]
}
```

Mỗi dòng bắt buộc `box`: bốn số hữu hạn và `text`: string. Cho phép
`original_box`, `warnings` và các field mở rộng được giữ trong raw body. Không
chấp nhận bool giả số, NaN/Infinity, duplicate keys, invalid Unicode hoặc JSON
có trailing content. `raw_output` là transcript opaque, không parse như một
nguồn OCR thứ hai. `lines` là structured output có thẩm quyền.

Bbox là normalized xyxy trên thang 0–1000, quy chiếu đúng ảnh normalized đã gửi:

```text
x0_pixel = floor(x0_normalized * W / 1000)
y0_pixel = floor(y0_normalized * H / 1000)
x1_pixel = ceil (x1_normalized * W / 1000)
y1_pixel = ceil (y1_normalized * H / 1000)
```

Pixel edges dùng `[0,W] × [0,H]`, max edges exclusive khi crop. Tính bằng phân
số từ giá trị decimal để tránh sai số float làm thừa/thiếu một pixel ở biên.
Clip về 0–1000 trước khi đổi; luôn giữ `api_box`, `original_box`, bbox sau clip
và warnings. Bbox đảo, zero-area hoặc hoàn toàn ngoài ảnh làm cả trang failed,
không đảo tọa độ hoặc âm thầm bỏ dòng. Raw response vẫn còn để điều tra.

Giữ thứ tự array, `reading_order` bắt đầu từ 1. Không trim, normalize Unicode,
sửa chính tả, ghép dòng hoặc diễn giải lại công thức. `hunyuan_content` đúng
string API trả về. Các trường final/secondary/label chưa được tạo ở giai đoạn này.

`lines: []` hợp lệ → `content_status: no_content`, không bịa text/crop. Ảnh uniform
vẫn gửi API; preprocessing `BLANK_OR_LOW_INFORMATION` được giữ và trang vẫn
review. Response rỗng byte hoặc HTTP 204 không có JSON là lỗi, khác với `lines: []`.

## Artifact và traceability

```text
outputs/hunyuan_ocr/<run-id>/
  started.json
  preprocessing_manifest.json       # snapshot byte-for-byte của input manifest
  page_0001/                       # page_index, không dùng page_id làm filename
    request.json                   # image/page/revision/hash + transport, không token
    raw_response.bin               # HTTP body bytes trước parse/validate
    response.json                  # HTTP status, elapsed, received/failed/not_sent
    ocr.json                       # OCR lines, provenance, hashes, issues, transforms
    overlay.png                    # normalized RGB + bbox đỏ, số thứ tự xanh
    crops/line_0001.png             # grayscale, exact bbox; không padding mặc định
    crops/line_0002.png
  manifest.json                     # completion index, ghi cuối
  failure.json                      # chỉ khi run-level error; không phải completion
```

Consumer kiểm manifest completion, hash bundle và hash/validation sidecar nguồn,
canonical record nếu có, image/revision, size và PNG SHA-256 trước khi gửi ảnh.
Normalized PNG được snapshot vào bytes một lần; đúng bytes đó được gửi và decode
để crop. Không crop ảnh gốc hoặc snapshot ảnh khác với ảnh đã gửi.

`ocr.json` giữ input image record, sidecar path/hash, preprocessing issues,
`original_to_normalized`, `normalized_to_source`, raw body path/hash và crop/
overlay hashes. Liên kết sidecar nguồn giữ đầy đủ source chain/recipe mà không
phải nhân bản hoặc sửa metadata preprocessing. Manifest OCR giữ hash preprocessing
manifest snapshot, bundle path/hash và hash từng `ocr.json`.

`raw_response.bin` là body bytes do Requests cung cấp (sau HTTP transfer/content
decoding), không reserialize JSON. Body hợp lệ hay sai JSON/schema, HTTP lỗi hoặc
redirect đều được lưu trước validation. Timeout/mất kết nối trước khi nhận đủ
body không tạo raw response hoàn chỉnh: `raw_response: null`, response metadata
ghi failure; không bịa một body. Lỗi ghi artifact nghiêm trọng không publish
completion manifest; file dở không được coi là kết quả ready.

Lỗi input/API của từng trang được giữ trong `ocr.json` và các trang tiếp theo
vẫn chạy. Mã chính: `API_TIMEOUT`, `API_CONNECTION_ERROR`, `API_TRANSPORT_ERROR`,
`API_HTTP_ERROR`, `INVALID_JSON`, `INVALID_RESPONSE_SCHEMA`, `INVALID_BBOX`,
`ARTIFACT_HASH_MISMATCH`, `PREPROCESSING_FAILED`. Lỗi hash bundle hoặc input
manifest không hoàn chỉnh bị từ chối trước khi reserve OCR run.

Đây là stage artifact version 1, chưa phải canonical OCR bundle v2 có verification.
Không sửa stage outcomes hiện có thành OCR success hoặc giả trạng thái approval.

## Fixture và kiểm thử

`examples/hunyuan_response.json` khôi phục envelope JSON hợp lệ từ kết quả API
19 dòng người dùng cung cấp ngày 2026-12-10. Paste gốc thiếu dấu kết thúc và có
shell prompt ở cuối; chỉ bỏ phần shell prompt/khôi phục dấu kết thúc. Transcript
và text giữ nguyên, kể cả các lỗi chính tả. Dòng thứ 8 giữ `original_box` có x0
là -2, structured `box` đã clip về 0 và warning `bbox_clipped`.

Fixture là semantic reconstruction của paste, không phải HTTP byte capture;
repo không có ảnh gốc tương ứng. Mock replay cùng fixture lên ảnh đầu vào bất
kỳ và luôn ghi `transport.mode: mock`, fixture SHA-256. Không đánh giá chất lượng
nhận dạng từ các ảnh/crop tổng hợp này.

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m pytest tests/test_hunyuan*.py -q
.venv/bin/python -m src.hunyuan_ocr --help
```

Unit tests kiểm strict JSON/schema, text/Unicode/whitespace nguyên vẹn, bbox
ngoài biên/đảo/rỗng và rounding, cấu hình `.env`/environment và lỗi transport.
Integration tests chạy preprocessing thật và HTTP server local: multipart field
`image`, đúng bytes PNG resized, 19 crops so với pixels, overlay/hash/provenance,
raw trước validation, lỗi HTTP, timeout trước/sau headers, disconnect trước/giữa
body, batch partial failure, ảnh uniform/no-content, immutable runs và CLI mock/
remote. Không gọi Colab hoặc load weights khi chạy test.

Đã chạy live với cấu hình Colab của người dùng trên 8 ảnh local ngày 2026-12-10;
xem [kết quả live/offline](hunyuan_live_check.md). Kiểm thử tự động vẫn dùng
HTTP server local, không phụ thuộc endpoint Colab. Chưa benchmark CER/WER.

## Export kết quả online thành recording

Sau khi có remote run hoàn tất:

```bash
.venv/bin/python -m src.hunyuan_ocr.recording \
  --manifest outputs/hunyuan_ocr/<online-run-id>/manifest.json \
  --output data/mocks/my_recording.json
```

Có thể lặp `--manifest` để gom nhiều run/folder vào một file. Export kiểm hash
sidecar, ảnh và raw body; từ chối failed pages, response không hợp lệ, source
mock và các capture mâu thuẫn cho cùng một ảnh. Không ghi đè file có sẵn.

Recording version 1 có `responses`, mỗi entry chứa `input_image_sha256`,
`http_status`, `response_sha256`, `response_body_utf8` và `source_pages`.
Body là string JSON nguyên bản: encode UTF-8 cho đúng bytes response online,
không parse rồi serialize lại. `source_runs` giữ đường dẫn/hash manifest để
trace. Recording tự chứa response nên chạy offline không cần các remote output
cũ, nhưng vẫn cần ảnh gốc và cùng cấu hình preprocessing để khớp PNG hash.

Client validate hash và response schema khi nạp recording. Replay giữ nguyên
`raw_output`, text, bbox, warnings; output đánh dấu `mode: mock_recording`.
Đây là replay của lần online trước, không phải nhận dạng mới và không cải thiện
các lỗi text/bbox của model.

Recording local hiện có: `data/mocks/hunyuan_live.json` cho 8 ảnh. Bản JSON
nguyên body từng ảnh ở `data/mocks/responses/`, có `index.json` nối về source
image/hash. Cả hai nằm trong `/data/` đã Git ignore, không đẩy dữ liệu local lên
repository. Muốn đưa recording sang máy khác thì sao chép cả recording và ảnh.
