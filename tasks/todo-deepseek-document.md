# Checklist: DeepSeek correction và document.md nhiều trang

Kế hoạch: [plan-deepseek-document.md](plan-deepseek-document.md).
Ngày: 13/12/2026. **D01–D06 hoàn thành; D07 offline đạt, smoke API/Colab thật pending.**
Kết quả thực tế được ghi trong các đoạn Evidence và
[deepseek_document_validation.md](../docs/deepseek_document_validation.md).

## D01 — Đọc một đề từ nhiều JSON notebook

**Mô tả:** Tạo loader manifest và schema output correction theo kế hoạch, validate
JSON Document Construct trước khi chuẩn hóa; sinh bản ghi chưa sửa từ đúng
`construct.selected_content`. Hoàn thành một đường đi offline từ nhiều input
đến dữ liệu chuẩn hóa, chưa gọi API.

**Acceptance criteria:**
- [x] Hai response có `page_index=1` và `line_id` giống nhau vẫn thành hai trang
  đúng thứ tự manifest; response nhiều trang chọn được trang theo ID.
- [x] Phát hiện thiếu/trùng trang, index không liên tiếp, đường dẫn thoát root,
  upstream incomplete/failed, JSON/ID/order không hợp lệ trước mọi API call;
  giữ warning upstream chưa verified và không sửa input.
- [x] Schema tối giản kiểm các trường và enum trong kế hoạch, empty string/page
  rỗng hợp lệ khi nguồn xác nhận; content/status có quy tắc nhất quán.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_llm_correction_inputs.py -q`.
- [x] `.venv/bin/python -m compileall -q src/llm_correction` và schema self-check
  trong focused tests; tests dùng fixtures sinh từ contract notebook hiện có.
- [x] Kiểm thủ công mapping hai JSON khác nhau, byte hash input giữ nguyên.

**Dependencies:** Không.
**Files likely touched (4):** `src/llm_correction/__init__.py`,
`src/llm_correction/inputs.py`, `schemas/corrected_document.schema.json`,
`tests/test_llm_correction_inputs.py`.
**Estimated scope:** M.

**Evidence D01:** 26 focused tests pass; compile và schema self-check đạt.

## D02 — Chỉ cho phép thay các span chữ đã mở

**Mô tả:** Xây scanner/ledger bảo vệ công thức, số và ký hiệu; tạo editable word
spans và dựng kết quả bằng edits hợp lệ. Chứng minh cơ chế giữ dữ liệu độc lập
DeepSeek trước khi tích hợp provider.

**Acceptance criteria:**
- [x] Inline/display math với cả bốn delimiter, công thức nhiều dòng, số nguyên,
  thập phân, phân số, mũ, mã/biến/đơn vị mơ hồ được giữ nguyên; formula-only không
  mở span chữ, delimiter lỗi giữ nguyên trang và cảnh báo.
- [x] Chỉ chấp nhận replacement là chữ/combining marks, không rỗng; giữ chính
  xác mọi span bất biến theo thứ tự/liên kết, dấu câu, whitespace và xuống dòng;
  ID lạ/trùng, xóa từ, chèn số/công thức/control chars khiến rollback batch.
- [x] Unicode NFC/NFD trong phần bất biến không bị normalize; input không mutate;
  không chấp nhận hoán đổi số/công thức dù tập hợp số vẫn giống nhau.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_llm_correction_protection.py -q`;
  viết test guard thất bại trước implementation.
- [x] `.venv/bin/python -m compileall -q src/llm_correction`.
- [x] Mutation có mục tiêu trên bản sao tạm: bỏ check ID hoặc mở số cho sửa phải
  bị test phát hiện; xem một mixed line trước/sau ở mức chuỗi Unicode.

**Dependencies:** D01.
**Files likely touched (2):** `src/llm_correction/protection.py`,
`tests/test_llm_correction_protection.py`.
**Estimated scope:** S.

### Checkpoint A — Contract và bảo vệ dữ liệu

- [x] D01–D02 đạt focused tests; mỗi trang/dòng input có mapping duy nhất.
- [x] Guard bảo vệ vùng bất biến bằng reconstruction, không chỉ prompt/so số.
- [x] Review contract, giới hạn từ đơn, toán không delimiter và cách nhóm đề với
  người dùng trước khi chốt thiết kế triển khai; chưa cần API key để kiểm chứng.

**Evidence D02 / A:** 68 tests D01–D02 pass; hai mutation mở protected words/cho ID trùng đều bị test bắt. Người dùng đã yêu cầu thực hiện kế hoạch.

## D03 — Sửa một batch qua DeepSeek API

**Mô tả:** Client HTTP nhỏ với transport injection và prompt chỉ sửa chính tả;
nhận dữ liệu đã bảo vệ, trả edits đã qua validation để dựng nội dung.

**Acceptance criteria:**
- [x] Request dùng env key/model, HTTPS endpoint cố định, JSON mode, prompt có ví
  dụ edits, connect/read timeout và giới hạn tokens; không gửi ảnh, nhận lệnh
  từ nội dung OCR, tự chọn provider/model khác hoặc log secrets/nội dung đề.
- [x] Fake transport chứng minh nhận correction hợp lệ; từ chối response sai
  envelope, blank, cắt dở/non-stop, duplicate JSON keys, extra fields, ID sai và
  replacement phá guard; JSON mode không được coi là schema validation.
- [x] Phân loại 401/403, 429, 5xx, timeout/network lỗi; không retry ngầm. Prompt
  cấm đổi nghĩa, ngữ pháp, số viết bằng chữ, giải đề hoặc viết lại câu.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_deepseek_correction_client.py -q`;
  fake transport kiểm cả request body lẫn cách xử lý response/lỗi.
- [x] `.venv/bin/python -m compileall -q src/llm_correction`.
- [x] Đối chiếu request/finish_reason với tài liệu DeepSeek dẫn trong plan;
  test chặn network thật và bắt log để xác nhận không lộ key/đề.

**Dependencies:** D02.
**Files likely touched (4):** `src/llm_correction/client.py`,
`src/llm_correction/prompts.py`, `tests/test_deepseek_correction_client.py`,
`.env.example` (chỉ thêm placeholders DeepSeek, không đọc/commit `.env`).
**Estimated scope:** M.

**Evidence D03:** 101 focused tests D01–D03 pass; fake HTTP kiểm JSON mode/headers/timeouts, blank/truncated/malformed responses, auth/rate/network errors và giới hạn response.

## D04 — Chạy cả đề và xuất corrected.json

**Mô tả:** Ghép loader, ledger và client thành Python API/CLI; batch theo giới
hạn, rollback an toàn và ghi JSON đầy đủ cho toàn đề.

**Acceptance criteria:**
- [x] `.venv/bin/python -m src.llm_correction --input exam-input.json --output
  outputs/de-001/corrected.json` xử lý đúng nhiều ảnh và mixed lines, giữ source
  refs/IDs/order; formula-only/empty không gọi API; không cắt giữa từ/công thức.
- [x] Batch sai hoặc API lỗi giữ originals và warning; batch tốt còn được giữ.
  401/403 ngăn request tiếp; thiếu key/config lỗi được phát hiện trước chạy.
  Mọi dòng vẫn có đúng một record, status/root warning nhất quán.
- [x] Ghi UTF-8 atomic không ghi đè mặc định; input/config/I/O lỗi không để file
  đích nửa chừng; exit 0/2/1 đúng plan và caller nhận được report rõ ràng.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_llm_correction_pipeline.py -q`;
  dùng fake client, có lỗi một batch và 401 sau batch đầu.
- [x] `.venv/bin/python -m src.llm_correction --help` và
  `.venv/bin/python -m compileall -q src/llm_correction`.
- [x] CLI subprocess với fake HTTP transport qua test harness: kiểm JSON output,
  exit code, giới hạn batch, input hashes, no-overwrite và lỗi ghi file.

**Dependencies:** D03.
**Files likely touched (4):** `src/llm_correction/pipeline.py`,
`src/llm_correction/__main__.py`, `src/llm_correction/__init__.py`,
`tests/test_llm_correction_pipeline.py`.
**Estimated scope:** M.

### Checkpoint B — JSON correction dùng được

- [x] D03–D04 và D01–D02 focused tests cùng đạt, không phụ thuộc API/GPU thật.
- [x] Hai ảnh một đề tạo một JSON; mọi công thức/số đối chiếu với originals;
  lỗi API/edits sai không làm mất dòng hoặc biến fallback thành corrected.
- [x] Review output mẫu và warnings; phân biệt correction thành công với OCR
  verified, không tuyên bố mock chứng minh chất lượng sửa chữ.

**Evidence D04 / B:** 112 focused tests pass; CLI subprocess fake HTTP xuất JSON thật/exit 2, rollback/no-overwrite/lỗi atomic publish/auth abort được kiểm.

## D05 — Xuất một document.md cho cả đề

**Mô tả:** Tạo renderer offline đọc correction schema, validate và ghép nội dung
các trang thành Markdown. Tách renderer khỏi contract Construct legacy.

**Acceptance criteria:**
- [x] Python API/CLI xuất đúng một `document.md` cho đề hai hoặc nhiều trang,
  sort theo page_index/reading_order; một newline giữa dòng, hai giữa trang;
  không lặp số câu hoặc tự viết lại câu nối qua ranh giới trang.
- [x] Công thức, số, Unicode, newline nội tại, nội dung lặp có chủ ý và fallback
  giữ nguyên; không rò mask IDs/warnings/metadata, không gọi API/import model
  hoặc mở crop. Input thiếu/trùng thứ tự và status/content sai bị từ chối.
- [x] Ghi atomic/no-overwrite; JSON input không thay đổi; exit 0/2/1 theo plan,
  content source lấy từ `content` đã validate, không tự sửa JSON nguồn.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_document_export.py -q`;
  golden bytes cho hai trang có câu nối, formula và dòng fallback.
- [x] `.venv/bin/python -m src.document_export --help` và
  `.venv/bin/python -m compileall -q src/document_export`.
- [x] Chạy subprocess chặn network/model imports; đọc Markdown và so chuỗi
  LaTeX/số với originals, xác nhận chỉ có một file Markdown cho cả manifest.

**Dependencies:** D04.
**Files likely touched (5):** `src/document_export/__init__.py`,
`src/document_export/renderer.py`, `src/document_export/__main__.py`,
`src/llm_correction/inputs.py` (expose validator output dùng chung),
`tests/test_document_export.py`.
**Estimated scope:** M.

**Evidence D05:** 277 tests + 7 subtests (correction/export + Construct/metadata regression) pass. Renderer subprocess chặn requests/model/network vẫn xuất đúng Markdown. D05 dùng thêm helper atomic bytes tách từ writer JSON hiện có để tránh lặp logic; tests cleanup/no-overwrite được giữ.

## D06 — Lưu JSON nhiều ảnh từ notebook và hướng dẫn sử dụng

**Mô tả:** Bổ sung cell tùy chọn điều phối lưu nguyên response từng ảnh, tạo
manifest theo thứ tự người dùng chọn; mọi logic correction/render vẫn ở source.
Cung cấp ví dụ manifest và hướng dẫn local, không nhúng API key DeepSeek.

**Acceptance criteria:**
- [x] Hai notebook có đường đi tùy chọn cho nhiều ảnh cùng đề, lưu response JSON
  sau HTTP/schema checks và manifest có thứ tự rõ ràng, không đoán từ thứ tự
  dictionary upload/tên file; request thất bại không được bỏ qua như đề đã đủ.
- [x] Có hướng dẫn chọn thứ tự ảnh, tải JSON/manifest về cùng cấu trúc thư mục,
  gọi hai CLI, hiểu warnings/fallback/exit codes và giới hạn ảnh chồng lấn,
  bảng/hình, toán không delimiter, từ dính và API key/model/timeout.
- [x] Notebook chỉ điều phối I/O/request/module, không chép prompt/guard/render;
  không có secrets/output được commit, không thay baseline inference hiện có.

**Verification:**
- [x] `.venv/bin/python -m pytest tests/test_ocr_deployment.py
  tests/test_correction_notebooks.py -q` (viết trên một dòng khi chạy).
- [x] Parse/compile cells theo convention notebook tests hiện có; kiểm outputs
  rỗng, secrets không hardcode; ví dụ manifest validate được trên fixture tạm.
- [x] Chạy lại luồng download/relative paths offline bằng fixture; Colab thật
  chưa có runtime thì ghi pending riêng, không nhận static checks là smoke thật.

**Dependencies:** D05.
**Files likely touched (5):** `notebooks/deploy_ocr_colab.ipynb`,
`notebooks/deploy_ocr_colab_svtr_gpu.ipynb`, `examples/exam_correction_input.json`,
`docs/deepseek_document.md`, `tests/test_correction_notebooks.py`.
Notebook `deploy_ocr_colab.ipynb` đã có thay đổi người dùng trước phiên này;
đọc diff trước khi sửa, bảo toàn thay đổi đó và chỉ commit phần được giao.
**Estimated scope:** M.

### Checkpoint C — Luồng sử dụng đầy đủ

- [x] JSON notebook của ít nhất hai ảnh → manifest → corrected.json → một
  document.md; không cần artifact ảnh gốc còn tồn tại.
- [x] Toàn bộ focused tests D01–D06 đạt; tài liệu khớp CLI/schema thực tế.
- [x] Review ví dụ JSON/Markdown và cách khai báo thứ tự ảnh; không cần thay
  API OCR một ảnh/request hoặc thêm scheduler/server mới.

**Evidence D06 / C:** capture/deployment/export focused tests 35/35 pass. Chia thành commit ví dụ runnable (5 file) và capture/notebooks/docs (5 file); helper source mới tránh chép logic vào notebook. ZIP/manifest được chạy với fake Colab + HTTP, syntax/no-output đạt. Colab thật pending.

## D07 — Regression, review và evidence

**Mô tả:** Chạy checks cuối, đối chiếu phạm vi và ghi evidence; khi có key và mẫu
phù hợp thì chạy smoke DeepSeek thật để đánh giá edits ngoài khả năng guard.

**Acceptance criteria:**
- [x] Full tests, canonical contract, diff checks đạt; input/source originals
  không đổi, schema/test không bị làm yếu, không thêm weights/secrets, không
  đụng inference/GPU worker hoặc commit thay đổi ngoài scope.
- [ ] Smoke thật nếu đủ điều kiện ghi model/config, lỗi và so từng sửa chữ,
  công thức/số cùng Markdown nhiều trang; không có key/runtime thì giữ mục
  tương ứng pending và không tuyên bố chất lượng correction đã xác minh.
- [x] Báo rõ files, lệnh/evidence, giới hạn và task còn pending; người dùng có
  thể review cặp JSON/Markdown; không push/merge hoặc tự xuất bản đề.

**Verification:**
- [x] `OMP_NUM_THREADS=1 .venv/bin/python -m pytest tests/ -q`.
- [x] `.venv/bin/python -m src.contracts examples/pipeline_scenarios.json`;
  `git diff --check`; review diff và JSON notebook output trước khi commit.
- [ ] Luồng hai CLI trên fixture nhiều trang, sau đó smoke API thật riêng nếu
  đủ điều kiện; kiểm guards tự động và đọc mọi từ model thay đổi.

**Dependencies:** D06.
**Files likely touched (3 + checklist):** `docs/deepseek_document_validation.md`,
`README.md`, `docs/architecture.md`, file checklist này (chỉ cập nhật evidence).
**Estimated scope:** M.

### Checkpoint cuối

- [x] Mọi tiêu chí V1 có evidence; một đề nhiều ảnh chỉ xuất một document.md.
- [x] Các vùng công thức/số/ký hiệu được giữ nguyên bằng cơ chế code đã test.
- [x] Người dùng đã review kế hoạch chi tiết trước khi triển khai; việc chọn
  nơi lưu plan không tự đánh dấu mục này đã xong.
- [x] Chất lượng DeepSeek thật và Colab smoke có trạng thái riêng, không gộp
  với test mock/offline; thiếu evidence thì vẫn ghi pending.

**Evidence D07:** full suite **932 tests + 64 subtests pass (56.60s)**, 1 warning TestClient/httpx có sẵn. Canonical validator, compile/notebook checks, CLI demo và diff checks đạt. 3 mutation cuối đều bị bắt (formula label, finish_reason, renderer validation); hai mutation D02 cũng bị bắt. Hai CLI offline/exit 0/2/1 được kiểm bằng fake HTTP; DeepSeek thật chưa chạy vì không có key trong environment, Colab thật chưa có runtime. Chi tiết và các bước còn pending ở validation report.

## S01 — SVTR là nguồn tham khảo ưu tiên theo độ dài — 14/12/2026

**Mô tả:** Thêm hai nguồn OCR vào request DeepSeek. Tỷ lệ ngắn/dài ≥80% sau
NFC/bỏ whitespace thì ưu tiên SVTR, còn lại ưu tiên Hunyuan; đây là chỉ dẫn
sửa từ, không ghi đè nguyên dòng hoặc mở thêm quyền sửa số/công thức.

**Tiêu chí nghiệm thu:**
- [x] Loader đọc source một lần, ghép evidence theo page_index toàn đề + line_id;
  chỉ text/mixed có SVTR ok/nonempty mới nhận context, thiếu SVTR tương thích cũ.
- [x] Request/prompt chứa hai nguồn, ratio và preferred_source; context tính vào
  batch limit. Output schema/original/input/guard không đổi, resume và renderer cũ đạt tests.
- [x] Boundary/Unicode/missing/failure/crop ngắn/repeated IDs/math/batch tests,
  mutation guard, full regression và contract/diff checks đạt.

**Kiểm chứng:** `tests/test_llm_correction_sources.py` (22 cases); focused 97/84
tests gồm modules liên quan; full suite **1.240 tests +65 subtests pass (72.92s)**.
Audit offline JSON thật xác nhận ảnh 1 giữ ưu tiên Hunyuan và “cơm áo” ưu tiên
SVTR. Chưa chạy API thật với policy mới, output cũ không bị sửa.
**Phụ thuộc:** D01–D05. **Cỡ:** M, 5 file source/tests.
**File:** `src/llm_correction/{sources,inputs,pipeline,prompts}.py`,
`tests/test_llm_correction_sources.py`. Commit source: `811c569`.

### S02 — Hướng dẫn dùng policy và kiểm chứng thật

- [x] README, hướng dẫn correction/runner và evidence mô tả ngưỡng, giới hạn
  và cách chạy lại correction từ manifest cũ vào file mới, không OCR lại.
- [x] Có kết quả hai nguồn `corrected-svtr.json` do người dùng chạy, đã đối chiếu
  với kết quả cũ và ảnh; ghi nhận cả cải thiện lẫn sửa sai. Điều này chưa kiểm
  prompt căn chỉnh/bộ lọc của S03 bên dưới;
  không coi length preference hoặc test fake là accuracy improvement.

**Cỡ:** M, 5 file docs/checklist. Evidence tại
`docs/deepseek_document_validation.md`, section bổ sung ngày 14/12.

## S03 — Căn chỉnh candidate theo từ và chặn edit thiếu bằng chứng

**Mô tả:** Triển khai hai bước ưu tiên theo yêu cầu: candidate gắn đúng span,
và lọc từng edit bằng bằng chứng hai nguồn. Không thay logic bbox hoặc guard
dấu `+`; ảnh đầu vào sạch hơn vẫn cần kiểm thử OCR riêng.

- [x] Token alignment chỉ nhận cặp có trong mọi đường ghép tối ưu; không ép từ
  lặp, crop lệch độ dài hoặc nguồn vượt 256 token.
- [x] Prompt nhận candidate từng span. Policy dùng bản snapshot độc lập với
  payload gửi client; dòng thiếu SVTR giữ correction một nguồn hiện có.
- [x] Chặn từng edit thiếu bằng chứng, giữ edit tốt cùng batch; JSON có
  `rejected_edits` và warning theo dòng, renderer không xuất đề xuất bị chặn.
- [x] Validate metadata review và giữ guard số/công thức/schema/batch hiện có.
- [x] Tests viết trước fix, mutation đảo điều kiện bằng chứng bị bắt; replay
  offline 40 đề xuất cũ giữ 24, chặn 16, gồm các sửa thoái lui đã nêu.
- [x] Chạy DeepSeek thật với prompt/candidate mới và so ảnh: nhận 31 edits,
  chặn 10; vẫn chép lỗi SVTR và chặn sửa đúng, nên thử tiếp luồng S04 toàn bài.

**Kiểm chứng:** 45 tests nguồn/alignment/evidence mới và liên quan đạt; toàn bộ
nhóm correction/provider/export đạt. Full suite cuối: 1.262 tests +65 subtests
đạt (106.85s), 1 test recovery OCR lỗi deadline; checkout commit cũ cũng tái hiện recovery
timeout. Không đổi timeout hoặc bỏ test để báo suite xanh. Chi tiết trong
validation report. Replay là dữ liệu kiểm bộ lọc, không phải inference mới.
**Source:** `b4ad117`.

## S04 — Khôi phục toàn bài bằng hai Markdown OCR thô

**Mô tả:** Thêm chế độ riêng gửi toàn bộ hai bản OCR trong một request, cho
phép sửa theo ngữ cảnh qua dòng/trang và nối/tách từ, không giới hạn candidate.

- [x] Nguồn Hunyuan/SVTR lấy từ OCR JSON thô, theo inventory toàn đề; không lấy
  Markdown đã correction làm nguồn. Bao gồm dòng bị guard cũ bỏ qua.
- [x] Dùng lại HTTP client bounded JSON, không thêm retry hoặc endpoint.
- [x] CLI xuất thư mục mới với nguồn, request, restoration/review và Markdown;
  lỗi model/schema không xuất bản chép cuối, không ghi đè hoặc sửa input.
- [x] Phát hiện khác chuỗi chữ số/math; cảnh báo để review, không nhận là bảo
  đảm immutable spans. Root luôn review_required, output contract riêng.
- [x] 19 tests mới, 68 focused tests đạt; mutation tham chiếu review bị bắt.
- [x] Chạy API thật, đối chiếu 14 đoạn chọn từ ảnh và lưu report; khôi phục tốt
  hơn trên mẫu này, vẫn có thiếu số/sai từ và bỏ từ cần review.
- [x] Hướng dẫn CLI, giới hạn, artifacts và evidence cập nhật.

**Kiểm chứng:** full suite 1.280 tests +65 subtests đạt, còn 2 lỗi timeout OCR
recovery đã biết; không thay timeout/bỏ test. Source `1db8369`, chi tiết ở
`docs/deepseek_document_validation.md`. Artifact thật:
`outputs/bai-001-test-01/full-document-01/`.

## S05 — Đặt toàn bài làm mặc định

- [x] CLI correction mặc định full-document, giữ `--input`/`--output`; spans
  chọn bằng `--mode spans`, batch flags không bị bỏ qua ngầm ở mode toàn bài.
- [x] Renderer nhận cả JSON toàn bài và schema spans, không kéo HTTP/model vào
  export offline; artifact toàn bài cũ vẫn đọc được.
- [x] Run mới mặc định toàn bài, lưu mode trong summary và raw context theo
  attempt; `--correction-mode spans` chọn cách cũ.
- [x] Resume giữ mode cũ, summary thiếu mode dùng spans; đổi mode run có sẵn bị
  từ chối trước API. Retry explicit tạo context mới; JSON đã publish được adopt.
- [x] Kiểm request/source/model/checks/hash trước resume; thiếu metadata cũng
  bị từ chối hợp lệ, không phát sinh gọi API.
- [x] 23 cases mới, 114 focused tests đạt; mutation default bị bắt, kiểm cả
  artifact thật và HTTP fake. Tài liệu/defaults/cách quay lại spans cập nhật.

**Source:** `20dcef0`, `5af2fe4`. Evidence và full regression ở
`docs/deepseek_document_validation.md`, mục mặc định toàn bài.
**Full suite cuối:** 1.303 tests +65 subtests đạt, còn 2 lỗi timeout recovery
đã biết; focused 114 tests đạt. Không gọi API có phí thêm trong lượt đổi default.
