# Evidence: DeepSeek correction và Markdown nhiều trang

Ngày: 13/12/2026. Branch: `feature/llm-correction-local`.

## Kết quả

Đã triển khai loader nhiều JSON notebook, word-span guard, DeepSeek HTTP client,
batch correction/JSON CLI, renderer offline và cell capture nhiều ảnh trong cả
hai notebook triển khai. Một manifest của một đề sinh một `corrected.json` và
một `document.md`; JSON Construct gốc giữ nguyên để tra cứu.

**Kiểm chứng offline đạt. DeepSeek API thật và capture trên Colab thật chưa chạy.**
Environment của process trong phiên này không có `DEEPSEEK_API_KEY`; không đọc
hoặc thay `.env` để tìm key. Không suy chất lượng model từ fake HTTP/edits.

## Kiểm chứng đã chạy

| Kiểm tra | Evidence |
| --- | --- |
| D01 input contract | 26 tests đầu tiên: inventory, thứ tự giữa response độc lập, duplicate IDs, JSON/path/schema/immutability |
| D01–D02 guard | 68 tests; công thức nhiều dòng, Unicode NFC/NFD, số, đơn vị/biến, edits sai và reconstruction |
| D01–D03 client | 101 tests; request body, timeout/headers, JSON envelope, blank/truncated/malformed/duplicate keys, lỗi HTTP/network, response size |
| D01–D04 pipeline | 112 tests; rollback batch, auth abort, giới hạn batch, atomic/no-overwrite và subprocess CLI với fake HTTP |
| D05 và regression Construct/metadata | 277 tests + 7 subtests; Markdown golden bytes, guard revalidation, process chặn HTTP/model imports, lỗi I/O |
| Focused cuối gồm notebook/deployment | 158 tests pass sau review: thêm ký hiệu toán Unicode, số viết bằng chữ/đơn vị ở replacement, inventory sai kiểu, assistant role, exit 0/2/1 |
| Full regression | **932 tests + 64 subtests pass, 56.60s**; một warning deprecation TestClient/httpx có sẵn |
| Canonical contract CLI | `schema_version 2`, 6 pages, 2 formula regions, 2 text lines; validator pass |
| Compile | `compileall` cho hai package mới; notebook cells compile/no-output qua deployment tests |
| CLI example | Renderer xuất 108 bytes trùng `examples/deepseek_document_demo/document.md`, exit 2 đúng trạng thái upstream chưa verified |
| User notebook diff | Bỏ ba cell mới rồi so JSON notebook với snapshot trước triển khai: toàn bộ cell/config người dùng trùng khớp |
| Diff | `git diff --check` đạt; commit chỉ chọn file liên quan, không stage `.env`, weights hoặc notebook ngoài scope |

Lệnh full suite và canonical validator:

```bash
OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
.venv/bin/python -m compileall -q src/llm_correction src/document_export
git diff --check
```

Không có binary/module Ruff trong environment nên không ghi nhận một lint run
đã đạt. Compile và tests có kết quả thực như bảng trên; không thay dependencies
hoặc nới checks để phục vụ feature này.

## Mutation và review

Mutation thực hiện trên bản sao tạm, không sửa source/test đang bàn giao:

- Mở protected words: test đơn vị/biến/số viết bằng chữ thất bại.
- Cho ID edit trùng: test duplicate edit thất bại.
- Bỏ formula-label guard: 1 test thất bại, 47 test khác vẫn đạt.
- Bỏ `finish_reason` check: 2 test phản hồi chưa hoàn tất thất bại.
- Bỏ renderer validation: 5 test chống sửa số/công thức/layout thất bại.

Review tìm và tái hiện **10 failing cases trước sửa**, sau đó bổ sung guard:
replacement ký hiệu toán Unicode/đơn vị/số viết bằng chữ, biến Unicode subscript
hoặc ASCII có combining marks, inventory boolean/unhashable IDs, và role API
không phải assistant. Schema boundary kiểm input trước API calls; edits chỉ được
áp vào span ID của batch hiện tại. File writes tái dùng cơ chế hard-link atomic
đã có trong repository, tách helper bytes để dùng chung cho Markdown.

Rà các trục correctness/readability/architecture/security/performance: không
thêm provider framework hoặc dependency; tách HTTP khỏi renderer, không dùng
source URLs từ đề, không theo redirect/retry ngầm, response/batch có giới hạn,
không log nội dung đề/key. Warning references dùng set để tránh quét lại toàn
bộ warnings cho từng dòng. Không phát hiện blocker còn mở đối với đường đi
offline đã kiểm; khả năng sửa chính tả thực tế còn cần smoke phía dưới.

## Thay đổi và cách xem kết quả

- `src/llm_correction/`: `inputs`, `protection`, `prompts`, `client`, `pipeline`,
  CLI và helper `capture` dành cho notebook.
- `src/document_export/`: Python renderer, atomic file export và CLI.
- `schemas/corrected_document.schema.json`: schema output và manifest input.
- `src/contracts/io.py`: tách `write_bytes_exclusive` từ writer JSON cũ, giữ
  nguyên cơ chế atomic/no-overwrite; regression của consumers cũ đạt.
- Hai notebook có ba cell mới để upload và lưu đề theo thứ tự ảnh tường minh;
  không thay inference/model baseline. Cell mới được chạy với fake Colab files
  và fake HTTP trong test, không chỉ kiểm chuỗi source.
- `.env.example`, README, architecture, hướng dẫn và hai file task riêng được
  cập nhật. Thay đổi GPU có sẵn của người dùng trong `deploy_ocr_colab.ipynb` vẫn unstaged.
- `examples/exam_correction_input.json` và `examples/deepseek_document_demo/`
  chứa demo tổng hợp hai trang. Cặp JSON/Markdown dùng edits giả lập, không có
  dữ liệu bài thi cá nhân và không là benchmark chất lượng.

Ví dụ trước/sau: `Tính diên tích và` → `Tính diện tích và`; câu tiếp nối ở trang
sau vẫn trong cùng file, `$r=2$` và `$1+2+3$` giữ nguyên.

## Pending thực tế

- [ ] **DeepSeek API thật:** đặt key trong environment, chạy manifest mẫu vào
  thư mục mới, ghi model/config, đối chiếu mọi từ đã đổi và toàn bộ số/công thức.
  Khi có warning kiểm `warnings`; không dùng output giả lập làm evidence API.
- [ ] **Colab capture thật:** notebook chạy từ source branch/Git bundle có module
  mới, gọi server đang chạy với ít nhất hai PNG/JPEG, tải ZIP/giải nén local rồi
  chạy hai CLI. Kiểm đúng thứ tự và đủ trang; model/GPU smoke cũ vẫn có trạng
  thái riêng trong kế hoạch OCR/SVTR, không bị đánh dấu hoàn thành ở đây.

V1 chưa sửa tách/ghép từ, đổi dấu câu/khoảng trắng, phục dựng hình/bảng hoặc tự
khử ảnh chồng lấn. Toán không delimiter và số viết bằng chữ chỉ được nhận diện
bảo thủ, không phải bộ hiểu toán/ngôn ngữ tổng quát. Guard giữ vùng bất biến,
không chứng minh mọi edit chữ đều giữ nghĩa; output không tự human-verified.

Nguồn API: [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/),
[Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/).
Timeout/đọc response có giới hạn dựa trên
[Requests Advanced Usage](https://requests.readthedocs.io/en/latest/user/advanced/).

## Bổ sung nguồn SVTR — 14/12/2026

Theo yêu cầu người dùng, correction nhận thêm hai prediction trong `ocr_sources`
và chỉ dẫn `preferred_source`. SVTR hợp lệ được ưu tiên khi tỷ lệ độ dài ngắn/
dài đạt ít nhất 0.80 sau NFC/bỏ whitespace; lệch nhiều ưu tiên Hunyuan. Không
thay baseline `original` hoặc quyền sửa của word-span guard. Context chỉ nằm
trong request, corrected schema/renderer và output cũ giữ tương thích.

Source implementation: commit `811c569`. Review kiểm correctness, boundary
validation, không đọc lại file nguồn lần hai để ghép evidence, ID theo trang
toàn đề và line_id, batch budget bao gồm cả context, nguồn là dữ liệu chỉ đọc.

| Kiểm tra | Evidence |
| --- | --- |
| Tests nguồn mới | 22 cases: ngưỡng 80%/hai phía, NFC/whitespace, SVTR lỗi/thiếu, formula/mixed, paragraph/crop ngắn, ID lặp giữa trang |
| Provider boundary | Request DeepSeek thật về mặt code chứa hai nguồn/preference; HTTP response fake; không gọi API có phí |
| Guards/output | SVTR khuyên số khác vẫn không đổi math; edit chứa số bị fallback; original/input không mutate; renderer đọc output cũ |
| Batch limits | Context dài vượt budget bị skip/warning, không cắt nguồn hoặc gửi request vượt giới hạn |
| Mutation | Đảo điều kiện ưu tiên độ dài làm focused test fail; source khôi phục trước regression |
| Full regression | **1.240 tests +65 subtests pass, 72.92s**; một warning TestClient/httpx có sẵn |
| Contract/diff | Canonical validator và `git diff --check` đạt |

Audit offline trên JSON OCR của `bai-001-test-01`: 35 vùng có nguồn SVTR hợp lệ,
32 ưu tiên SVTR, 3 ưu tiên Hunyuan theo độ dài. Đây là metadata của tất cả vùng;
các dòng bị guard skip vẫn không gửi DeepSeek. Hai đoạn ảnh 1 có tỷ lệ 0.2959
và 0.4127 nên ưu tiên Hunyuan; cặp “cám ức” / “cơm áo” đạt 1.0 nên ưu tiên SVTR.

Chưa gọi DeepSeek thật với prompt hai nguồn và chưa tạo corrected/Markdown mới
cho bộ ảnh này. Output `corrected.json`/`document.md` của lượt trước giữ nguyên;
không dùng kết quả cũ để kết luận chất lượng policy mới. Lệnh chạy correction
lại vào file mới nằm trong [hướng dẫn](deepseek_document.md#hai-nguồn-ocr-cho-deepseek).
