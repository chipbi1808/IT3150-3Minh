# Tiền xử lý ảnh bài làm

Contract sidecar mới có `artifact_format_version: 1`; bundle OCR giữ
`schema_version: 2`. `examples/preprocessing_manifest.json` là fixture tổng hợp,
không phải ảnh hoặc kết quả model thật. `examples/preprocessing_config.json`
là profile bảo thủ: không resize, không lọc, không deskew mặc định.

Module nhận original/edited hiện hành, giữ ảnh nguồn và lịch sử. Ảnh normalized
là grayscale PNG unmasked, sẵn sàng làm đầu vào cho VLM. Branch này chưa tích hợp VLM hoặc OCR. Hướng chưa xác
nhận và quality chưa rõ phải review; đây không phải approval nội dung OCR.

Giới hạn mẫu 50 MiB, 50 triệu pixel, cạnh 16000 là ngân sách tài nguyên local,
không phải ngưỡng chất lượng OCR. Có thể hạ/đổi theo máy chạy. Không tự bật
lọc bằng threshold chưa hiệu chuẩn.

Ma trận dùng vector cột, pixel edges `[0,W] × [0,H]`, source → normalized.
`normalized_to_source` là inverse. Original raster được định nghĩa trước EXIF;
EXIF rồi đến hint quay tay CCW. Bbox dùng cả bốn đỉnh, polygon float rồi mới
floor/ceil bao ngoài nếu cần AABB integer. Không hứa AABB xoay round-trip bằng nhau.

Các thao tác và canonical records liên kết bằng page/image/revision IDs và
SHA-256. Config hash là SHA-256 của UTF-8 JSON sort_keys, separators `(',', ':')`,
ensure_ascii=False, allow_nan=False. Sidecar giữ runtime, config và recipe;
không thêm field trái schema vào image record.

Exit codes CLI: 0 mọi trang success; 2 có review_required nhưng không failed;
1 có trang failed hoặc lỗi input/config/I/O. Report ghi từng trang; không coi
partial batch là thành công đầy đủ. Retry trùng run ID bị từ chối, không overwrite.

## Chạy local

Chạy trực tiếp thư mục ảnh, **không cần tự tạo JSON**:

```bash
.venv/bin/python -m src.preprocessing --input-dir data/raw/submissions/bai-001
```

Chạy từ repository root. CLI mặc định dùng artifact root `.` và profile
`examples/preprocessing_config.json` (grayscale, giữ size, tắt denoise/deskew),
tự sinh run ID từ tên input + UTC timestamp + suffix ngẫu nhiên. Có thể truyền
`--config`, `--artifact-root` và `--run-id` để thay các mặc định này.

Scanner chỉ đọc ảnh PNG/JPEG/TIFF ở cấp trực tiếp trong folder và sắp tên tự
nhiên: `1.jpg`, `2.jpg`, `10.jpg`. Không sửa/ghi thêm file trong folder input.
JSON cũ được bỏ qua; thư mục con được ghi nhận nhưng không quét đệ quy. Danh
sách bỏ qua và thứ tự ảnh nằm trong `scan.json` ở output run. File ngoài các
định dạng ảnh hỗ trợ và JSON sẽ báo lỗi rõ, không âm thầm bỏ qua trang.
Symlink entry/input-dir và đường dẫn ngoài artifact root bị từ chối.

Metadata tự tạo gồm IDs gắn với relative source path, revision gắn hash nội
dung, dimensions đọc từ ảnh thật. Thêm một ảnh trước các trang cũ không đổi
IDs của chúng. Exam/submission IDs sinh tự động thuộc namespace local; đây
chưa phải liên kết với một exam có rubric trong hệ thống chấm điểm.
Ảnh corrupt/empty/quá giới hạn/multiple-frame giữ source/page failed, không
bịa dimensions hoặc bỏ trang khỏi batch. Run giữ nguyên source và lịch sử.

Sau chạy có `input_bundle.json`, `scan.json`, ảnh/sidecar từng trang và
bundle/manifest ở `outputs/preprocessing/<run-id>/`. Manifest giữ đường dẫn
và SHA-256 của scan inventory. Chưa xác nhận hướng thì vẫn xuất candidate
PNG và trả `review_required` (exit 2), không tự tạo human approval.

Module đã triển khai. Dùng runtime Pillow 11.3.0 / NumPy 1.26.4 có sẵn trong
`.venv`, không cần load weights hay gọi model. Cài công cụ kiểm định/test
đúng các pin hiện tại nếu runtime chưa có:

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m src.preprocessing --help
.venv/bin/python -m src.preprocessing \
  --input-bundle <upload-bundle.json> \
  --artifact-root <artifact-root> \
  --config examples/preprocessing_config.json \
  --run-id <run-id-moi> \
  --orientation-hints <orientation-hints.json>
```

Với chế độ `--input-bundle`, input là bundle hợp lệ có exam/submission/page IDs, đúng một original mỗi trang,
source records có dimensions raw (trước EXIF), các outcome chưa chạy ghi `not_run`.
Nếu có edited images, truyền `--source-images <selection.json>` dạng
`{"page-id": "edited-image-id"}`; không tự đoán bản edited nào hiện hành.
Không nhận migrated OCR bundle làm upload hiện hành.

`orientation-hints.json` là map page ID → hint, ví dụ:

```json
{
  "p01": {
    "rotation_ccw": 0,
    "actor": "reviewer-id",
    "reason": "Đã kiểm hướng chữ trên ảnh sau EXIF"
  }
}
```

Không có hint vẫn tạo candidate để đối chiếu nhưng preprocessing cần review;
EXIF không đủ để chứng minh chữ đứng đúng hướng. Hint chỉ xác nhận hướng ảnh,
không phải duyệt nội dung OCR. Chỉ dùng actor thực khi có người thực sự kiểm;
actor trong fixtures/demo được ghi rõ là tác giả ảnh tổng hợp.

Config được validate nghiêm: không nhận unknown fields, bool giả số, NaN/Inf,
size âm/zero. `target_long_edge: null` giữ kích thước; đặt số nguyên để resize
cạnh dài, không upscale trừ khi `allow_upscale: true`. Giới hạn tài nguyên tối đa
được hỗ trợ là `2^31-1` cho từng trường; profile thực tế nên nhỏ hơn nhiều.
Đây là ngân sách tài nguyên, không phải ngưỡng chất lượng.

Để chỉnh quality, sao chép profile mẫu sang file mới:

- `denoise.mode: "off" | "median"`. Median 3×3 dùng
  `min(original, median)` để không làm sáng/xóa pixel tối sẵn có. Nó lấp
  nhiễu sáng trong nét; **không xóa nhiễu đen**, vì không phân biệt an toàn
  với dấu/chấm. Có thể làm dày hoặc nối nét nên vẫn cần đối chiếu trước/sau.
  Bật median bắt buộc có `actor` và `reason`.
- `deskew.mode: "off" | "manual" | "analyze" | "auto"`. Manual dùng `angle` CCW và
  actor/reason, trong phạm vi `max_angle`. Analyze thử projection trên thumbnail
  tối đa 768×768, ghi góc gợi ý/scores/gain/margin nhưng giữ nguyên pixel và
  báo review. Auto áp dụng góc từ projection khi có tín hiệu/gain; nếu không
  đủ tín hiệu thì giữ góc 0 và ghi warning. Heuristic chưa được hiệu chuẩn
  trên bài thi thật; profile mặc định vẫn tắt deskew.
- `max_angle` không quá 15°, `step` dương và lưới không quá 121 góc. Các giá trị
  trong profile mẫu là phạm vi tìm kiếm thử nghiệm, không phải tiêu chuẩn OCR.

Thứ tự thực thi: decode → EXIF → hướng xác nhận → composite alpha/grayscale
→ denoise có yêu cầu → deskew có yêu cầu hoặc phân tích → resize → lưu/validate.
Mỗi bước applied/skipped/review/failed được ghi cùng lý do và parameters.
Trang uniform được giữ, báo `BLANK_OR_LOW_INFORMATION`; không kết luận không
có công thức, không tạo text hay confidence giả.

## Artifacts và điều kiện sử dụng

Tính từ artifact root:

```text
outputs/preprocessing/<run-id>/
  started.json               # reserve run, chưa phải completion
  input_bundle.json          # giữ nguyên metadata/lịch sử nhận vào
  scan.json                  # directory mode: thứ tự ảnh và entries bị bỏ qua
  <page-id>/
    normalized.png           # chỉ khi xử lý/lưu ảnh được
    preprocessing.json       # sidecar; vẫn có khi trang failed
  bundle.json                # bundle mới stage preprocessing
  manifest.json              # completion marker, ghi cuối cùng
```

Page IDs không an toàn cho tên thư mục được map sang tên SHA-256; ID thật vẫn
giữ trong metadata. Run IDs chỉ nhận ASCII chữ/số cùng `._-`, bắt đầu bằng chữ/số.
Lỗi nghiêm trọng khi ghi/validate run giữ `failure.json` nếu filesystem còn ghi
được; không có manifest hợp lệ thì run chưa hoàn tất. Một trang lỗi xử lý thông
thường vẫn có sidecar/page outcome và không làm biến mất các trang còn lại.

JSON được fsync vào file tạm rồi publish bằng hard link cùng thư mục để không
lộ completion marker đang ghi dở và không overwrite file cũ. PNG dùng exclusive
create. File tạm/PNG dở trong run bị gián đoạn không được coi là ready. Trước
khi dùng run, đọc manifest hợp lệ, xác minh bundle/sidecar SHA-256 và validator,
không chỉ kiểm tồn tại tên file. Filesystem cần hỗ trợ hard links; đây là local
filesystem adapter, chưa có MinIO/database transaction.

Sidecar chứa `declared_source` bất biến và `source` quan sát được. Khi decode,
hash hoặc source check thất bại, record quan sát mang revision mới, status
failed và bỏ dimensions; metadata khai báo ban đầu còn ở declared_source và
input_bundle. `observed_source_sha256` là hash thật khi đã đọc đủ bytes, nếu
không có thì null. Không sửa checkpoint/ảnh gốc để khớp metadata.

Nếu không ghi được thư mục/sidecar của riêng một trang nhưng run root còn ghi
được, report lỗi của trang được giữ tại `page-failure-<segment>.json` ở run root;
manifest trỏ đúng fallback này, các trang khác tiếp tục. File ảnh dở hoặc ảnh
chưa có sidecar hợp lệ không được tham chiếu như output ready.

Ảnh edited được nối qua source IDs/revisions tới original. Thiếu transform thì
`original_to_normalized: null` và review, không giả identity. Grayscale/denoise
identity về tọa độ; EXIF/mirror/rotate-expand/resize được nhân theo thứ tự thực.
Matrix trong output image record là source → normalized. Bản gốc của PNG/JPEG
có EXIF vẫn dùng raw-raster frame; normalized không giữ EXIF Orientation.

Pillow 11.3.0 tự transpose TIFF khi decode và có thể báo dimensions sau EXIF
ngay từ header. Adapter lấy raw dimensions từ TIFF tags 256/257, đảo lại phép
transpose decoder bằng pixel permutation lossless rồi mới đưa vào core. Vì vậy
PNG/JPEG/TIFF cùng dùng raw-source frame, EXIF được áp đúng một lần trong recipe.
Đường này đã kiểm đủ EXIF 1–8; demo cũng kiểm TIFF LZW có Orientation 6.

Snapshot mới bind exam/submission, page IDs/order, config, orientation hints,
selected source chain và hashes quan sát. Bundle mới không tái dùng text/formulas/approvals cũ; tất cả
stage sau preprocessing là not_run. Input bundle/historical artifacts giữ nguyên.
Đây là invalidation ở artifact local, không phải backend thực thi approvals.

Input và output phải nằm trong artifact root; output tree không nhận symlinks.
Nguồn được đọc thành byte snapshot có giới hạn, hash/size được kiểm và đọc lại
trước publish. Caller phải giữ nguồn revision bất biến và kiểm soát thư mục:
module chưa thay thế locking/version check của editor/backend đang phát triển.
Không cung cấp an toàn trước tiến trình độc hại thay symlink/thư mục đúng lúc
đang chạy. POSIX/Linux được kiểm thực tế; Windows chưa kiểm.

## Python API và kiểm thử

- `normalize_image(image, config, orientation_hint=None)` → `NormalizedPage`
  (PIL image, transform, operations, issues). Không I/O và không mutate input.
- `process_bundle(bundle, artifact_root, config, run_id, *, source_image_ids=None,
  orientation_hints=None, input_inventory=None)` → report dict, dùng cùng service với CLI. Invalid
  input/config/path ném ValueError; run tồn tại ném FileExistsError. Trang lỗi
  decode/quality/I/O thông thường nằm trong report; lỗi ghi report/run ném OSError.
- `process_page(PageRequest(...), config)` → `ProcessedPage`, API mức thấp chỉ
  dùng bên trong run đã reserve bằng started.json. Normal flow nên gọi process_bundle.
- `map_point`, `map_bbox`, `multiply`, `invert` trong `geometry.py` cho consumer
  quy chiếu. map_bbox trả polygon + AABB, không tự clip hoặc cắt vùng ngoài ảnh.
- `validate_config`, `validate_manifest` chạy được trong `.venv` metadata, không
  import Pillow/NumPy. Sidecar validation kiểm cả inverse và compose matrices.
- `scan_directory(directory, artifact_root, config, run_id)` → `ScannedInput`
  (bundle version 2 + inventory). Tạo metadata trong bộ nhớ, không ghi input;
  runner lưu inventory dưới tên cố định `scan.json` và bind hash trong manifest.

```bash
# Toàn suite, gồm pixel tests; không cần weights/model/service/network.
.venv/bin/python -m pytest tests/ -q
# Regression nhẹ và sidecar contract, không import pixel runtime.
.venv/bin/python -m pytest tests/test_metadata_*.py tests/test_model_preparation.py tests/test_paddle_export.py tests/test_preprocessing_contract.py -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/ruff check --target-version py310 src/preprocessing tests/test_preprocessing*.py
git diff --check
```

Đã dùng dependency có sẵn và API từ [Pillow 11.3.0 ImageOps](https://github.com/python-pillow/Pillow/blob/11.3.0/src/PIL/ImageOps.py),
[Image.transform](https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.Image.transform),
[MedianFilter](https://pillow.readthedocs.io/en/stable/reference/ImageFilter.html#PIL.ImageFilter.MedianFilter)
và [os.link](https://docs.python.org/3/library/os.html#os.link). Hành vi hình học
được kiểm với runtime pin 11.3.0 và pixel landmarks; không nâng theo docs stable.

Chưa đo CER/WER hoặc chất lượng trên bài thi thật, chưa xử lý perspective/dewarp,
chưa tự xác định hướng chữ 180°, chưa có calibrated auto-denoise/auto-deskew.
Những trường hợp mơ hồ có đường review tường minh, không báo đã được sửa tự động.

## Metadata chung sau mở rộng C1–C8

Run mới thêm `preprocessing_records` vào canonical `bundle.json`; mỗi record là
cùng dữ liệu typed được xuất thành `<page>/preprocessing.json` để giữ API/artifact
hiện hữu. Definition/config/semantic validation nằm trong `src/contracts/` và
`schemas/definitions.schema.json`. `preprocessing_manifest.schema.json` chỉ là
wrapper `$ref`; các aliases config/matrix cũ còn hoạt động. Không có schema
segmentation độc lập. `artifact_format_version: 1` là packaging của sidecar/index
cũ, còn metadata pipeline tiếp tục dùng `schema_version: 2`.

Producer kiểm equality/ref/hash trước completion, giữ page failures/review và
không tự xác nhận orientation. Tạo preprocessing run mới reset cả `text_regions`
và `region_orders` cùng OCR/formula/layout/revisions hiện hành. Input bundle được
lưu nguyên trong lịch sử, ảnh gốc không bị ghi đè.

Bundle/sidecar cũ không có field mới vẫn đọc được bằng validator đã cập nhật.
Muốn bổ sung metadata từ run cũ, dùng `python -m src.contracts.enrich` như mô tả
trong metadata contract. Không cần chuyển đổi chỉ để validate old v2, không tự
sinh confidence/detection hoặc bỏ qua trạng thái review. Reader cũ chưa cập nhật
sẽ từ chối field mới; cần cập nhật cùng producer trước khi dùng output mở rộng.



## Branch preprocessing độc lập — 2026-12-10

Branch `vlm-pipeline` giữ preprocessing và contract dependencies; chưa có
HunyuanOCR, SVTR, MFR, segmentation hoặc weights. Runtime cài bằng
`python -m pip install -r requirements-dev.txt`, không cần runtime model.
Các ghi chú kiểm chứng ngày trước ở trên là lịch sử của module.
Fixture `examples/segmentation_bundle.json` và test detection contract chỉ
kiểm metadata và việc preprocessing mới lưu lịch sử, vô hiệu kết quả cũ;
không kèm thuật toán segmentation. API và schema giữ nguyên.
