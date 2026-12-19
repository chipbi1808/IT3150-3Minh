# Construct trong unified OCR pipeline mới

`OCRPipeline` gọi `construct_document(..., selection_policy="preserve_predictions")`. Text/formula/mixed đều giữ `hunyuan_content` nguyên trạng làm `construct.selected_content` provisional; SVTR đối chứng toàn bộ crop text/mixed ở `svtr.text` riêng, không tự chọn thắng/final/verified. Formula/disabled có SVTR text null và skip reason; lỗi model đối chứng có diagnostic/null và không làm mất tài liệu. LaTeX/ID/order/bbox/transforms/provenance không bị ghi đè.

Contract V1 `pages[].lines[]` được giữ, chỉ thêm optional `policy.selection_policy` và metadata `pipeline` ở root. `pipeline` chứa models, config_sha256, timings (số không âm), artifacts `{ephemeral, root}`. `ephemeral=true` nghĩa ảnh/crop đã dọn khi run trả về; crop paths/provenance là reference, không phải URL còn tải được. JSON giữ raw/fixed output, generation/truncation và repair metadata tại page nếu backend local có cung cấp. Không trả image bytes/base64.

Policy legacy vẫn là default của `construct_document`/CLI stage cũ; artifact thiếu selection_policy được hiểu legacy. Validator tái dựng đúng policy của artifact; policy mới không sửa ý nghĩa dữ liệu cũ. MFR helper chỉ import khi legacy caller truyền manifest MFR, không phụ thuộc runtime MFR trong inference mới. Construct không thực hiện LLM Correction.

Các mục bên dưới mô tả API/CLI và quy tắc **legacy**, giữ để đọc/benchmark artifacts trước refactor.

# Document Construct V1

Stage `src/document_construct/` dựng tài liệu từ OCR cấp dòng đã lưu. Không gọi
API, đọc `.env`, load weights, mở ảnh hoặc import runtime SVTR/Paddle/OpenCV.
MFR có stage riêng và được ghép từ metadata; Construct không chạy inference.
MFD và Verification đầy đủ chưa triển khai.

## API và CLI

```bash
.venv/bin/python -m src.document_construct \
  --input-manifest outputs/svtr/<run-id>/manifest.json \
  --mfr-manifest outputs/mfr/<mfr-run-id>/manifest.json \
  --artifact-root . --run-id construct-001 \
  --svtr-review-threshold 0.95
```

`--mfr-manifest` tùy chọn ghép nhánh MFR độc lập vào input chính SVTR hoặc
Classification, yêu cầu cùng classification run ID và SHA-256. API `run_construct()`
nhận keyword `mfr_manifest=None`. Snapshot MFR được lưu riêng; `document.json`
giữ cả hai prediction và provenance. MFR không thay đổi nội dung MD/TXT hay policy
pending review. Lỗi MFR từng trang không xóa dòng chính; báo error và exit 1.
Xem [stage MFR và quy tắc ghép](mfr.md).

`--input-manifest` nhận completed manifest HunyuanOCR, Classification hoặc SVTR
chế độ tài liệu. SVTR một crop bị từ chối vì không có inventory tài liệu.
Manifest/path metadata tương đối được hiểu từ artifact root; cấm traversal và
symlink thoát root. Không truyền run ID thì dùng UTC timestamp + UUID; không ghi
đè run có sẵn, kể cả run trước ghi dở. Ngưỡng phải là số hữu hạn trong `[0, 1]`.

```python
from src.document_construct import construct_document
from src.document_construct.pipeline import run_construct
from src.document_construct.validation import validate_document

report = run_construct(manifest_path, artifact_root=".", run_id="construct-001")

# Hàm thuần: không I/O, không sửa pages hoặc inventory đầu vào.
document = construct_document(
    pages,
    source_inventory=[{
        "page_id": "p1", "page_index": 1, "line_count": 1,
        "expected_lines": [{"line_id": "p1_l1", "reading_order": 1}],
    }],
    svtr_review_threshold=0.95,
)
content_bytes = validate_document(document)
```

`pages` dùng cùng các trường sidecar OCR hiện tại. Dòng cần `page_id`, `line_id`,
`reading_order`, `bbox`, `crop_path`, `crop_sha256`, `hunyuan_content`; `label`,
`svtr`, final và page metadata giữ nguyên nếu có. `source_inventory` là list
page entries; `line_count` và `expected_lines` tùy chọn. Nếu bỏ inventory, chỉ
kiểm được count/order từ pages đã đưa vào, không thể phát hiện trang cuối bị bỏ.
`validate_document()` kiểm schema export, summary, lựa chọn nguồn/review và
byte ranges trước khi trả nội dung MD/TXT dưới dạng UTF-8 bytes.

## Chọn nội dung và review

1. Line `status` là `agreement` hoặc `reviewed`, có string `final_text` hoặc
   `final_content` → dùng nội dung đã xác nhận, kể cả `""`. Nếu cả hai là string
   nhưng khác nhau, hoặc giá trị final sai kiểu → issue, không nhận là confirmed.
2. Label text, `svtr.status="ok"` và prediction có ký tự hiển thị → dùng SVTR.
3. SVTR thiếu/lỗi/rỗng → fallback Hunyuan. Formula/mixed/unknown/thiếu nhãn →
   giữ Hunyuan nguyên dòng; không tự phân loại lại để chọn recognizer.

Chỉ text chưa xác nhận có **đủ cả hai điều kiện** sau mới là pending review:

- Confidence SVTR hợp lệ và **nhỏ hơn** ngưỡng (mặc định `0.95`).
- Nội dung SVTR khác Hunyuan sau NFC.

NFC chỉ dùng so sánh. Không trim/case-fold/bỏ dấu câu hoặc fuzzy matching.
Confidence đúng bằng ngưỡng không tính là thấp. Thiếu/không hợp lệ confidence,
prediction lỗi/rỗng, unknown, lỗi delimiter và formula/mixed chỉ có issue hoặc
unverified, không tự tạo review request. Có thể lọc hàng đợi Human Review theo
`line.construct.verification_status == "pending_review"`.

Không tự đánh dấu agreement/reviewed từ sự giống nhau hay confidence cao.
Ngưỡng `0.95` là mặc định vận hành chưa hiệu chuẩn. Final đã xác nhận luôn ưu
tiên, không bị model đưa vào review lại. Construct chỉ tiêu thụ thông tin xác
nhận được cung cấp, không xác thực danh tính/quyền của người review.

Chuỗi được chọn giữ nguyên ký tự, whitespace, dấu tiếng Việt và LaTeX. Chuỗi
model trắng/rỗng được dùng để quyết định fallback bằng `strip()` nhưng không
trim prediction được xuất. Chuỗi final rỗng đã xác nhận khác với model rỗng,
và khác với dòng không có trong inventory.

Scanner delimiter dùng lại Classification để ghi cảnh báo, không kiểm cú pháp
LaTeX bên trong hoặc tính đúng/sai toán học. Không dùng SymPy, biến đổi tương
đương, sửa công thức sai hoặc thay vùng toán bằng MFR.

## Inventory và trạng thái

Sắp page theo `page_index`, line theo `reading_order`. Mảng lưu đảo thứ tự không
đổi thứ tự đọc đã khai báo. Kiểm integer dương, page ownership, ID/order trùng,
count và expected line IDs. Không lấy số thứ tự từ tên line ID hoặc vị trí bbox.

Loader kiểm hash metadata, identity và nguồn OCR bất biến. SVTR mới kiểm cả
enriched OCR và recognition; SVTR cũ join OCR/classification/recognition theo
ID và đối chiếu geometry/crop. Classification được ghép với page metadata OCR.
Inventory trang preprocessing và dòng OCR nguồn giúp phát hiện thiếu downstream,
kể cả thiếu trang cuối. Không phát hiện được nội dung chưa từng được OCR nhận ra.

Record ID/order mơ hồ giữ trong `unresolved`, không tự chọn một bản. Dòng/trang
thiếu nằm trong `gaps`; khoảng thiếu dài được biểu diễn bằng
`reading_order`–`through_reading_order` hoặc `page_index`–`through_page_index`.
Không tạo line ID, bbox, text hoặc marker nội dung giả cho phần thiếu.

| Trường hợp | is_complete | is_provisional | is_fully_verified |
| --- | --- | --- | --- |
| Đủ dòng, chưa xác nhận | true | true | false |
| Đủ dòng, mọi dòng đã xác nhận | true | false | true |
| Thiếu dòng, phần còn lại chưa xác nhận | false | true | false |
| Thiếu dòng, mọi dòng còn lại đã xác nhận | false | false | true |
| Không có dòng, inventory zero hợp lệ | true | false | false |

`verification_summary.total_lines` chỉ đếm dòng đã lắp ráp, gồm cả dòng có text
rỗng; không đếm gap/unresolved. Tổng verified + unverified + pending_review bằng
total_lines; verified gộp agreement và reviewed. `is_fully_verified` luôn yêu cầu
ít nhất một dòng. Lỗi geometry/transform hoặc model không tự biến thành thiếu
inventory nếu các dòng vẫn có đủ; xử lý lỗi và completeness là thông tin riêng.

## Export và truy vết

```text
outputs/document_construct/<run-id>/
  started.json
  input_manifest.json     # snapshot byte-for-byte của manifest đầu vào
  document.json
  document.md
  document.txt
  manifest.json           # completion, ghi cuối
  failure.json            # chỉ khi ghi artifact bị lỗi
```

`document.json` là dữ liệu có cấu trúc chính thức, schema
`schemas/document.schema.json`; không phải canonical metadata bundle v2. Giữ
page/line metadata, raw predictions và khối `construct` riêng trên bản sao dòng:

```json
{
  "selected_content": "Nội dung đã chọn",
  "selected_source": "svtr",
  "verification_status": "unverified",
  "is_provisional": true,
  "reason": "SVTR_TEXT",
  "issues": [],
  "export_ranges": {"document.md": [0, 22], "document.txt": [0, 22]}
}
```

Ranges minh họa; thực tế tính theo UTF-8 bytes `[start, end)` trên toàn file.
Dòng final rỗng có range độ dài zero. Giữ crop path/hash và bbox từng dòng,
input image/transforms/preprocessing refs cấp trang; `construct_provenance`
liên kết manifest entry và metadata nguồn. Không ghi đè trường OCR/final nguồn.

Mặc định chỉ kiểm bytes/hash JSON đã tiêu thụ, không mở raw response, crop hoặc
ảnh gốc. `policy.image_bytes_checked=false`; thiếu ảnh vật lý không cản việc
construct từ fixture, references không chứng minh ảnh vẫn tồn tại/đúng hash.

MD/TXT chỉ chứa nội dung được chọn, không có tiêu đề/nhãn/trạng thái/cảnh báo tự
sinh. Hai file có cùng bytes: một newline giữa dòng, hai newline giữa trang,
không tự thêm newline cuối file; newline nội tại được giữ nguyên. Không thêm
hard-break, escape text, code fence hoặc đổi delimiter. Markdown tương thích
LaTeX nhưng có thể gộp nhiều dòng khi render; Human Review phải render từ JSON.

Manifest ghi hashes của cả ba export và `export_completed=true` chỉ sau khi
ghi đủ. Bản nháp thiếu dữ liệu không chèn marker vào MD/TXT; xem JSON/manifest
để biết phần thiếu.

## Exit code và partial output

- `0`: export hoàn tất, không cảnh báo/chưa xác nhận.
- `2`: export hoàn tất, còn cảnh báo hoặc nội dung chưa xác nhận; không phải crash.
- `1`: lỗi dữ liệu hoặc I/O. Lỗi dữ liệu có thể vẫn xuất đủ ba file cho phần hợp
  lệ (`export_completed=true`). Lỗi I/O không có completion manifest; các file
  đã ghi chỉ là run chưa hoàn tất, CLI ghi `export_completed=false` trên stderr.

Orchestrator chấp nhận `0`/`2` là stage đã chạy xong. Khi exit 1, đọc completion
manifest nếu có để phân biệt partial dữ liệu với ghi dở. Không chỉ nhìn file
document.json tồn tại. Input manifest sai cấu trúc/identity bị từ chối trước khi
tạo run; lỗi sidecar/hash được cô lập để các trang hợp lệ vẫn được xuất.

Đủ artifact hoặc không còn pending_review không chứng minh phù hợp để chấm điểm.
Consumer cần kiểm riêng `is_complete`, `is_fully_verified` và lỗi dữ liệu.
Construct không triển khai grading gate hoặc tự xuất bản bài làm đã xác nhận.

## Kiểm thử

```bash
.venv/bin/python -m pytest tests/test_document_construct*.py -q
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
```

Fixture tại `tests/fixtures/document_construct/` chứa JSON OCR thực tế, provenance
và SHA-256, không chứa ảnh/model. Các edge case sửa fixture trong thư mục tạm,
không ghi lại dữ liệu thực tế. Tests kiểm resolver/review, ba trường hợp rỗng,
completeness độc lập verification, Unicode/LaTeX, multi-page/gaps/duplicates,
immutability/hash/byte ranges, partial/IO errors và subprocess chặn network cùng
runtime model. Không suy OCR accuracy hoặc chất lượng grading từ các tests này.
