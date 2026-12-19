# Đánh giá prompt khôi phục OCR

Ngày chạy: **15/12/2026**. Quyết định: **giữ prompt production hiện tại**.

## Phạm vi và phương pháp

So sánh `FULL_DOCUMENT_PROMPT` hiện tại với candidate bảo thủ tại
`experiments/prompts/full_document_conservative_v1.txt`. Dùng hai manifest đã
lưu của cùng bài `bai-001`: ảnh gốc và PDF đã căn chỉnh. Mỗi manifest chạy ba
cặp baseline/candidate tuần tự với cùng nội dung OCR, model `deepseek-flash`,
temperature 0, max tokens 8192 và timeout 10/180 giây. Tổng cộng 12 request,
đều hoàn tất; không chạy OCR, không gửi ảnh, không dùng Colab.

Trước khi gọi LLM, đối chiếu ảnh và khóa 4 cụm chữ đọc rõ cho mỗi manifest.
Chuẩn hóa NFC, chữ thường, bỏ dấu câu và gộp khoảng trắng; CER tính trên chuỗi
các từ đã chuẩn hóa, WER trên token từ. Các điểm là trung bình của 12 cụm trong
mỗi hàng (4 cụm × 3 lượt), không phải chấm toàn bộ bài. Chữ/crop không rõ được
đánh giá riêng bằng review ảnh, không đưa vào CER/WER. Hai manifest cùng một bài
nên không được xem là mẫu độc lập hay bằng chứng tổng quát.

## Kết quả

| OCR đầu vào | Prompt | WER trung bình | CER trung bình | Review trung bình mỗi lượt | `NUMBERS_CHANGED` |
|---|---|---:|---:|---:|---:|
| Ảnh gốc | Baseline | 0.0313 | 0.0139 | 6.7 | 3/3 |
| Ảnh gốc | Candidate | 0.0313 | 0.0139 | 10.3 | 3/3 |
| PDF căn chỉnh | Baseline | 0.0833 | 0.0800 | 6.7 | 0/3 |
| PDF căn chỉnh | Candidate | 0.0833 | 0.0800 | 9.3 | 0/3 |

Ở ba lượt PDF căn chỉnh, cả hai prompt đều thay một cụm đọc được thành cách
diễn đạt khác theo ngữ cảnh; candidate không khắc phục ca này (0/3 đạt). Ở ảnh
gốc, cụm đó được giữ nguyên bởi cả hai prompt. Candidate thêm một từ không được
ảnh hỗ trợ ở 2/3 lượt ảnh gốc. Candidate cũng tạo thêm review, nhưng số review
nhiều hơn không đồng nghĩa chúng hữu ích hơn. Chỉ các lần ảnh gốc có warning
`NUMBERS_CHANGED`; candidate không loại được warning này.

CER/WER trên các cụm đã khóa không tốt hơn ở bất kỳ điều kiện ảnh nào. Vì vậy
candidate không đạt cổng thay prompt; `src/llm_correction/prompts.py` giữ nguyên.
Lỗi đọc thiếu chữ trong crop/SVTR và vùng bbox không thuộc phạm vi prompt.

## Tái lập

Runner tạo request JSON đúng với body gửi provider, hash prompt/context/request,
response và kết quả validation trong `runtime-web/experiments/ocr-prompt/`.
Thư mục này chứa văn bản OCR và response LLM, được gitignore và không đưa vào
Git. Cấu hình, ground truth và chi tiết review của bài cũng được giữ local.

Các trial được lưu bất biến. Báo cáo `analysis-v1.json` là kết quả reanalysis
offline từ response và request đã xác minh; nó sửa cách chọn cửa sổ CER/WER để
không tính nhầm từ của câu kế tiếp khi output thiếu từ. Lượt live đầu tiên không
ghi latency từng request; runner hiện lưu `elapsed_ms` cho các lần mới. DeepSeek
client hiện không trả token usage.

```bash
WEB_PYTHON=../IT3150-3Minh-vlm-pipeline/.venv/bin/python
"$WEB_PYTHON" scripts/evaluate_ocr_prompts.py \
  --config runtime-web/experiments/config/bai001-prompt-conservative-20261215-v1.json --dry-run
"$WEB_PYTHON" scripts/analyze_ocr_prompt_run.py \
  --config runtime-web/experiments/config/bai001-prompt-conservative-20261215-v1.json
```

Lượt live đã chạy với cấu hình cục bộ `.env`; các lệnh trên không in key. Phân
tích lại chỉ đọc response đã lưu và không gọi provider. Đây là kết quả trên một
bài, bốn cụm đọc rõ mỗi điều kiện và một model; không khẳng định chất lượng trên
các bài hoặc chữ viết khác.
