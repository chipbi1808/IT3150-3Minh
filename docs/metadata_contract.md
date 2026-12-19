# Contract metadata OCR: text và công thức

## Phạm vi và version

Đây là contract duy nhất đang được validate. Bundle mới dùng `schema_version: 2`; tên schema, module, hàm và CLI không gắn hậu tố phiên bản. JSON Schema kiểm cấu trúc; Python validator kiểm thêm liên kết giữa records. Contract không chạy model, đọc pixel, xác nhận độ chính xác hay tự cấp quyền cho checkpoint.

Các schema cũ đã bị gỡ khỏi runtime. Bundle đã lưu theo schema version 1 có thể được nhập bằng importer một chiều; không có validator hoặc CLI song song cho version cũ. Import giữ nguyên object nguồn, đặt `exam_id: null` vì trường cũ thực chất định danh submission, sinh `submission_id` riêng, đặt bundle ở stage `review`, và đánh dấu mọi OCR là `uncertain`. Formula stages là `not_run`: dữ liệu cũ không ghi nhận MFD nên không thể suy ra trang không có công thức. Bundle nhập cần được đối chiếu với ảnh gốc trước khi dùng.

Importer giữ mapping page ID–`page_index` và line ID–`reading_order`, sắp xử lý theo index/order đã khai báo thay vì vị trí trong mảng nguồn. Các giá trị phải là integer dương, duy nhất và liên tục từ 1; thiếu, trùng hoặc sai kiểu bị từ chối, không đánh lại số ngầm. Object nguồn trong provenance giữ nguyên cả thứ tự mảng ban đầu.

Page legacy `failed` được giữ là `failed`, đồng thời review outcome vẫn là `review_required`. Các page khác, kể cả legacy blank chưa qua MFD, cần review. Issue có stage rõ ràng được mang sang outcome thất bại và refs được chuyển sang ID mới; issue gốc vẫn nguyên vẹn trong source. Page failed chưa rõ nguyên nhân chỉ làm preprocessing cần review, không tự suy ra decode failure. Với code `IMAGE_DECODE_FAILED` tại stage `preprocessing`, ảnh và crops được đánh dấu `failed`, dimensions hiện hành bị bỏ; dimensions nguồn chỉ dùng kiểm bounds của OCR cũ, không chứng minh ảnh decode được. Raw text/crops refs không bị bỏ. Fingerprint cấu hình không có trong legacy failed stage được để vắng mặt; không bịa fingerprint. Ngoại lệ này chỉ áp dụng cho bundle có provenance migration, không áp dụng cho pipeline hiện hành.

## Bundle, identity và revisions

Bundle có `exam_id`, `submission_id`, `run_id`, `input_snapshot_sha256`, stage hiện tại, `pages`, `images`, `stage_outcomes`, `formula_regions`, `formula_predictions`, `masks`, `text_lines`, `text_segments`, `layouts` và `revisions`. Bundle nhập cũ có `exam_id: null` cùng metadata provenance trong `migration`. `stage` là bước cuối producer ghi nhận, không phải trạng thái approval. Mỗi page có ID ổn định, index, status và issues.

Image có ID/revision, page, role, path tương đối với artifact root, status, dimensions và hash khi có. Image crop liên kết ảnh nguồn và bbox đã crop. Failed decode được ghi bằng image status `failed`; dimensions vắng mặt. Ảnh gốc là bất biến; derived/masked/crop có ID riêng. Transform dùng ma trận affine 3x3, vector cột và tọa độ pixel.

Stage outcome tồn tại cho từng page và từng stage. `not_run`, `failed`, `partial`, `review_required`, `success` là các trạng thái khác nhau. MFD `success` bắt buộc ghi `result_count`, kể cả zero; failure hoặc `not_run` không thể được hiểu là zero-formula success. Issues giữ code/stage/severity/message và typed refs.

Stage xử lý báo `success/partial` yêu cầu preprocessing thành công; các stage sau MFD yêu cầu MFD thành công. Có included formulas thì segmentation/OCR/reconstruction yêu cầu masking thành công, và line phải tham chiếu đúng ảnh masked có mask record. OCR báo thành công yêu cầu segmentation thành công. Reconstruction không được báo thành công khi segmentation/OCR còn `not_run`, nhưng có thể giữ kết quả nhận dạng lỗi bằng marker tường minh. Formula recognition lỗi không tự chặn masking/text OCR. Trang MFD zero không cần chạy formula recognizer hay tạo mask giả. Legacy uncertain/review-required không là ngoại lệ để báo pipeline mới thành công.

## Hệ tọa độ và ảnh

Gốc `(0,0)` ở góc trên-trái; x tăng sang phải, y tăng xuống dưới. Bbox là `[x0,y0,x1,y1)` integer pixel trên `image_id` đã ghi, với `0 <= x0 < x1 <= width`, `0 <= y0 < y1 <= height`. Kích thước crop là hiệu hai cạnh. Mọi crop giữ `source_image_id` và `source_bbox`; crop formula phải lấy từ ảnh unmasked. Ảnh masked là ảnh dẫn xuất cùng kích thước/frame với ảnh nguồn. Validator kiểm cấu trúc và liên kết; không đọc ảnh, kiểm hash bytes hay chứng minh transform được thực thi đúng.

## Formula detection, recognition và masking

Formula region có stable `formula_id`, page/image revision, bbox, kind `inline|display|unknown`, crop image ID và disposition. Công thức inline và display giữ nguyên vị trí; không gộp tất cả công thức vào cuối trang. Prediction giữ raw output, format (`latex`, `asciimath`, `mathml`, `plain_text`, `unknown`), status, confidence nullable và issues. Confidence không có dùng `null`. Human correction nằm ở revision riêng; raw prediction không bị ghi đè.

Mask tham chiếu ảnh nguồn unmasked và ảnh derived masked; geometry mỗi mask tham chiếu formula region, bbox và padding `[top,right,bottom,left]`. Masking thành công phải giữ dimensions. Khi chưa xác minh pixel an toàn, safety status không được tự nhận `safe`. Trang không có formula chỉ được tiếp tục text OCR nếu MFD chạy thành công và ghi nhận zero vùng; trang chưa chạy MFD không phải trang không có công thức.

Transform của ảnh masked so với source bắt buộc là identity `[[1,0,0],[0,1,0],[0,0,1]]`. `source_image_id` trên ảnh masked phải bằng source của mask record, không chỉ cùng page hoặc cùng kích thước. Transform ảnh normalized/edited vẫn có thể rotate/resize/translate nếu hợp lệ.

## Text OCR và layout hỗn hợp

Text line giữ `line_id`, page, image, bbox, crop ID, `reading_order`, raw text, status, confidence nullable và issues. Text segment giữ liên kết line và đoạn text để consumer đặt quanh công thức. Unicode tiếng Việt giữ nguyên; validator không chuẩn hoá hay sửa chính tả.

Layout sắp các block theo `block_order`, và item theo mảng tường minh. Item text trỏ `segment_id`; item formula trỏ `formula_id` và phân biệt prediction đã nhận dạng với marker `unresolved`. Trang formula-only có layout hợp lệ không cần line giả. Ở stage reconstruction, mỗi formula được chấp nhận phải xuất hiện đúng một lần. Formula bị loại phải có disposition và reason tường minh.

Khi reconstruction thành công, sequence text items phải khớp thứ tự line theo `reading_order`, rồi thứ tự tương đối các segment của line trong `text_segments`. Sequence kiểm theo blocks đã sắp `block_order`, không theo vị trí lưu blocks trong mảng. Mỗi segment/formula phải xuất hiện đúng một lần và segment text ghép lại phải giữ nguyên raw text. Schema chưa có bbox/anchor riêng cho từng segment nên không chứng minh được mọi vị trí chèn formula inline bằng hình học/pixel; formula placement vẫn do producer ghi và người review đối chiếu.

## Correction, approval và stale inputs

Revision có ID, target, action (`corrected`, `approved`, `rejected`), parent, input snapshot, actor, UTC timestamp và reason. Correction lưu value trong revision mới. Approval chỉ là metadata audit; schema không cấp quyền hay thực thi human checkpoint. Caller cần cung cấp snapshot hiện tại để `validate_current_snapshot()` phát hiện review stale. Backend vẫn phải kiểm quyền, checkpoint, race khi publish và lưu audit bền vững.

Approval phải trỏ một correction cùng target và cùng `input_snapshot_sha256`. `validate_revision_currentness(bundle, revision_id, current_hash)` kiểm snapshot bundle và revision được chọn với current hash caller cung cấp; approval còn được ràng buộc với correction được duyệt. Không buộc toàn bộ lịch sử cùng hash: correction mới có thể nối correction cũ, và revision cũ vẫn được lưu dù không current.

## Validation và lỗi

`validate_structure(name, value)` kiểm một record/schema. `validate_bundle(value)` kiểm schema, path, affine, uniqueness/order, bounds, foreign keys, stage dependency, formula crop/mask geometry, layout placement và revision refs. `validate_current_snapshot(bundle, hash)` so snapshot với giá trị hiện tại do caller cung cấp. Hàm không sửa input. Lỗi contract ném `MetadataValidationError`; lỗi model được biểu diễn bằng status/issues để không làm mất artifact. `success` không đồng nghĩa OCR chính xác hoặc đã approved.

Chạy validator: `python -m src.contracts examples/pipeline_scenarios.json`.

Nhập bundle cũ: `python -m src.contracts.migrate_v1 source.json migrated.json`. Lệnh thất bại nếu input không phải bundle version 1 được hỗ trợ; output được validate trước khi ghi.

Destination phải khác source artifact, kể cả alias symlink/hardlink; importer từ chối ghi đè source. CLI invalid input trả exit 1, không tạo output mới và không sửa source. Tên hàm/module và `schema_version: 2` giữ nguyên; validation chặt hơn có thể từ chối bundle trước đây đã pass sai các quy tắc snapshot, stage, mask hoặc reading order.

Fixture là dữ liệu tổng hợp: mixed text–formula–text, display/formula-only, MFD failure, trang không có formula, blank và decode failure. Chúng kiểm schema/liên kết, không chứng minh crop/mask pixel, MFD recall, OCR accuracy, authorization hoặc hai approval checkpoint.
