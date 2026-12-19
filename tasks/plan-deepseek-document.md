# Kế hoạch: sửa chính tả bằng DeepSeek và xuất đề thi nhiều trang

Ngày: 13/12/2026. Trạng thái: **đã triển khai D01–D06 và kiểm chứng offline D07; smoke API/Colab thật pending**.
Checklist triển khai: [todo-deepseek-document.md](todo-deepseek-document.md).
Người dùng đã chọn lưu riêng hai file này, giữ tiến độ OCR/SVTR tại `plan.md` và `todo.md`.

## Mục tiêu

Nhận JSON trả về từ notebook OCR hiện có; dùng DeepSeek API sửa lỗi chính tả
tiếng Việt trong phần chữ. Giữ nguyên công thức, số, ký hiệu, thứ tự và nội dung
đề. Xuất một JSON đơn giản, sau đó module độc lập tạo một `document.md` chứa
toàn bộ các ảnh/trang của cùng một đề thi.

Luồng dự kiến:

```text
Các ảnh của cùng một đề
  → notebook / POST /ocr cho từng ảnh
  → lưu nguyên các JSON phản hồi
  → manifest khai báo đề + thứ tự trang
  → llm_correction: đọc → bảo vệ dữ liệu → DeepSeek → kiểm tra → corrected.json
  → document_export: đọc corrected.json → ghép theo thứ tự → document.md
```

## Căn cứ từ repository

- Hai notebook `deploy_ocr_colab.ipynb` và `deploy_ocr_colab_svtr_gpu.ipynb` nhận
  `result = response.json()` từ `POST /ocr`; hiện chỉ in JSON, chưa có luồng lưu
  nhiều ảnh của cùng một đề.
- `src/ocr_server/app.py` nhận một ảnh mỗi request. `OCRPipeline.run()` trả JSON
  `stage="document_construct"`, contract `pages[].lines[]`; nội dung đã chọn ở
  `line.construct.selected_content`. Policy hiện tại là `preserve_predictions`.
- API chạy từng ảnh riêng, nên `page_index` giữa các response có thể đều là 1;
  không dùng trường đó làm thứ tự toàn đề.
- `src/document_construct/` đã có ghép nhiều trang và export legacy. Validator
  của module này buộc `selected_content` khớp prediction/policy và kiểm byte
  ranges; sửa trực tiếp JSON này sẽ làm sai contract. Tạo output correction
  riêng, không ghi đè `construct` hoặc dùng validator legacy cho JSON mới.
- Có thể tái dùng JSON reader chặt chẽ/path resolver của `src/contracts/io.py`,
  validator document đầu vào và quy tắc delimiter của
  `src/line_classification/rules.py`. Không phụ thuộc ảnh/crop còn tồn tại:
  notebook có thể nhận artifact refs đã hết hạn (`ephemeral=true`).
- Kế hoạch OCR trước đây chuyển LLM sang phần việc riêng. Khi triển khai, dùng
  branch riêng, đề xuất `feature/llm-correction-local`, từ source đã có contract
  notebook hiện tại; không tự push/merge. Phiên lập kế hoạch này không đổi branch.

## Giả định và giới hạn V1

1. Người dùng lưu JSON phản hồi thành file; module local chỉ đọc JSON, không chạy
   lại OCR hoặc tải ảnh lên DeepSeek. API key lấy từ `DEEPSEEK_API_KEY`.
2. Một manifest tương ứng một đề. Người dùng xác định thứ tự ảnh; không đoán từ
   tên file, bbox, số câu, hoặc nhờ LLM sắp xếp. Nhiều đề dùng nhiều manifest.
3. Chỉ sửa cách viết của từng từ, gồm lỗi dấu tiếng Việt. V1 giữ nguyên khoảng
   trắng, dấu câu, xuống dòng; chưa ghép/tách từ bị dính hoặc viết lại câu.
4. Không giải bài, sửa ngữ pháp/văn phong, thêm đáp án, sửa LaTeX hoặc sửa số OCR
   nhận sai. Không xóa header/footer hoặc nội dung lặp giữa hai ảnh.
5. Công thức cần delimiter hợp lệ hoặc nhãn `formula` để bảo vệ chắc chắn.
   Với toán không delimiter, biến/ký hiệu/đơn vị mơ hồ, ưu tiên giữ nguyên và
   cảnh báo; không tuyên bố nhận diện hoàn hảo mọi biểu thức toán tự do.
6. “Hoàn chỉnh” nghĩa ghép đủ các trang đã khai báo, đúng thứ tự, giữ nội dung
   OCR và sửa chữ an toàn. Không phục dựng bố cục in, hình vẽ/bảng thiếu cấu
   trúc, nội dung OCR bỏ sót, hoặc trang người dùng chưa khai báo.

## Hợp đồng đầu vào

Manifest tối thiểu, ví dụ `exam-input.json`:

```json
{
  "document_id": "de-toan-001",
  "pages": [
    {"page_index": 1, "source_json": "ocr/anh-01.json", "source_page_id": "page-a"},
    {"page_index": 2, "source_json": "ocr/anh-02.json", "source_page_id": "page-b"}
  ]
}
```

- `source_json` tương đối với thư mục manifest, không thoát root qua `..` hoặc
  symlink. Không dùng `document_id` để tự ghép đường dẫn output.
- Mỗi entry chọn đúng một trang trong một JSON notebook. Nếu một response có
  nhiều trang, khai báo từng `source_page_id` trong manifest.
- `page_index` toàn đề là số nguyên dương liên tiếp từ 1, duy nhất; sắp theo
  trường này. Cặp `(source_json đã resolve, source_page_id)` không được lặp.
- Đọc và validate toàn bộ input trước khi gọi API. Thiếu file/trang, trùng thứ
  tự, ID mơ hồ, JSON sai schema, upstream `failed`/`is_complete=false`, gaps hoặc
  unresolved đều là lỗi đầu vào; không âm thầm xuất một đề thiếu trang/dòng.
- `review_required` upstream vì OCR chưa được con người xác minh vẫn được nhận
  nếu đầy đủ; ghi cảnh báo nguồn. Không nâng thành verified sau correction.
- Giữ thứ tự `reading_order` trong từng trang. `line_id` chỉ cần duy nhất trong
  trang; tham chiếu correction dùng cặp `(page_index, line_id)` để tránh va chạm
  ID giữa các lần OCR riêng.
- Nội dung gốc lấy đúng `construct.selected_content`, không tự chuyển sang SVTR,
  kể cả khi SVTR có confidence cao hơn. Nhãn lấy từ dòng nguồn; kiểm tra thêm
  delimiter, không chỉ tin nhãn `text`.

## JSON đầu ra tối giản

Tên mặc định trong tài liệu hướng dẫn: `corrected.json`. Ví dụ hai ảnh một đề:

```json
{
  "schema_version": 1,
  "document_id": "de-toan-001",
  "status": "ok",
  "pages": [
    {
      "page_index": 1,
      "source_json": "ocr/anh-01.json",
      "source_page_id": "page-a",
      "lines": [
        {
          "line_id": "l1",
          "reading_order": 1,
          "label": "mixed",
          "original": "Câu 1. Tính diên tích khi $r=2$.",
          "content": "Câu 1. Tính diện tích khi $r=2$.",
          "status": "corrected"
        }
      ]
    },
    {
      "page_index": 2,
      "source_json": "ocr/anh-02.json",
      "source_page_id": "page-b",
      "lines": [
        {
          "line_id": "l1",
          "reading_order": 1,
          "label": "mixed",
          "original": "Câu 2. Cho $x^2 + 1 = 0$.",
          "content": "Câu 2. Cho $x^2 + 1 = 0$.",
          "status": "unchanged"
        }
      ]
    }
  ],
  "warnings": []
}
```

- Dòng giữ thêm `label` để renderer độc lập nhận biết vùng formula/unknown,
  không cần mở lại JSON hoặc ảnh gốc.
- Dòng có `status`: `corrected`, `unchanged`, `skipped`, `fallback`.
  `corrected` chỉ khi đã chấp nhận sửa chữ và `content != original`;
  ba trạng thái còn lại bắt buộc `content == original`.
- `skipped`: dòng không có chữ cần sửa hoặc toán mơ hồ. `fallback`: API hoặc
  validation thất bại. Các trường hợp cần chú ý có warning theo trang/dòng.
- Warning dạng `{ "code": "...", "page_index": 1, "line_id": "l1" }`;
  `line_id` có thể bỏ khi lỗi cấp trang/nguồn. Tránh chép raw response vào warning.
- Root `status` là `review_required` khi có warning, `ok` khi không có warning;
  đây là trạng thái xử lý correction, không phải chứng nhận OCR đúng hoặc đã duyệt.
- Không chép bbox, raw predictions, crop paths, timing hay toàn bộ metadata
  notebook vào file mới. JSON gốc giữ nguyên để tra cứu qua source references.

## Cách bảo vệ công thức và số

Không để model viết lại toàn dòng rồi chỉ so danh sách số: cách đó có thể đổi
vị trí số hoặc quan hệ giữa số và công thức dù danh sách vẫn giống nhau.

1. Scanner lấy các vùng công thức `$...$`, `$$...$$`, `\(...\)`, `\[...\]`
   cùng delimiter; hỗ trợ vùng trải qua nhiều dòng trong một trang. Nhãn
   `formula` giữ nguyên cả dòng. Delimiter sai/không đóng khiến trang được giữ
   nguyên với warning; không đưa phần chưa phân định cho model.
2. Từ phần còn lại, chỉ mở các span từ gồm chữ Unicode và combining marks được
   phép sửa. Mọi ký tự khác và các span số, mã, biến, tên toán/đơn vị mơ hồ được
   giữ ở ledger local. Kiểm các dạng `1,25`, `1.000`, `-2`, `3/4`, `10%`, `2026`,
   `10⁻³`; không normalize Unicode hoặc định dạng lại ledger.
3. DeepSeek nhận text có đánh dấu span, chỉ trả danh sách sửa
   `{"edits":[{"span_id":"p1-l1-w2","replacement":"diện"}]}`.
   Không cần trả lại full document, page order, công thức hoặc số. Span ID do
   code tạo và không thể trùng với nội dung OCR; dữ liệu OCR chỉ là dữ liệu,
   không phải system instructions.
4. Kiểm response envelope, JSON/schema, span ID hợp lệ/không trùng và replacement
   không rỗng, chỉ chứa chữ/combining marks. Span không xuất hiện trong edits
   nghĩa giữ nguyên. Không nhận số, khoảng trắng, dấu câu hoặc control chars mới.
5. Dựng `content` bằng cách thay đúng editable spans trên bản gốc. Kiểm lại toàn
   bộ vùng bất biến ở vị trí tương ứng, giữ số/công thức theo đúng liên kết và
   thứ tự; không chỉ kiểm tập hợp hoặc checksum nối rời các vùng.
6. Edits không hợp lệ làm rollback toàn batch; giữ originals và `fallback`.
   Có thể batch theo số dòng/ký tự với giới hạn cấu hình; một từ vượt giới hạn
   thì giữ nguyên/cảnh báo, không cắt giữa công thức, từ hoặc request quá lớn.

Guard cơ học bảo vệ vùng bất biến và cấu trúc; **không thể chứng minh bằng code
rằng mọi thay đổi chữ đều chỉ là chính tả**. Prompt cấm đổi nghĩa, giữ nguyên từ
không chắc, và smoke test có người đối chiếu chữ đã đổi. Không đánh dấu output
là human-verified. Số viết bằng chữ cũng không được đổi giá trị trong prompt và
case review; không tuyên bố validator hiểu đầy đủ ý nghĩa số viết bằng chữ.

## DeepSeek API

- Dùng `requests` đã có trong dependencies; client nhỏ có transport injection
  để test offline, không thêm SDK/provider framework chỉ cho một nhà cung cấp.
- Endpoint `https://api.deepseek.com/chat/completions`, Bearer key từ env;
  model cấu hình qua `DEEPSEEK_MODEL` và kiểm lại model hỗ trợ khi triển khai.
  Không tự fallback model hoặc gửi secrets cho URL lấy từ JSON notebook.
- Dùng `response_format={"type":"json_object"}`, prompt có từ `json` và ví dụ
  edits. JSON mode không thay thế kiểm schema và các bất biến local.
- Có connect/read timeout, `max_tokens` và giới hạn batch. Không streaming.
  Từ chối blank content, `finish_reason` khác `stop`, JSON cắt dở, duplicate keys,
  sai kiểu, extra fields, span ID lạ hoặc trùng. Không tự sửa JSON bằng regex.
- V1 mặc định không tự retry: timeout, 429, 5xx giữ nguyên batch và cảnh báo;
  401/403 dừng các request tiếp theo, phần còn lại fallback. Thiếu key/cấu hình
  sai phát hiện trước chạy, trả lỗi rõ ràng và không ghi output thành công.
- Không log key, Authorization header, đề thi hoặc raw responses. Unit tests
  không gọi API thật. Smoke API thật là bước riêng khi có key và dữ liệu mẫu.

Nguồn chính thức đã đối chiếu khi lập kế hoạch:

- [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/): tham số
  JSON mode, hướng dẫn prompt, rủi ro blank content và giới hạn output.
- [Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/):
  envelope phản hồi, `finish_reason`, model và các tham số request.

## Ghép document.md

- `src/document_export/` là renderer thuần, chạy offline từ schema correction.
  Không gọi lại DeepSeek và không phụ thuộc GPU/Paddle/Torch hoặc crop files.
- Sắp trang theo `page_index`, dòng theo `reading_order`; kiểm duplicate/gap,
  status/content consistency và schema trước khi ghi. Không sort từ line ID.
- Một newline giữa dòng, hai newline giữa trang; giữ nội dung nội tại và
  delimiter LaTeX, không escape/normalize hoặc chèn tiêu đề tự tạo.
- Câu bắt đầu cuối ảnh 1 và tiếp tục ảnh 2 giữ liên tiếp trong cùng tài liệu,
  ngăn bằng khoảng cách trang đã quy định; không nhân đôi số câu hoặc nhờ LLM
  viết lại để nối câu. Không tự xóa nội dung giống nhau.
- `fallback` vẫn xuất phần gốc, cảnh báo xem ở JSON. Markdown không chứa token
  mask, trạng thái, warnings hoặc metadata; số/công thức giữ nguyên chuỗi nguồn.
- Mỗi đề xuất một cặp `corrected.json` và `document.md` tại thư mục caller chọn.
  File ghi theo cơ chế atomic không ghi đè mặc định; lỗi I/O không để lại file
  đích nửa chừng. Xuất JSON và Markdown là hai bước độc lập.
- CLI dự kiến (chưa có implementation):

```bash
.venv/bin/python -m src.llm_correction \
  --input exam-input.json --output outputs/de-001/corrected.json

.venv/bin/python -m src.document_export \
  --input outputs/de-001/corrected.json --output outputs/de-001/document.md
```

Exit code dự kiến: `0` thành công không warning, `2` xuất được nhưng cần xem
warning/fallback, `1` input/config/I/O lỗi và không có output hoàn tất mới.

## Thứ tự triển khai

| Task | Kết quả dùng được | Phụ thuộc |
| --- | --- | --- |
| D01 | Đọc manifest nhiều ảnh, chuẩn hóa và validate contract | Không |
| D02 | Bảo vệ vùng bất biến, dựng kết quả từ edits có kiểm tra | D01 |
| Checkpoint A | Contract và guard được chứng minh offline | D01–D02 |
| D03 | Một batch sửa chữ qua DeepSeek với response validation | D02 |
| D04 | Chạy correction cả đề, xuất JSON và xử lý fallback | D03 |
| Checkpoint B | JSON nhiều trang, không mất dữ liệu khi API lỗi | D03–D04 |
| D05 | Renderer offline xuất một Markdown cho cả đề | D04 |
| D06 | Notebook lưu nhiều response, ví dụ và hướng dẫn sử dụng | D05 |
| Checkpoint C | Luồng JSON notebook → JSON sửa → Markdown hoạt động | D05–D06 |
| D07 | Regression, review và smoke API thật nếu đủ điều kiện | D06 |

Mỗi task có acceptance/verification/files tại checklist. Triển khai tuần tự,
viết test tái hiện hành vi trước logic tương ứng; không cần nhiều agent cho V1.

## Rủi ro và kiểm soát

| Rủi ro | Tác động | Kiểm soát |
| --- | --- | --- |
| Model đổi số/công thức/đơn vị | Cao | Không mở các span này; dựng từ ledger gốc; test adversarial |
| Model thay từ đúng thành từ khác nghĩa | Cao | Prompt bảo thủ, phạm vi từng từ, giữ original, review mẫu; nêu giới hạn guard |
| Toán không delimiter bị coi là chữ | Cao | Nhãn nguồn + nhận diện bảo thủ, vùng mơ hồ giữ nguyên và cảnh báo |
| Mỗi ảnh đều có page_index=1/ID lặp | Cao | Manifest đặt thứ tự toàn đề; định danh theo trang + dòng |
| Bỏ trang cuối hoặc lấy nhầm đề | Cao | Manifest là inventory bắt buộc; kiểm đủ entry, người dùng chịu trách nhiệm nhóm đề |
| API lỗi/JSON trắng/cắt dở | Trung bình | Validate response và rollback batch; JSON có warning, không mất dòng |
| Công thức nhiều dòng hoặc delimiter hỏng | Cao | Scan cả trang; giữ nguyên trang khi không phân định an toàn |
| Output correction làm hỏng contract Construct | Cao | Schema riêng, originals bất biến; không sửa byte ranges legacy |
| Ảnh chồng lấn hoặc có hình/bảng | Trung bình | Giữ nội dung OCR; chưa tự khử trùng/phục dựng hình, ghi giới hạn V1 |
| Request lớn/lặp request gây tốn chi phí | Trung bình | Batch có giới hạn, không retry ngầm, cấu hình model/timeout rõ |

## Tiêu chí hoàn thành và giới hạn kiểm chứng

- Một đề ít nhất hai JSON ảnh sinh đúng một JSON sửa và một `document.md`;
  thứ tự trang/dòng đúng manifest, originals không đổi, số/công thức được giữ.
- Tests offline gồm Unicode NFC/NFD, inline/display math, công thức nhiều dòng,
  delimiter lỗi, số và mã, ID trùng giữa response, input thiếu/trùng trang,
  edits sai/phá guard, HTTP lỗi, JSON sai/trắng/cắt dở, I/O/no-overwrite và CLI.
- Full regression cùng canonical validator và `git diff --check` đạt; không
  chỉnh yếu schema/test hoặc thay inference OCR để qua checks.
- Smoke DeepSeek thật ghi model/cấu hình, kết quả đối chiếu trước/sau trên dữ
  liệu mẫu được phép dùng. Nếu chưa có key/kết nối, giữ pending; mock không là
  bằng chứng chất lượng sửa chính tả thực tế.
- Người dùng đã yêu cầu thực hiện kế hoạch sau khi chọn nơi lưu. Triển khai
  code được chấp thuận; smoke thật chỉ ghi đạt khi đã có evidence.

## Các lựa chọn đang dùng để có thể review

Đề xuất V1 chạy local sau notebook; manifest khai báo thứ tự thay vì tự đoán;
giữ khoảng trắng/dấu câu nên chưa sửa tách/ghép từ; không tự khử ảnh chồng lấn;
không sửa tên biến/đơn vị mơ hồ. Model DeepSeek cụ thể được chốt theo API hiện
hành khi triển khai. Các lựa chọn này không chặn việc lưu kế hoạch; nếu người
dùng thay đổi yêu cầu thì cập nhật contract trước khi viết code.

## Evidence triển khai

Full suite: **932 tests + 64 subtests pass**, 1 warning có sẵn (56.60s).
Hướng dẫn chạy: [deepseek_document.md](../docs/deepseek_document.md).
Báo cáo, review và giới hạn: [deepseek_document_validation.md](../docs/deepseek_document_validation.md).
Helper capture được đưa vào source để notebook chỉ điều phối; D06 chia thành
hai increment riêng (demo fixtures và capture/notebook/docs). Writer atomic bytes
được tách từ helper JSON dùng chung, không lặp cơ chế ghi file.
