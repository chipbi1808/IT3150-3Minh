# Từ ảnh local đến một document.md

Runner local dùng OCR API Colab hiện có, lưu JSON nguyên bản rồi gọi DeepSeek
và renderer. Một đề nhiều ảnh tạo một Markdown. Không cần GPU, Torch, Paddle
hoặc weights trên máy local; dependencies nằm trong `requirements.txt`.
Runner và capture hiện dùng `fcntl`/filesystem locks của Linux.
Run mới mặc định khôi phục toàn bài từ hai nguồn OCR thô trong một request.
Thêm `--correction-mode spans` nếu cần chế độ sửa từng từ có guard cũ.

## Chuẩn bị

Chạy các lệnh từ repository root bằng `.venv/bin/python`. Nếu chưa có venv,
tạo bằng `python3 -m venv .venv`, rồi cài `-r requirements.txt` bằng interpreter
đó. Giữ `.env` đang có; chỉ sửa những giá trị cần thay:

```dotenv
HUNYUAN_OCR_API_URL=https://your-current-tunnel.example/ocr
HUNYUAN_OCR_API_TOKEN=replace-with-your-ocr-secret
DEEPSEEK_API_KEY=replace-with-your-deepseek-key
DEEPSEEK_MODEL=deepseek-flash
```

Runner chỉ tự nạp `.env` trong thư mục chạy lệnh, không tìm ở thư mục cha;
environment có sẵn ưu tiên hơn `.env`, không nội suy `${...}`. `--model` ưu tiên
hơn `DEEPSEEK_MODEL`; tên model cần phù hợp tài khoản/API khi kiểm thử thật.
Key DeepSeek giữ trên local. OCR token trùng `OCR_API_KEY` trong Colab Secrets.

Mở [notebook Run all](../notebooks/ocr_colab_svtr_gpu_run_all.ipynb) trên Colab,
chọn GPU, chuẩn bị Drive weights và Secrets theo
[hướng dẫn deployment](ocr_colab_deployment.md#run-all-và-gửi-ảnh-từ-local-qua-api).
Chạy đến **API READY**, cập nhật URL `/ocr` vào `.env` local và giữ runtime chạy.
Nếu source chưa được publish, dùng Git bundle như phần bên dưới.

## Chạy một đề

Bộ ảnh `data/bai-001` tại lần kiểm định local ngày 14/12/2026 có ba ảnh PNG.
Thứ tự đối số là thứ tự trang; không lấy thứ tự filesystem hoặc upload:

```bash
.venv/bin/python -m src.exam_pipeline \
  --images data/bai-001/1.png data/bai-001/2.png data/bai-001/3.png \
  --document-id bai-001 --output-dir outputs/bai-001-final
```

Chọn output directory mới khi bắt đầu đề/run mới. Runner từ chối ảnh thiếu,
basename/path trùng, PNG/JPEG giả định dạng hoặc không decode được, hơn 15 MiB
hay hơn 20 triệu pixel. Kiểm toàn bộ ảnh trước khi gửi request đầu tiên.
Ảnh gốc gửi lên OCRPipeline để preprocessing tại server; không dùng lại client
Hunyuan legacy với response envelope khác Document Construct.

OCR gửi tuần tự với field `image`, Bearer key và không theo redirect. HTTPS là
bắt buộc ngoài localhost. Runner nhận origin hoặc endpoint `/ocr`, không nhận
URL chứa user/password/query/fragment. `--ocr-url` có thể ghi đè URL từ `.env`.
Mỗi ảnh mặc định read timeout 600 giây, chờ readiness tối đa 600 giây;
đổi bằng `--ocr-timeout`/`--wait-timeout`. Biến timeout/file field của client
legacy không điều khiển runner này. Timeout đọc không phải deadline toàn đề.

## Kết quả và mã thoát

```text
outputs/
  .bai-001-final.exam-pipeline.lock  # inode khóa runner, giữ lại sau khi thoát
  bai-001-final/
    .capture-owner.json
    .capture.lock
    exam-progress.json
    ocr/page-0001.json
    ocr/page-0002.json
    ocr/page-0003.json
    errors/                         # diagnostics khi có lỗi
    exam-input.json                 # chỉ tồn tại khi đủ ảnh
    corrected.json
    correction-context/attempt-0001/ # toàn bài: hunyuan.md, svtr.md, request.json
    document.md
    run-summary.json
```

JSON OCR giữ nguyên response bytes và SHA-256. Summary chứa inventory, đường
dẫn artifacts, model/config fingerprint từ capture, model correction, hashes
của manifest/source/corrected/Markdown, warning codes và trạng thái stage.
Không chứa key. Ảnh gốc không thay đổi; metadata/JSON lưu trên local để đối chiếu.

| Exit | Ý nghĩa |
| --- | --- |
| 0 | Đã xuất Markdown, không có warning xử lý |
| 2 | Đã xuất Markdown, có warning/upstream provisional/fallback; cần review |
| 1 | Lỗi hoặc OCR partial/blocked; xem lỗi và progress, không coi đề là hoàn chỉnh |

Chế độ toàn bài luôn có `review_required`/exit 2, kể cả khi không có warning tự
động. Không ghép các bước CLI bằng `&&` nếu muốn xử lý exit 2. DeepSeek đọc toàn
bài Hunyuan/SVTR, không ưu tiên nguồn cố định theo độ dài, được nối/tách từ và
sửa ngoài candidate. `corrected.json` chứa `mode=full_document`, `markdown`,
`review`, `checks`, `warnings`. Số/math khác nguồn được cảnh báo, không tự hoàn
tác; không có bảo đảm immutable word spans ở mode này. API lỗi giữ stage chưa
hoàn tất, không xuất Markdown giả thành công và không tự gọi lại.

`--correction-mode spans` giữ correction cũ: sửa theo spans/candidate, ưu tiên
SVTR khi tỷ lệ độ dài ≥80%, lỗi batch fallback nguyên bản; exit 0 chỉ có ở
mode spans khi không có warning. Xem [hai chế độ correction](deepseek_document.md#khôi-phục-toàn-bài-từ-hai-markdown-ocr).
Không coi exit 0/2 là chứng nhận nội dung đúng hoặc đã được con người duyệt.

## Tiếp tục sau lỗi

Giữ nguyên ảnh, thứ tự, document ID và output directory; thêm `--resume`:

Mode correction được lưu trong summary. Resume không truyền mode sẽ giữ mode
đó; summary cũ thiếu trường mode được hiểu là `spans`. Chỉ định mode khác của
run đã có bị từ chối trước API. Muốn chạy lại OCR JSON cũ theo mặc định toàn bài,
dùng CLI correction với tên JSON mới, không dùng resume để đổi kết quả cũ.

```bash
.venv/bin/python -m src.exam_pipeline \
  --images data/bai-001/1.png data/bai-001/2.png data/bai-001/3.png \
  --document-id bai-001 --output-dir outputs/bai-001-final --resume
```

Ảnh succeeded được kiểm hash và bỏ qua. Ảnh chưa gửi có thể tiếp tục; failed
hoặc unknown không tự gửi lại. Muốn gửi lại chúng, thêm `--retry-failed` sau
khi sửa nguyên nhân; helper chỉ gửi khi health xác nhận idle và model/config
không đổi. 429/503 được retry hữu hạn chỉ khi response xác nhận job chưa nhận.
Timeout là unknown outcome, không tự POST lại. Thay ảnh/thứ tự/model-config cần
run mới, không sửa progress để ép complete.

Nếu lần correction trước đã bắt đầu nhưng process bị ngắt trước khi lưu
`corrected.json`, CLI báo `CORRECTION_RETRY_REQUIRED`. Chỉ thêm
`--resume --retry-correction` khi muốn gọi lại; có thể phát sinh chi phí API
lần nữa. Resume từ OCR partial chưa từng gọi correction được phép gọi lần đầu
khi đủ ảnh. Không bảo đảm exactly-once qua ngắt mạng/process.

Corrected đã publish trước khi ngắt được kiểm source/contract rồi dùng lại;
mode toàn bài kiểm thêm hash request, context so với nguồn thô và các checks.
Prompt được lưu theo từng lượt nên cập nhật prompt trong source không tự làm
run cũ gọi API lại. Retry correction toàn bài ghi attempt context mới, giữ
request cũ để đối chiếu.
Markdown đã publish cũng phải trùng bytes expected. Output bị sửa, thiếu sau
khi đã commit hash, symlink hoặc thiếu provenance bị từ chối. Runner khóa toàn
run để tránh hai process cùng gọi correction; không xóa lock file để vượt khóa.

Khi OCR đã complete, runner có thể resume phần còn lại mà không cần OCR API.
Nếu correction đã complete, không cần key DeepSeek để export/kiểm lại output.
Muốn export riêng sang tên mới, chỉ cần corrected JSON:

```bash
.venv/bin/python -m src.document_export \
  --input outputs/bai-001-final/corrected.json \
  --output outputs/bai-001-final/document-copy.md
```

Hai CLI cũ vẫn hoạt động, gồm correction từ manifest/ZIP notebook đã có:
[hướng dẫn correction/export](deepseek_document.md#gọi-deepseek-và-xuất-markdown).
Không ghi đè corrected đã lưu để thử lại API; dùng CLI correction với tên
output mới và export sang tên mới để giữ kết quả trước.

## Đưa source local sang Colab

Bundle chứa commits, không chứa working tree chưa commit. Không cần push remote.
Bản bàn giao được tạo trong `outputs/handoff-20261214-exam-pipeline/` gồm
`ocr-source.bundle` và `source.json` ghi branch/revision/hashes. Notebook phải
là bản Run all đi kèm source hiện tại.

Upload bundle lên `/content/ocr-source.bundle` hoặc đặt ở Drive, sau đó sửa
`SOURCE_BUNDLE` trong cell source của notebook sang `Path(...)` tương ứng,
giữ branch `feature/llm-correction-local`. Cell source in revision; đối chiếu
với `source.json` trước khi startup. Không dùng bundle cũ thiếu module worker.
Khi code thay đổi, tạo bundle mới từ commits đã kiểm:

```bash
git bundle create /tmp/ocr-source.bundle feature/llm-correction-local
git bundle verify /tmp/ocr-source.bundle
```

## Giới hạn kiểm chứng

Ở mốc triển khai ban đầu ngày 14/12, lượt Colab/DeepSeek thật được hoãn để
người dùng kiểm thử sau. Các lượt tiếp theo đã có JSON OCR của `data/bai-001`
và kết quả DeepSeek thật, gồm bản toàn bài đã so với ảnh trong
`outputs/bai-001-test-01/full-document-01/`. Mẫu này cho thấy khôi phục ngữ cảnh
tốt hơn nhưng còn sai từ/thiếu số; chưa có benchmark CER/WER độc lập. Lượt đổi
default kiểm orchestration/resume bằng HTTP fake và artifacts đã lưu; không
coi đó là kiểm lại runtime GPU/ngrok hiện tại.

Markdown ghép nội dung dòng/trang, không phục dựng hình/bảng hoặc bảo đảm bố cục
bản gốc. Số/công thức được giữ so với OCR source; lỗi OCR so ảnh vẫn cần review.
[Evidence và các bước kiểm sau](exam_pipeline_validation.md).
