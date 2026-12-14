# Sửa chính tả và ghép đề thi nhiều ảnh

Để gửi thẳng ảnh local tới API Colab rồi chạy cả correction/export bằng một
lệnh, dùng [runner `src.exam_pipeline`](exam_pipeline.md). Các bước dưới đây
vẫn dùng được khi đã có manifest/JSON từ capture hoặc notebook.

Luồng sử dụng: **JSON từ notebook → manifest thứ tự trang → corrected.json →
một document.md cho toàn đề**. Hai module chạy local, dùng requirements Python
hiện có; không cần GPU hoặc ảnh/crop còn tồn tại. Server OCR vẫn nhận một ảnh
mỗi request và giữ nguyên output Document Construct.

## Lấy JSON từ notebook

Trong `notebooks/deploy_ocr_colab.ipynb` hoặc
`notebooks/deploy_ocr_colab_svtr_gpu.ipynb`, sau khi server sẵn sàng:

Notebook GPU worker mặc định lấy branch `feature/llm-correction-local` từ GitHub,
đã đặt đường dẫn import và bật capture. Chỉ cần chạy cell upload, chọn ảnh, rồi
chạy cell tiếp và nhập thứ tự bằng số, ví dụ `2,1,3` theo danh sách được in ra.
Mỗi lần chạy tạo thư mục/ZIP mới; không cần sửa tên file trong code. Có thể điền
`EXAM_IMAGE_ORDER` thủ công nếu muốn. Notebook cũ vẫn dùng các bước thủ công sau:

1. Đến phần **Xuất một đề gồm nhiều ảnh**, bật `CAPTURE_EXAM = True`, chạy cell
   upload và chọn tất cả PNG/JPEG của cùng một đề.
2. Điền `EXAM_IMAGE_ORDER = ['trang-1.png', 'trang-2.jpg', ...]` theo thứ tự trang
   thực tế. Phải liệt kê đủ mỗi ảnh một lần; không lấy thứ tự dictionary upload.
3. Đặt `EXAM_DOCUMENT_ID` và `EXAM_OUTPUT` là thư mục mới. Chạy cell tiếp theo
   để gọi OCR tuần tự, lưu nguyên JSON phản hồi và tải một ZIP.
4. Giải nén trên máy local, giữ cấu trúc `exam-input.json` và `ocr/`. Không cần
   giữ API/tunnel Colab khi đã có JSON đầy đủ.

Helper `capture_exam_run()` chỉ lưu dữ liệu và inventory, không gọi DeepSeek.
Ảnh lỗi HTTP/JSON/schema được ghi failed, giữ JSON trước đó và xử lý ảnh tiếp.
`exam-progress.json` chứa đầy đủ thứ tự/hash/trạng thái, ZIP vẫn tải khi partial
hoặc blocked. `exam-input.json` chỉ tồn tại khi tất cả ảnh OCR thành công; không
chạy DeepSeek với bài thiếu ảnh. `review_required` vẫn giữ nguyên cảnh báo.
Wrapper `capture_exam()` cũ chỉ trả Path khi complete; incomplete báo lỗi và giữ files.

Trong notebook GPU, chạy cell **Resume captured exam**, chọn run trong danh sách,
và upload lại đúng bytes/tên ảnh gốc bằng cell `CAPTURE_EXAM = True` nếu cần.
Enter chỉ gửi ảnh chưa chạy; nhập `RETRY` mới gửi lại ảnh failed/unknown sau khi
server xác nhận idle. Các JSON thành công được kiểm hash và bỏ qua. Đổi ảnh,
thứ tự hoặc model/config phải tạo run mới. Không sửa/xóa progress để ép complete.

Mất response/timeout là unknown outcome, không tự POST lại. Chỉ 429 OCR_BUSY/503
OCR_RECOVERING hoặc OCR_UNAVAILABLE xác nhận chưa nhận job mới được retry hữu hạn;
health phải xác nhận idle, tổng chờ mặc định 600 giây/ảnh. Sai key hoặc lỗi lưu
trữ thì block, giữ files đã ghi. Upload tối đa 15 MiB/ảnh, JSON tối đa 32 MiB.
Tải ZIP trước khi xóa runtime; runtime bị xóa không còn giữ output để resume.
V1 resume trực tiếp thư mục còn tồn tại trong runtime; ZIP là bản sao dự phòng,
không có cell tự khôi phục ZIP vào runtime mới. Không đảm bảo exactly-once qua đứt mạng.

Có thể tự lưu `result` từ notebook bằng JSON UTF-8 và viết manifest tương tự:

```json
{
  "document_id": "de-001",
  "pages": [
    {"page_index": 1, "source_json": "ocr/anh-1.json", "source_page_id": "page-a"},
    {"page_index": 2, "source_json": "ocr/anh-2.json", "source_page_id": "page-b"}
  ]
}
```

Lấy `source_page_id` đúng từ `pages[].page_id` trong từng response. Mỗi response
có thể đều ghi `page_index=1`; **manifest mới quyết định thứ tự trong toàn đề**.
Nếu response chứa nhiều trang, khai báo từng trang bằng một entry riêng.
Đường dẫn tương đối với manifest, không chứa `..` hoặc symlink thoát thư mục.
ID dòng có thể lặp giữa hai response; định danh toàn đề là trang + ID dòng.
Một đề dùng một manifest; nhiều đề dùng các manifest/thư mục khác nhau.

## Gọi DeepSeek và xuất Markdown

Chạy từ repository bằng venv đã cài `requirements.txt`. Nếu chưa có venv,
tạo venv local rồi cài requirements theo README; không cần requirements GPU.
CLI tự nạp `.env` trong thư mục chạy lệnh, không tìm lên thư mục cha.
Chạy từ repository root và lưu key trong `.env` trên máy local:

```dotenv
DEEPSEEK_API_KEY=replace-with-your-deepseek-key
DEEPSEEK_MODEL=deepseek-flash
```

Biến môi trường đã đặt sẵn được ưu tiên hơn `.env`; `--model` được ưu tiên hơn
`DEEPSEEK_MODEL`. Giá trị trong `.env` được đọc nguyên văn, không nội suy `${...}`.
Không cần `export` khi dùng `.env`. File `.env` đã được gitignore; `.env.example`
chỉ chứa placeholders. Key DeepSeek không đặt trong notebook hoặc Colab Secrets.
`OCR_API_KEY` ở Colab là key riêng do người dùng tự đặt để bảo vệ OCR server.

```bash
.venv/bin/python -m src.llm_correction \
  --input /path/to/exam-de-001/exam-input.json \
  --output /path/to/exam-de-001/corrected.json

.venv/bin/python -m src.document_export \
  --input /path/to/exam-de-001/corrected.json \
  --output /path/to/exam-de-001/document.md
```

Hai lệnh là hai bước độc lập. Exit **0**: hoàn tất không warning; **2**: đã xuất
file đầy đủ nhưng có warning/fallback/upstream chưa được xác minh; **1**:
input/config/I/O lỗi. Exit 2 vẫn cho phép chạy renderer; không dùng `&&` như thể
mọi mã khác 0 đều là không có output. File đích đã có sẽ bị từ chối ghi đè;
chọn tên/thư mục mới khi chạy lại. Ghi file theo cơ chế atomic, không công bố
file đích nửa chừng.

**Mặc định hiện tại là `--mode full-document`.** Hai nguồn OCR thô của toàn đề
được gửi cùng một request. `corrected.json` chứa Markdown/review, có
`mode=full_document`; context nằm cạnh file, ví dụ `corrected-context/`.
Renderer hiện tại đọc được định dạng này và định dạng spans cũ. Chọn
`--mode spans` để dùng lại correction theo word spans; không tự đổi mode theo
kiểu client được truyền vào hoặc tự fallback sang mode khác khi lỗi API.

Mặc định model là `deepseek-flash`; `DEEPSEEK_MODEL` hoặc `--model` có thể chọn
model khác phù hợp API. Mặc định toàn bài: connect timeout 10, read timeout 180
giây, max tokens 8192, max input chars 120000. Timeout không phải deadline toàn
đề. Trong `--mode spans`, read timeout mặc định 90, max tokens 4096,
`--max-batch-chars 12000`, `--max-batch-lines 20`. Hai flag batch chỉ nhận ở
mode spans, không bị bỏ qua ngầm ở mode toàn bài. Giới hạn batch đo trên JSON
payload chứa context và spans, không chỉ chiều dài dòng OCR. Dòng quá lớn được
giữ nguyên với `BATCH_LIMIT_EXCEEDED`, không cắt ngang từ/công thức. Giới hạn
cho phép: batch chars 1–120000, lines 1–100, max tokens 1–16384.

Endpoint cố định `https://api.deepseek.com/chat/completions`, không streaming,
không retry hoặc theo redirect. JSON mode dùng `response_format=json_object`,
prompt yêu cầu JSON theo contract của mode; vẫn kiểm nội dung trắng,
`finish_reason`, contract và giới hạn response 2 MiB. Mode spans kiểm thêm
ID/ký tự editable. Nguồn tham số và các trường hợp
blank/truncated: [JSON Output](https://api-docs.deepseek.com/guides/json_mode/),
[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/).

## Khôi phục toàn bài từ hai Markdown OCR

Chế độ này đọc JSON OCR đã lưu, ghép hai bản **OCR thô** Hunyuan/SVTR theo thứ
tự manifest rồi gửi cả hai trong **một request**. Gồm toàn bộ dòng, cả dòng mà
word-span guard cũ bỏ qua; mốc trang/vùng giúp đối chiếu nhưng không xuất vào
bản chép. SVTR thiếu/lỗi được đánh dấu `[KHÔNG CÓ SVTR]`, không thay ngầm bằng
Hunyuan. Không dùng các Markdown đã qua correction làm nguồn OCR lần nữa.
Đây là mặc định của CLI correction chuẩn và các run mới của `src.exam_pipeline`.
Hai lệnh correction/export ở trên dùng ngay chế độ này mà không cần flag mới.

Python dùng `run_full_correction(manifest, output_json, client=...)`; hai API
`correct_exam`/`run_correction` trong `pipeline.py` vẫn là API word-span legacy.
Client toàn bài có `complete_json(messages)` và thuộc tính `model`; caller quản
lý vòng đời khi truyền client vào. Không tự suy mode từ methods của client.

CLI bundle riêng sau vẫn hỗ trợ khi muốn cả nguồn, request, JSON và Markdown
trong một thư mục mới:

```bash
.venv/bin/python -m src.llm_correction.full_document \
  --input outputs/bai-001-test-01/exam-input.json \
  --output-dir outputs/bai-001-test-01/full-document-02
```

Lệnh tự đọc `.env` như correction cũ; cần key DeepSeek, không cần Colab/GPU hoặc
ảnh gốc còn tồn tại. Gọi API thật có thể phát sinh phí. Thư mục phải mới, không
ghi đè hoặc tự retry/resume. Nếu API lỗi, request và nguồn đã xuất vẫn giữ để
kiểm tra; muốn gọi lại dùng thư mục mới.

Artifact trong thư mục output:

- `hunyuan.md`, `svtr.md`: toàn bộ hai prediction OCR, có mốc trang/vùng.
- `request.json`: chính xác system prompt và user context gửi model.
- `restoration.json`: mode `full_document`, model, hash request, Markdown,
  danh sách review có tham chiếu trang, checks và warnings.
- `document.md`: chỉ nội dung Markdown được model trả về; review nằm riêng.

Model đọc ngữ cảnh toàn bài, được nối/tách từ và sửa ngoài candidate; không
ưu tiên cố định SVTR theo độ dài. Prompt yêu cầu giữ ý/cách diễn đạt, số và
công thức, không sửa kiến thức/giải đề hoặc thêm dữ kiện theo kiến thức ngoài.
Chỗ nghi ngờ cần ghi review. Prompt trong source `FULL_DOCUMENT_PROMPT` và
request lưu lại cho phép kiểm tra chính xác chỉ dẫn của từng lượt.

**Khác với chế độ word-span:** đây là khôi phục văn bản tự do, không dùng
`validate_corrected_document` hoặc chặn từng edit. `restoration.json` là hợp
đồng riêng, renderer `src.document_export` hiện tại nhận diện theo mode và kiểm
contract trước khi lấy Markdown. Renderer cũ chưa hỗ trợ mode này cần cập nhật
source. Không thể bảo đảm model giữ mọi ký tự hoặc không bỏ nội dung. Chế độ
`spans` vẫn có giới hạn word-span đã mô tả.

Code so chuỗi token **chữ số** và các span math có delimiter với Hunyuan thô:
`NUMBERS_CHANGED`, `FORMULAS_CHANGED` khi khác; delimiter lỗi có
`MALFORMED_MATH_OUTPUT`. Đây là cảnh báo để review, không tự hoàn tác output.
Kiểm chữ số không bao phủ số viết bằng chữ hoặc chứng nhận đáp án/nghĩa đúng;
math check literal cũng có thể coi nhãn câu bị OCR bọc `$...$` là công thức.
Mọi kết quả chế độ này có `status=review_required`, exit **2** kể cả khi checks
đạt. Exit **1** là lỗi input/config/API/I/O, không có bản chép hoàn chỉnh.

Mặc định read timeout 180 giây, max tokens 8192, giới hạn tổng serialized
messages 120000 ký tự Unicode. Có `--model`, `--read-timeout`, `--max-tokens`,
`--max-input-chars` (1–2000000). Input vượt giới hạn bị từ chối trước API,
không cắt ngắn hoặc chia batch ngầm. HTTP transport giữ endpoint/JSON mode,
giới hạn response và không retry/redirect như correction cũ.

Lượt thật `outputs/bai-001-test-01/full-document-01/` với `deepseek-flash` cho
thấy khôi phục ngữ cảnh tốt hơn bản word-span ở các đoạn đã so ảnh: “nhân tố
quyết định”, “Giải quyết đúng đắn”, “đòi tự do dân chủ”, “hình thức chủ yếu là
bạo lực”, câu nối qua trang. Vẫn thiếu số 8 và có “ở các nước”/“ít tổn máu”
thay cho “ở cả nước”/“ít tốn máu”; còn bỏ từ “về” trước “mối quan hệ”. Chưa có
ground truth độc lập để báo CER/WER hoặc kết luận chất lượng trên tài liệu khác.
[Evidence chi tiết](deepseek_document_validation.md#khôi-phục-toàn-bài-hai-nguồn--14122026).

## JSON kết quả của chế độ spans

### Hai nguồn OCR cho DeepSeek

Correction đọc cả Hunyuan và SVTR từ JSON OCR gốc. Với dòng `text`/`mixed` có
SVTR `status="ok"` và text không rỗng, request thêm ngữ cảnh chỉ đọc:

```json
{
  "ocr_sources": {
    "hunyuan": "cám ức, hoà bình.",
    "svtr": "cơm áo, hòa bình.",
    "preferred_source": "svtr",
    "char_length_ratio": 1.0,
    "svtr_confidence": 0.93
  }
}
```

Tính độ dài sau NFC và bỏ mọi khoảng trắng; tỷ lệ là độ dài ngắn chia độ dài
dài. **Tỷ lệ ≥0.80 ưu tiên SVTR**, thấp hơn ưu tiên Hunyuan để tránh lấy một
crop ngắn thay cho cả đoạn. So sánh đối xứng: SVTR có thể ngắn hoặc dài hơn.
Tỷ lệ dùng để quyết định trước khi làm tròn số hiển thị. Confidence chỉ là
context, không dùng làm ngưỡng chọn nguồn và không biểu thị accuracy.

Ưu tiên là chỉ dẫn cho DeepSeek, không tự ghi đè nguyên dòng bằng SVTR. `text`,
`original`, spans và guard vẫn dựa trên `construct.selected_content`; số,
công thức, ký hiệu, khoảng trắng và số lượng từ giữ theo bản đó. Nếu hai nguồn
khác cấu trúc từ, guard có thể chỉ cho sửa được một phần. Hai chuỗi dài gần
nhau cũng không chứng minh cùng nội dung hoặc bbox đúng.

Thiếu/lỗi/skipped SVTR hoặc nhãn formula/unknown thì không thêm nguồn SVTR.
Nguồn được ghép bằng **page_index toàn đề + line_id**, tránh ID dòng trùng giữa
các response. Context hai nguồn tính vào giới hạn batch; không cắt ngắn nguồn
để vượt giới hạn. Các dòng bị guard bỏ qua vẫn không gọi DeepSeek.

`ocr_sources` và `ocr_candidates` chỉ nằm trong request, không chép vào corrected
document. Schema V1 bổ sung root `rejected_edits` tùy chọn khi có đề xuất bị
chặn; renderer và resume hiện tại vẫn đọc được output cũ. File có trường này
cần renderer source mới vì schema của bản cũ từ chối trường lạ. Để thử policy mới
trên OCR đã lưu, chạy correction sang tên mới rồi export,
không OCR lại hoặc dùng resume để kỳ vọng thay corrected cũ:

```bash
.venv/bin/python -m src.llm_correction \
  --mode spans \
  --input outputs/bai-001-test-01/exam-input.json \
  --output outputs/bai-001-test-01/corrected-aligned.json

.venv/bin/python -m src.document_export \
  --input outputs/bai-001-test-01/corrected-aligned.json \
  --output outputs/bai-001-test-01/document-aligned.md
```

Hai lệnh chạy riêng, không dùng `&&` vì exit 2 vẫn có artifact hợp lệ. Correction
gọi DeepSeek thật và có thể phát sinh phí; renderer chạy offline.

### Căn chỉnh từng từ và kiểm bằng chứng

Với dòng có hai nguồn hợp lệ, mỗi span được gắn `ocr_candidates` gồm từ Hunyuan
và từ SVTR ở cùng vị trí đã căn chỉnh. Thuật toán so chuỗi token, giữ số/dấu câu
làm mốc và chỉ nhận cặp từ xuất hiện trong **mọi** cách căn chỉnh có chi phí nhỏ
nhất. Từ lặp gây nhiều cách ghép không được đoán vị trí; các cặp rõ ràng khác
trong dòng vẫn dùng được. SVTR lệch độ dài dưới ngưỡng 80% không cung cấp từ
đối chứng. Mỗi nguồn giới hạn 256 token; vượt giới hạn thì nguồn đó không thêm
candidate. Đây là căn chỉnh chuỗi, không chứng minh bbox hoặc nội dung OCR đúng.

DeepSeek chỉ được đề xuất từ có trong candidate của **chính span đó**, so sau
NFC/casefold; từ gốc luôn được giữ như một lựa chọn. Chẳng hạn `mặt trên Việt`
và `mặt trận Việt` cho phép `trên → trận`, chặn `mặt → trận`. Các guard chữ,
số/công thức, dấu câu và khoảng trắng vẫn kiểm trước khi áp dụng.

Edit có cấu trúc hợp lệ nhưng thiếu bằng chứng bị chặn riêng, các edit hợp lệ
khác cùng batch vẫn được giữ. JSON thêm warning `UNSUPPORTED_OCR_EDIT` theo
dòng và root `rejected_edits`, ví dụ:

```json
{"page_index": 2, "line_id": "l7", "span_id": "p2-l7-w6",
 "original": "mặt", "replacement": "trận", "reason": "UNSUPPORTED_OCR_EDIT"}
```

`content` giữ từ gốc tại vị trí bị chặn; `rejected_edits` chỉ phục vụ review,
không tự đưa đề xuất này vào Markdown. Dòng vẫn có thể là `corrected` nếu có
edit khác được nhận, hoặc `unchanged` nếu không; root là `review_required`.
Sai schema/ID, edit trùng, replacement chứa số hoặc thay vùng được bảo vệ vẫn
làm cả batch fallback `INVALID_EDITS` như trước.

**Phạm vi:** bộ lọc bằng chứng áp dụng khi dòng có `ocr_sources`; thiếu/lỗi SVTR
thì giữ hành vi correction một nguồn hiện có. Hai nguồn cùng đọc sai sẽ không
tự phục hồi được; crop quá ngắn có thể khiến cả sửa đúng cũng bị chặn. Cần xem
ảnh gốc khi review. Chạy correction mới để dùng prompt/candidate mới; resume
không thay kết quả đã lưu.

### Schema document

Schema: `schemas/corrected_document.schema.json`. Chỉ giữ dữ liệu cần xuất và
đối chiếu, không chép bbox, raw output hay toàn bộ prediction vào file mới:

```json
{
  "schema_version": 1,
  "document_id": "de-001",
  "status": "review_required",
  "pages": [{
    "page_index": 1,
    "source_json": "ocr/anh-1.json",
    "source_page_id": "page-a",
    "lines": [{
      "line_id": "l1",
      "reading_order": 1,
      "label": "mixed",
      "original": "Tính diên tích khi $r=2$.",
      "content": "Tính diện tích khi $r=2$.",
      "status": "corrected"
    }]
  }],
  "warnings": [{"code": "UPSTREAM_REVIEW_REQUIRED", "page_index": 1}]
}
```

`original` lấy đúng `construct.selected_content` của notebook; không tự thay bằng
SVTR khi confidence cao. `label` giúp renderer biết dòng formula/unknown khi
không có JSON nguồn. Dòng có trạng thái:

| Status | Nội dung |
| --- | --- |
| `corrected` | Đã nhận edits hợp lệ và `content` khác `original` |
| `unchanged` | Đã xét nhưng không nhận thay đổi |
| `skipped` | Không có chữ mở cho sửa, toán mơ hồ, hoặc dòng vượt giới hạn |
| `fallback` | API/validation lỗi; giữ nguyên bản gốc |

Ba trạng thái cuối đều có `content == original`; `fallback` phải có warning
theo dòng. Warning chỉ chứa code và tham chiếu trang/dòng, không chứa key/raw
response. Root `ok` chỉ nghĩa không có warning xử lý; **không phải** OCR đã được
con người duyệt hoặc toàn bộ sửa chữ chắc chắn đúng nghĩa.

Các warning chính: `UPSTREAM_REVIEW_REQUIRED`, `MALFORMED_MATH_PAGE`,
`AMBIGUOUS_MATH_LINE`, `UNKNOWN_LABEL`, `BATCH_LIMIT_EXCEEDED`, `HTTP_429`,
`HTTP_503`, `NETWORK_ERROR`, `INVALID_RESPONSE`, `INVALID_EDITS`, `AUTH_ERROR`,
`AUTH_ABORTED`, `UNSUPPORTED_OCR_EDIT`. HTTP lỗi khác có code `HTTP_<status>`. Khi 401/403, ngừng gọi tiếp
và fallback các batch còn lại. Batch lỗi không hủy các batch tốt trước đó.

## Bảo vệ nội dung

Code scan công thức trên toàn trang trước khi chia batch, mở đúng các word
spans bằng chữ Unicode/combining marks, rồi dựng kết quả bằng cách thay các span
đó trên bản gốc. Chỉ mở chữ Latin Unicode và combining marks; không nhận
replacement là tên biến/đơn vị/số viết bằng chữ đã được nhận diện trong danh sách
bảo vệ hoặc ký hiệu toán Unicode. DeepSeek chỉ trả `edits` theo ID, không viết lại tài liệu.
Số, dấu câu, khoảng trắng, dòng, vùng LaTeX và thứ tự không nằm trong quyền sửa.
Renderer kiểm lại reconstruction trước khi ghi, nên sửa tay số trong `content`
nhưng giữ nguyên `original` cũng bị từ chối.

Các delimiter hỗ trợ: `$...$`, `$$...$$`, `\(...\)`, `\[...\]`, gồm công thức
nhiều dòng trong một trang. Nhãn `formula` giữ nguyên toàn dòng. Delimiter lỗi
giữ nguyên cả trang; biểu thức không delimiter có dấu toán/LaTeX mơ hồ giữ nguyên
dòng và cảnh báo. Biến đơn, mã có số, đơn vị/tên hàm toán quen thuộc và số viết
bằng chữ trong danh sách bảo thủ không được mở span. Đây không phải bộ hiểu toán
tổng quát, không bảo đảm phân biệt mọi biến/đơn vị lạ hoặc mọi số viết bằng chữ.

Guard bảo đảm vùng bất biến và cấu trúc, không chứng minh mọi thay đổi chữ đều
chỉ là chính tả. Cần xem lại các từ model đã đổi khi sử dụng đề chính thức.
Không đổi tên biến hoặc giải/sửa bài; chưa sửa khoảng trắng, dấu câu, tách/ghép
từ dính, khử ảnh chồng lấn hay phục dựng hình/bảng từ OCR thiếu cấu trúc.

Markdown có một newline giữa dòng, hai giữa trang; không tự chèn heading,
warning, số câu hoặc escape công thức. Câu tiếp từ ảnh sau nằm trong cùng file,
không bị viết lại hoặc nhân đôi; newline nội tại giữ nguyên. LaTeX cần renderer
Markdown hỗ trợ math để hiển thị. Không thể phát hiện trang người dùng không
khai báo hoặc nội dung OCR chưa từng nhận ra.

## Python API và ví dụ offline

```python
from src.llm_correction.pipeline import correct_exam, run_correction
from src.document_export import render_markdown, export_document

document = run_correction("exam-input.json", "out/corrected.json")
report = export_document("out/corrected.json", "out/document.md")
# correct_exam trả dict không ghi file; render_markdown trả UTF-8 bytes.
```

Client tùy chọn truyền vào `correct_exam`/`run_correction` có phương thức
`correct(records) -> list[edit]`; caller quản lý vòng đời client được truyền vào.
Mặc định tự tạo/đóng DeepSeek client. Input JSON và JSON Construct nguồn không
bị sửa. Renderer chạy hoàn toàn offline, chỉ cần `corrected.json`.

Ví dụ chạy được: `examples/exam_correction_input.json` cùng
`examples/deepseek_document_demo/ocr/`. Cặp
`examples/deepseek_document_demo/corrected.json` và `document.md` minh họa kết quả
hai trang; được tạo bằng **edits giả lập**, không phải evidence DeepSeek thật.
Có thể thử riêng renderer không cần key:

```bash
.venv/bin/python -m src.document_export \
  --input examples/deepseek_document_demo/corrected.json \
  --output /tmp/de-toan-demo-document.md
```

Kiểm chứng: [deepseek_document_validation.md](deepseek_document_validation.md).
