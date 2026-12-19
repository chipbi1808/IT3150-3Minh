# OCR Pipeline V1

## 1. Mục tiêu

Nhận dạng bài thi viết tay gồm tiếng Việt và công thức toán học. HunyuanOCR
cung cấp nội dung và geometry; SVTR nhận dạng độc lập dòng text. Document
Construct ghép prediction hai nhánh và xuất tài liệu; Verification đầy đủ chưa triển khai.
Không tự ý sửa nội dung bài thi.

## 2. Pipeline

```text
Input image
    -> Preprocessing
    -> HunyuanOCR (line bounding box + content)
    -> Line classification
        |-- text    -> Crop -> SVTR    --|
        |-- formula -> Crop -> MFR     --|-> Document Construct (join hai nhánh)
        |-- mixed   -> Giữ HunyuanOCR --|
    -> JSON + Markdown + TXT
    -> Human review sau này (render từ JSON)
```

## 3. Các module

### Preprocessing
- Tái sử dụng module hiện tại.
- Chuẩn hóa hướng ảnh, deskew, resize nếu cần.
- Lưu metadata biến đổi để truy xuất tọa độ ảnh gốc.

### HunyuanOCR
- Nhận ảnh đã tiền xử lý, trả về nội dung, bounding box và thứ tự đọc của từng dòng.
- Viết adapter chuẩn hóa output về schema chung; kiểm tra hệ tọa độ và bounding box.
- Kiểm thử khả năng trả về bounding box cấp dòng trước khi tích hợp các module sau.

### Classification
- Stage riêng `src/line_classification/`, đọc manifest HunyuanOCR đã hoàn tất,
  xuất metadata mới mà không sửa artifact OCR hoặc canonical schema v2.
- `text`: không có delimiter LaTeX, kể cả `x^2+2x=0`, dòng rỗng và ký hiệu đơn lẻ.
- `formula`: có vùng toán trong delimiter hợp lệ; bên ngoài không có chữ cái Unicode.
  Khoảng trắng, dấu câu, chữ số và ký hiệu ngoài delimiter vẫn được phép.
- `mixed`: có chữ cái ngoài vùng toán (kể cả nhãn như `(II)`), hoặc delimiter lỗi.
- Hỗ trợ `$…$`, `$$…$$`, `\(…\)`, `\[…\]`, xét escape. Delimiter thiếu,
  sai cặp, lồng nhau hoặc vùng toán rỗng → `mixed` kèm metadata cảnh báo.
- `$x=1$.` và `1. $x=1$` là `formula`; `(II) $x=1$` là `mixed`.
  Không có nhãn `unknown`.
- Chỉ dùng `hunyuan_content`; không sửa text hoặc suy luận toán ngoài delimiter.
- Xem [rule, metadata và CLI](line_classification.md).

### Cropping và recognition
- Crop dòng `text` và chạy SVTR hiện có.
- Stage SVTR đã triển khai ở `src/svtr/`: đọc classification manifest, kiểm hash
  crop và chạy Paddle Inference CPU. Prediction lưu riêng ở `outputs/svtr/`.
- Sau SVTR, mỗi trang có thêm `ocr.json` tổng hợp từ OCR Hunyuan gốc, bổ sung
  label/classification và kết quả `svtr` theo line ID; giữ nguyên artifact nguồn.
- SVTR giữ input `3×48×800`. Crop quá dài được thêm nền trắng trên/dưới trước
  resize giữ tỷ lệ; ảnh input riêng có padding metadata, crop/bbox nguồn giữ nguyên.
  Xem [hướng dẫn SVTR](svtr.md). Construct chỉ có quy tắc định tuyến review tối thiểu.
- MFR ở `src/mfr/` chạy độc lập cùng classification manifest với SVTR, chỉ nhận
  formula crop. Pad trắng thành ảnh vuông trước resize 384×384 giữ tỷ lệ.
  Construct ghép metadata; formula MD/TXT vẫn lấy Hunyuan/final đã xác nhận.
  Xem [model, padding và CLI MFR](mfr.md). Verification đầy đủ chưa triển khai.
- Padding hợp lý để tránh mất dấu và ký hiệu.
- SVTR/MFR chỉ nhận ảnh crop, không nhận dự đoán HunyuanOCR.
- Dòng `mixed` giữ nguyên kết quả HunyuanOCR, không chạy model đối chứng.

### Xác nhận và quy tắc review trong Construct V1
- Chỉ dòng `text` chưa xác nhận, có SVTR thành công/nonblank, confidence hợp lệ
  **<0.95** và nội dung khác Hunyuan sau Unicode NFC mới là `pending_review`.
  Ngưỡng cấu hình được, lưu trong output; NFC chỉ dùng so sánh, không sửa text.
- Confidence thấp nhưng giống, confidence cao nhưng khác, confidence thiếu/lỗi,
  model lỗi/rỗng, mixed/formula/unknown và LaTeX lỗi không tự tạo review request.
  Issues và `unverified` vẫn được lưu; hàng đợi review không đồng nghĩa mọi cảnh báo.
- Không tự gán agreement/reviewed từ confidence hoặc sự giống nhau giữa model.
- Nội dung cuối chỉ được ưu tiên khi line `status` là agreement/reviewed và có
  string `final_text` hoặc `final_content` hợp lệ, kể cả chuỗi rỗng.
- Verification đầy đủ là công việc sau V1; MFR chỉ thêm prediction, chưa so sánh formula.
  Không dùng SymPy, rút gọn công thức hoặc sửa bài làm.

### Human review
- Hiển thị ảnh crop và hai kết quả nhận dạng nếu có.
- Người dùng chọn một kết quả hoặc nhập nội dung đúng theo ảnh.
- Lưu quyết định và nội dung cuối cùng.
- Cho phép xem ảnh gốc để kiểm tra vùng bị cắt sai hoặc bỏ sót.

### Document Construct
- Stage `src/document_construct/` nhận completed manifest OCR/Classification/SVTR,
  tùy chọn thêm MFR manifest từ cùng classification run,
  hỗ trợ SVTR cũ và enriched, không cần ảnh/model/API để construct.
- Ưu tiên final đã xác nhận; text dùng SVTR thành công/nonblank, thiếu/lỗi/rỗng
  fallback Hunyuan. Formula/mixed/unknown giữ Hunyuan nguyên dòng.
- Sắp trang bằng `page_index`, dòng bằng `reading_order`; đối chiếu inventory,
  giữ gap/unresolved khi thiếu hoặc mơ hồ, không tự sửa ID/order hay bù nội dung.
- `is_complete` độc lập với xác nhận. `is_provisional` là có dòng hiện diện chưa
  xác nhận; `is_fully_verified` yêu cầu ít nhất một dòng và mọi dòng hiện diện
  đã xác nhận. Tài liệu thiếu dòng vẫn có thể verified với phần còn lại.
- `document.json` là dữ liệu có cấu trúc chính thức, có prediction, bbox/crop,
  transforms, provenance và byte ranges; Human Review render từ JSON.
- MD/TXT chỉ có nội dung được chọn, giữ nguyên Unicode/whitespace/LaTeX. Markdown
  tương thích LaTeX nhưng chưa bảo đảm tái tạo bố cục hiển thị.
- Xuất được bản nháp/partial có metadata rõ ràng; manifest ghi cuối. Exit 2 nghĩa
  export hoàn tất có cảnh báo/chưa xác nhận, không phải crash. Không suy điều kiện
  chấm điểm từ việc export thành công hoặc không còn pending_review.
- Xem [API, contract và CLI Construct](document_construct.md).

## 4. Data contract

Ví dụ nội dung cuối do Verification/Human Review tương lai cung cấp
(chưa được stage Classification/SVTR tạo):

```json
{
  "page_id": "p01",
  "line_id": "p01_l04",
  "reading_order": 4,
  "bbox": [120, 250, 850, 310],
  "crop_path": "crops/p01_l04.png",
  "label": "text",
  "hunyuan_content": "Bài làm của học sinh",
  "status": "reviewed",
  "final_source": "human",
  "final_content": "Bài làm của học sinh"
}
```

- bbox: pixel xyxy trên ảnh đã tiền xử lý; lưu metadata ánh xạ về ảnh gốc ở cấp trang.
- status: `agreement`, `pending_review`, `unverified`, `reviewed`.
- Dòng mixed chưa xác nhận vẫn là unverified, không tự tạo final content.
- Không ghi đè output gốc của các model khi kiểm duyệt.
- Construct chỉ thêm khối `construct` vào bản sao dòng, không điền nội dung tạm
  vào `final_content`; output có schema `schemas/document.schema.json`, không
  thay đổi canonical v2 hoặc tạo giả MFD/masking outcomes.

## 5. Triển khai và kiểm thử

- Phát triển source code local, quản lý bằng GitHub.
- Clone repo lên Google Colab GPU T4 để test từng module và end-to-end.
- Lưu weights ngoài GitHub (Google Drive hoặc Hugging Face).
- Sau HunyuanOCR/Classification, SVTR và MFR có thể chạy theo bất kỳ thứ tự nào
  hoặc song song; mỗi nhánh dùng CLI/process riêng, Construct ghép khi cả hai hoàn tất.
- Notebook chỉ gọi source code, hiển thị kết quả và benchmark.
- Có CLI chạy pipeline; web review có thể dùng Gradio sau khi CLI ổn định.
- Chưa cần thuê server.

## 6. Thứ tự thực hiện

1. Kiểm tra repo hiện tại và tái sử dụng preprocessing, SVTR, MFR nếu đã có.
2. Test HunyuanOCR: nội dung, bbox cấp dòng, tiếng Việt, công thức.
3. Xây dựng adapter, classification và cropping.
4. SVTR, MFR và Document Construct offline đã có; hai nhánh recognition giữ output độc lập.
5. Xây dựng Verification và Human Review dựa trên JSON; giới hạn review theo policy.
6. MFR đã tích hợp nhánh độc lập; xây dựng so sánh formula sau khi có policy thực tế.
7. Chạy end-to-end trên Colab và benchmark CER/WER, độ chính xác công thức,
   bbox, tỷ lệ bất đồng/kiểm chứng, latency và VRAM; đánh giá riêng dòng mixed.

## 7. Phạm vi V1

- Không triển khai MFD hoặc tách công thức inline.
- Không fine-tune HunyuanOCR ở giai đoạn này.
- Giữ pipeline truyền thống làm baseline, không xóa code hiện có.
- Chưa tích hợp RAG/LLM grading; đầu ra OCR là đầu vào cho giai đoạn đó.
- Chấp nhận hạn chế: dòng inline chưa được kiểm chứng độc lập; dòng HunyuanOCR bỏ sót và lỗi đồng thuận giữa hai model không được cơ chế so sánh phát hiện.
- Trước khi sửa code, đọc repo, xác định module tái sử dụng và lập kế hoạch triển khai. Không thay đổi các module ngoài phạm vi nếu không cần thiết.
