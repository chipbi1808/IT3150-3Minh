# Document Construct trong OCR pipeline

`src.document_construct.construct_document` ghép các trang/dòng đã có OCR thành
JSON theo thứ tự đọc. Luồng server dùng `selection_policy=preserve_predictions`:
giữ Hunyuan làm nội dung provisional và giữ SVTR như prediction độc lập.
Text/mixed được đối chứng bằng SVTR; formula không chạy SVTR.

## Các module được sử dụng

- `assembly.py`: ghép document và tính summary/render.
- `inputs.py`: đọc manifest/artifact và kiểm hash/inventory.
- `resolver.py`: policy chọn nội dung và trạng thái review.
- `validation.py`: schema và kiểm ngữ nghĩa Document Construct.

`src.ocr_pipeline` gọi các module này trực tiếp. `src.llm_correction.inputs`
đọc/xác thực kết quả để khôi phục toàn bài. Các CLI ghép MFR/offline legacy
không có trong bản triển khai `develop`.

## Contract

Giữ `pages[].lines[]`, line IDs/order, bbox/crop hash, transforms, provenance,
predictions và inventory nguồn. Bbox tham chiếu ảnh preprocessing; crop không
bị thu nhỏ theo ảnh inference Hunyuan. Server dọn workspace sau job nên crop path
trong response có thể đã hết hạn, không phải URL tải ảnh.

`is_complete` phản ánh inventory; `is_provisional` và `is_fully_verified` phản ánh
xác nhận nội dung. `review_required` không phải lỗi vận chuyển. Model đồng ý nhau
không tự biến thành người đã duyệt. Lỗi SVTR riêng region giữ diagnostic và
Hunyuan; upstream lỗi không được xuất tài liệu rỗng giả thành công.

Policy legacy còn được resolver đọc cho artifacts cũ. Schema và validator không
đổi trong đợt chuyển branch. Các schema chung nằm trong `schemas/`.

## Sử dụng

Nhận JSON từ OCR API hoặc chạy `python -m src.ocr_pipeline` với config tương ứng.
Để nhận dạng nhiều trang rồi hiệu chỉnh/xuất một Markdown, dùng
[pipeline local](exam_pipeline.md). Trong web, giảng viên đối chiếu ảnh và duyệt
Markdown; snapshot duyệt được dùng cho mapping/chấm theo
[hợp đồng grading](rag_grading_contract.md).

Kiểm lõi không cần GPU: `python -m pytest tests/test_document_construct.py`.
Không suy ra độ chính xác OCR, toán hoặc chất lượng chấm từ contract tests.
