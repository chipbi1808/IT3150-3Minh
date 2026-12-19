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

## Căn chỉnh từng từ và lọc bằng chứng — 14/12/2026

Sau mốc S01, người dùng đã tạo `corrected-svtr.json`/`document-svtr.md` trong
`outputs/bai-001-test-01/`. Đối chiếu hai kết quả và ảnh cho thấy chỉ dẫn ưu tiên
SVTR có cải thiện nhưng vẫn có sửa thoái lui. Hai bước ưu tiên tiếp theo được
triển khai trong source: candidate ở đúng word span và bộ lọc edit bằng bằng
chứng hai nguồn. Không thay bbox, preprocessing hoặc guard dấu `+` ở lượt này.
Commit source: `b4ad117`.

Alignment dùng khoảng cách token có số/dấu câu làm mốc, tối đa 256 token mỗi
nguồn. Chỉ cặp từ bắt buộc trong mọi đường ghép tối ưu mới thành candidate.
Crop SVTR lệch độ dài không cung cấp candidate. Bộ lọc giữ từng edit có bằng
chứng tại span đó và lưu đề xuất bị chặn trong `rejected_edits`, warning
`UNSUPPORTED_OCR_EDIT` theo dòng. Dòng thiếu SVTR giữ correction một nguồn cũ.
Schema V1 thêm trường tùy chọn; các artifact cũ vẫn dùng được với source mới.

| Kiểm tra | Evidence |
| --- | --- |
| Alignment/sources/evidence | 45 tests: đúng vị trí, thay liên tiếp, NFC/case, từ lặp, nhiều cách ghép, crop ngắn, token cap, công thức, metadata review |
| TDD | Test từ mượn sai span và sửa thiếu bằng chứng fail trước implementation; sau fix giữ edit tốt và chặn edit sai trong cùng batch |
| Mutation | Cho phép candidate không thuộc support set gây regression fail; cho phép chọn tùy ý một trong nhiều cách ghép cũng gây test fail; khôi phục source sau mỗi mutation |
| Input/provider | Payload gửi client là bản sao, support set độc lập; client sửa candidate/line ID không tự cấp quyền sửa; input/output cũ không bị ghi đè |
| Guard/export | Sai số/ID/schema vẫn fallback cả batch; metadata review sai tham chiếu/từ gốc/đề xuất đã áp dụng bị từ chối; Markdown chỉ lấy content đã nhận |
| Checks khác | Canonical contract validator, compileall và diff check đạt |

### Replay trên kết quả đã có

Phát lại **40** đề xuất từng từ từ `corrected-svtr.json`, không gọi model:
**24 được nhận, 16 bị chặn**. Ba lỗi thoái lui đã chỉ ra đều bị chặn:
`thếng → thắng`, `mới → về` tạo “về về quan hệ”, và `mặt → trận` sai vị trí.
Ví dụ `eguần → quần`, `cám → cơm`, `ức → áo` vẫn được nhận. Các từ khác dù sửa
đúng nhưng không có đối chứng cũng bị giữ nguyên, đặc biệt đoạn ảnh 1 có crop
quá ngắn. Đây là đánh đổi bảo thủ, chưa phải số đo accuracy.

Artifact mới, giữ nguyên mọi output trước:

- `outputs/bai-001-test-01/corrected-aligned-replay.json`
- `outputs/bai-001-test-01/document-aligned-replay.md`

Replay giữ 10 dòng skipped, 13 corrected, 13 unchanged; không thể đề xuất thêm
`trên → trận` nếu lượt DeepSeek cũ chưa đề xuất edit đó. Chưa chạy API thật với
prompt/candidate mới. Cần chạy correction sang `corrected-aligned.json` rồi so
ảnh gốc, theo lệnh trong [hướng dẫn](deepseek_document.md#hai-nguồn-ocr-cho-deepseek).

### Giới hạn regression trên máy hiện tại

Lượt full suite ban đầu đạt **1.260 tests +65 subtests**, lỗi 2 tests trong
`tests/test_ocr_recovery_integration.py`: report blocked thay vì partial do
deadline HTTP OCR 1 giây. Chạy riêng file này đạt 1, lỗi 1; checkout tạm từ
commit cũ `4075ffb` cũng đạt 1, lỗi 1 với cùng test recovery-hang. Đo lần đầu
chạy pipeline synthetic không profile mất **1.019 giây**; profile cho thấy phần
lớn thời gian ở kiểm JSON schema. Đây là giới hạn timing của test có trước,
không phải lỗi của nhánh căn chỉnh/correction (worker không chạy correction).
Không tăng timeout, bỏ test hoặc nới guard để báo suite xanh.

Sau kiểm tra mutation và bổ sung test nhiều cách ghép, lượt full suite cuối:
**1.262 tests +65 subtests đạt (106.85s)**, còn **1 lỗi recovery-hang** giống
checkout cũ; một warning TestClient/httpx có sẵn. Tất cả tests correction,
provider và export đạt. Ba artifact `corrected.json`, `corrected-svtr.json`,
`corrected-aligned-replay.json` đều qua validator/renderer mới; Markdown replay
khớp bytes xuất từ JSON.

Review correctness/readability/architecture/security/performance: hai module
nhỏ tách alignment và evidence; không thêm dependency hoặc endpoint; ma trận
alignment giới hạn kích thước; không tin payload client; proposal bị chặn vẫn
phải qua kiểm ký tự/ID trước khi lưu. Bằng chứng OCR và căn chỉnh chuỗi vẫn
không chứng nhận nghĩa của từ đúng hoặc bbox đúng; review ảnh vẫn cần thiết.

## Khôi phục toàn bài hai nguồn — 14/12/2026

Theo đề xuất dùng toàn văn của người dùng, thêm CLI
`python -m src.llm_correction.full_document`. Source transport chung ở
`d1a0ef9`, ghép nguồn thô ở `c465dcf`, runner/prompt ở `1db8369`.
Luồng cũ vẫn dùng word spans; luồng mới là khôi phục tự do và luôn cần review.

Một request chứa toàn bộ Markdown Hunyuan và SVTR thô, theo manifest. Có mốc
trang/vùng; thiếu SVTR được đánh dấu, không lấy correction trước làm nguồn.
Các dòng dấu `+`, công thức và câu nối qua trang đều có mặt trong context.
Prompt không ưu tiên nguồn cố định hoặc giới hạn candidate; cho phép nối/tách
từ, yêu cầu không sửa kiến thức hay tự thêm số theo kiến thức bên ngoài.

| Kiểm tra | Evidence |
| --- | --- |
| TDD | 5 tests transport và 14 tests sources/runner/CLI; test fail trước implementation |
| Focused regression | 68 tests full-document/provider/pipeline đạt |
| Boundary | Một request; response JSON strict, review page refs hợp lệ; truncated/duplicate JSON bị từ chối; reuse transport response cap/no redirect/no retry |
| Artifacts | Thư mục phải mới và được claim trước API; giữ nguồn/request; response lỗi không publish restoration/Markdown; input không bị mutate |
| Unicode/math/numbers | Cảnh báo so chuỗi chữ số và math spans; không giả lập bảo đảm word-span trên output tự do |
| Mutation | Đảo kiểm tham chiếu trang review khiến test page ngoài inventory fail; source khôi phục trước live/full suite |
| Full suite | **1.280 tests +65 subtests đạt (118.68s), 2 lỗi recovery OCR deadline** giống vấn đề timing đã ghi phía trên; một warning TestClient/httpx cũ |
| Checks khác | Canonical validator, compileall, CLI help và diff check đạt |

### Lượt DeepSeek thật và so ảnh

Chạy `deepseek-flash` với ba ảnh trong `bai-001-test-01`, toàn bộ context trong
một request. Hai nguồn gồm 2030 và 1903 ký tự có mốc. Artifact mới tại
`outputs/bai-001-test-01/full-document-01/`: `hunyuan.md`, `svtr.md`,
`request.json`, `restoration.json`, `document.md`. Có thêm `comparison.md` và
`comparison.json` đánh giá 14 đoạn được chọn; hashes ba ảnh khớp capture gốc.
Các output correction trước được giữ nguyên.

| Đọc từ ảnh | Bản có span gate | Bản toàn bài |
| --- | --- | --- |
| nhân tố quyết định | nhân tố quýt của chúng | nhân tố quyết định |
| Giải quyết đúng đắn | Giải cao quýt của chúng đều | Giải quyết đúng đắn |
| đề ra các đường lối | đề ra các đường lỗi | đề ra các đường lối |
| tập hợp | tập hộp | tập hợp |
| đòi tự do dân chủ | đời tự do dân chú | đòi tự do dân chủ |
| hình thức chủ yếu là bạo lực | hình thước elửu yếu là bao lê x | hình thức chủ yếu là bạo lực |

Nhận xét: context toàn bài khôi phục tốt hơn trên các đoạn đã đối chiếu, kể cả
ghép câu qua trang và dòng dấu `+`. Không báo phần trăm accuracy/CER/WER vì
chưa có bản chép chuẩn độc lập. Vẫn còn lỗi:

- Ảnh 1 có “tháng 8 năm 1945”; output là “tháng năm 1945”, không tự thêm số 8.
- Ảnh 2 có “ở cả nước”, “ít tốn máu”; output là “ở các nước”, “ít tổn máu”.
- Bỏ từ “về” trước “mối quan hệ” so với ảnh 1, dù câu vẫn đọc thuận.

Model trả 6 mục review, nhưng tự review không bao phủ mọi lỗi (ví dụ “ở các
nước” không được đánh dấu). `NUMBERS_CHANGED` là bỏ token `20` được OCR tách
riêng; `FORMULAS_CHANGED` là nhãn `$C2: $` thành `C2:`, không phải thay biểu
thức toán thật ở mẫu này. Cảnh báo literal cần người đọc phân loại khi so ảnh.
Markdown vẫn là draft cần review, không phải bản chép được xác nhận.

Review correctness/readability/architecture/security/performance: dùng lại
transport thay vì lặp HTTP; loader chia sẻ source đã validate/read một lần;
không thay endpoint hoặc lộ key; context/response có giới hạn và không cắt ngầm;
schema output tự do tách khỏi corrected schema cũ; toàn văn không bị diễn giải
thành chỉ dẫn. Không mở rộng sang sửa bbox hoặc OCR/GPU trong lượt này.

## Toàn bài trở thành mặc định — 14/12/2026

Theo lựa chọn của người dùng, CLI `src.llm_correction` và các run mới của
`src.exam_pipeline` mặc định khôi phục toàn bài. Source CLI/export `20dcef0`,
runner/resume `5af2fe4`. API Python `correct_exam`/`run_correction` trong
`pipeline.py` vẫn là API spans; toàn bài dùng `run_full_correction`.

CLI correction vẫn nhận `--input`/`--output`, xuất JSON toàn bài vào tên đã
chọn và nguồn/request vào `<stem>-context/`. Renderer chọn contract theo mode,
đọc được cả artifacts toàn bài mới, toàn bài cũ chưa có page_indices và schema
spans trước đó. Chế độ toàn bài luôn review_required/exit 2.

Runner lưu `correction.mode`, context attempt, sources/model/hashes trước paid
boundary. Resume giữ mode đã lưu; summary cũ thiếu mode dùng spans. Đổi mode
của run có sẵn bị từ chối trước API. Retry explicit ghi context attempt mới;
JSON đã publish được nhận lại sau interruption mà không gọi model thêm.
Resume toàn bài kiểm hash request, context so raw OCR, inventory/model/checks
và hash output. Saved system prompt không phải trùng prompt trong source mới.

| Kiểm tra | Evidence |
| --- | --- |
| Tests mới | 23 cases trong `test_full_document_default.py` và `test_exam_pipeline_full_default.py` |
| Focused | **114 tests đạt**: defaults CLI/Python runner, export cả hai format, offline/no HTTP import, interruption/adoption/retry, legacy resume, tampering, thiếu model metadata |
| Full suite | **1.303 tests +65 subtests đạt (117.19s), 2 lỗi recovery OCR deadline đã biết**; không bỏ test hoặc đổi timeout để báo xanh |
| Boundary | HTTP fake xác nhận một full-context request sau hai OCR requests, max_tokens 8192; CLI correction default cũng gửi toàn bộ context một lần |
| Legacy | Các test guard/fallback cũ chọn explicit spans; không xóa assertion, bỏ test hoặc nới invariant |
| Mutation | Đổi default run mới trở lại spans làm test full-context fail; khôi phục trước regression |
| Artifact thật | `corrected.json`, `corrected-svtr.json`, `corrected-aligned.json` và `full-document-01/restoration.json` đều render được; bản toàn bài khớp bytes Markdown đã lưu |
| Checks | CLI help, canonical validator, compileall và diff check đạt |

Không cần gọi thêm API thật để đổi mặc định: prompt/ngữ cảnh đã được kiểm thật
ở lượt S04 phía trên; lượt này kiểm wiring/defaults/resume bằng provider HTTP
giả và artifacts thật đã lưu. Review vẫn giữ giới hạn của khôi phục tự do,
không trình bày kiểm contract như bảo đảm số/công thức bất biến.
