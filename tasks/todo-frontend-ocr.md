# Checklist nối frontend với OCR

Kế hoạch: [plan-frontend-ocr.md](plan-frontend-ocr.md). Ngày: 14/12/2026.
Trạng thái 14/12: 12 task demo đã triển khai và kiểm tự động local; F12 đã có HTTP E2E/runbook, còn live Colab và browser UI pending. 5 task mở rộng chưa làm.
Các file `src/pages/*`, `src/api/*`, `src/context/*` bên dưới thuộc worktree
frontend; `src/web_api/*` và tests Python thuộc worktree pipeline.
Mỗi task tối đa khoảng 5 file source/test; đường dẫn mới là dự kiến.
Cập nhật sau review: giữ **18 task**, gồm **13 task demo** và **5 task mở rộng**.
Task mở rộng: **F02a, F08, F10b, F10c, F11**; giữ checkbox chưa làm, không xóa.
Thứ tự demo: F01/F02 → F03/F04 → F05/F06 → F07/F08a → F09/F09a/F10 → F10a/F12.
F12 không phụ thuộc task mở rộng. Engine RAG/chấm điểm chưa thuộc đợt này.
Giới hạn demo theo yêu cầu mới: một bài làm ứng với một câu hỏi được chọn;
F10a chỉ là dropdown, không vẽ vùng trên ảnh hoặc chọn các đoạn văn bản.

## F01 — Khôi phục build baseline frontend

**Phạm vi:** Demo.

**Mô tả:** Chuẩn bị worktree riêng từ `origin/frontend@f26d22f`, loại import
thừa đang chặn build/lint. Giữ strict TypeScript và quy tắc lint hiện hành.

**Tiêu chí nghiệm thu:**
- [x] `npm run build` hết 4 lỗi TS6133 đã xác định; không suppress/lowering checks.
- [x] `npm run lint` hết error; warning Fast Refresh cũ được ghi rõ.
- [x] Working tree pipeline và thay đổi có sẵn không bị sửa/checkout đè.

**Kiểm chứng:** `npm ci --ignore-scripts --no-audit --no-fund`,
`npm run build`, `npm run lint`, so `git status --short` trước/sau.
**Phụ thuộc:** Không. **Cỡ:** M, 4 file.
**File dự kiến:** `src/api/examApi.ts`, `src/pages/ExamAndBatchPage.tsx`,
`src/pages/OcrReviewPage.tsx`, `src/pages/GradingReviewPage.tsx`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F02 — Chốt DTO và contract API

**Phạm vi:** Demo.

**Mô tả:** Viết schema API demo và mapping từ Document Construct sang view model;
chốt identity, confidence, state, review toàn bài, snapshot/hash và chọn câu hỏi.

**Tiêu chí nghiệm thu:**
- [x] Endpoint demo có request/response/error schema, pagination, idempotency
  và revision semantics; snapshot/whole-document question mapping đủ dùng,
  không phải chờ schema RAG đầy đủ ở F02a.
- [x] Fixture nhiều ảnh có source IDs trùng, text/formula/mixed, SVTR null/lỗi và
  polygon chứng minh không mất prediction hoặc tạo confidence giả.
- [x] Contract phân biệt raw OCR với `mode=full_document`, định nghĩa webRunId
  và captureRunId riêng; không tạo bbox Markdown hoặc URL từ crop path ephemeral.

**Kiểm chứng:** Schema/API và composite identity qua capture offline; demo không vẽ overlay nên geometry không phải gate;
`python -m pytest tests/test_web_ocr_jobs.py tests/test_web_documents.py -q`; review OpenAPI/schema snapshot.
**Phụ thuộc:** Không. **Cỡ:** M, 5 file.
**File dự kiến:** `docs/frontend_ocr_api.md`, `schemas/frontend_api.schema.json`,
`src/web_api/dto.py`, `src/web_api/mapping.py`, `tests/test_web_mapping.py`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F02a — Chốt domain và contract đầu vào RAG

**Phạm vi:** Mở rộng; không chặn bàn giao demo.

**Mô tả:** Định nghĩa snapshot văn bản đã duyệt, câu hỏi/rubric có version,
AnswerUnit và tài liệu tham chiếu có version; khóa ranh giới retrieval/grading.

**Tiêu chí nghiệm thu:**

- [ ] Có schema Exam/Question/RubricRevision, ApprovedDocumentSnapshot,
  AnswerUnit, KnowledgeSource/SourceVersion/KnowledgeSnapshot và API tương ứng;
  source roles/scope rõ, không phụ thuộc `questions[0]` hoặc tên PDF.
- [ ] Contract RetrievalRun/GradingRun có pinned inputs/fingerprint, tách
  answerEvidence với knowledgeCitations, missing/conflicting evidence và OUTDATED;
  chưa viết stub chạy RAG hoặc giả lập điểm thành công.
- [ ] Fixture hai câu, hai source versions và hai loại document snapshot kiểm
  được citation locator/hash, gán whole_document cho một câu và invalidation;
  không yêu cầu range selector hoặc tọa độ vùng câu hỏi.

**Kiểm chứng:** `python -m pytest tests/test_web_domain.py -q`; validate schema
với source thiếu, source sai exam scope, ID/hash sai và full-document thiếu bbox.
**Phụ thuộc:** F02. **Cỡ:** M, 4 file.
**File dự kiến:** `schemas/rag_handoff.schema.json`, `docs/rag_interfaces.md`,
`src/web_api/domain.py`, `tests/test_web_domain.py`.

### Checkpoint A — Baseline và contract

- [ ] F01/F02 đạt; schema demo có fixture và build không lỗi.
- [ ] Review tách phần chuẩn bị RAG thuộc đợt này với engine truy xuất/chấm đợt sau.

## F03 — Lưu một submission nhiều ảnh qua API local

**Phạm vi:** Demo.

**Mô tả:** Tạo app local độc lập Colab; upload bytes và metadata vào storage
riêng, cấp IDs và đọc lại submission/ảnh/danh sách sau restart.

**Tiêu chí nghiệm thu:**
- [x] POST upload trả 201; GET detail/list/image vẫn đúng sau restart; list có
  pagination và ID không tồn tại trả 404; seed một kỳ thi có ít nhất hai câu,
  question IDs/rubric revision ổn định, không kèm điểm giả.
- [x] Validate PNG/JPEG đúng bytes/type, ≤15 MiB và ≤20 triệu pixel mỗi ảnh;
  tổng multipart có giới hạn được công bố, write atomic, basenames ổn định và
  duy nhất do server cấp; tên file gốc chỉ là metadata, thứ tự ảnh giữ nguyên.
- [x] SQLite claim idempotency atomically: cùng key/body trả submission cũ,
  khác body trả 422; lỗi giữa upload không tạo submission hoàn chỉnh giả.

**Kiểm chứng:** `python -m pytest tests/test_web_submissions.py -q` gồm upload,
trùng tên ảnh, MIME giả, giới hạn body/pixels, path traversal và restart.
**Phụ thuộc:** F02. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/app.py`, `src/web_api/store.py`,
`src/web_api/submissions.py`, `src/web_api/config.py`, `tests/test_web_submissions.py`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F04 — Upload và danh sách bài dùng backend thật

**Phạm vi:** Demo.

**Mô tả:** Đổi màn hình upload và danh sách sang API local. Browser giữ File
theo từng trang trước upload, thứ tự rõ ràng; backend trả IDs và URL ảnh bền vững.

**Tiêu chí nghiệm thu:**
- [x] Tải nhiều ảnh, sắp thứ tự, POST multipart và chuyển sang đúng submission;
  refresh trang `/` hoặc detail không mất dữ liệu, không sinh OCR/điểm mẫu.
- [x] Mọi fetch xử lý non-2xx; có loading/empty/error; base URL lấy từ cấu hình
  public không chứa secret, Vite proxy cùng origin; dọn blob URLs khi bỏ preview.
- [x] Crop/rotate chưa hỗ trợ được khóa ở mốc này; nút mở grading/batch/RAG
  trên danh sách được khóa và giải thích, không chạy mock như dữ liệu thật.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser upload 2 ảnh và reload,
ngắt local API thấy lỗi đúng; kiểm network gửi image bytes và không có API key.
**Phụ thuộc:** F01, F03. **Cỡ:** M, 5 file.
**File dự kiến:** `src/api/examApi.ts`, `src/context/ExamContext.tsx`,
`src/pages/ImagePrepPage.tsx`, `src/pages/ExamAndBatchPage.tsx`, `vite.config.ts`.

### Checkpoint B — Dữ liệu thật qua UI

- [ ] F03–F04 đạt; metadata, ảnh và thứ tự còn nguyên sau refresh/restart.
- [ ] UI không dùng fallback mock hoặc tuyên bố chạy OCR ngay sau upload.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F05 — Khởi chạy OCR có progress bền vững

**Phạm vi:** Demo.

**Mô tả:** Backend nhận lệnh chạy nền, snapshot input và gọi capture hiện có;
GET progress đọc từ capture inventory, giữ nguyên bytes/hash response từng ảnh.

**Tiêu chí nghiệm thu:**
- [x] POST trả 202 sớm với poll URL; một active OCR run, duplicate intent trả
  resource cũ; run khác khi busy trả 409, polling không tạo job mới;
  job có type/status/errorCode; runId và intent fingerprint trong SQLite giữ
  danh tính công việc, chưa thêm generic scheduler chỉ để chuẩn bị RAG.
- [x] Dùng `capture_local`/capture hiện có, truyền config/keys server-side;
  mỗi ảnh succeeded được lưu trước ảnh tiếp theo, model fingerprint/locks giữ nguyên;
  chỉ tạo run root, để capture tự tạo `capture/`, map webRunId/captureRunId riêng.
- [x] Partial/blocked/unknown và lỗi từng ảnh hiển thị trung thực, không xuất
  complete manifest/restoration nếu thiếu ảnh; local job không block event loop.

**Kiểm chứng:** `python -m pytest tests/test_web_ocr_jobs.py -q` với fake HTTP:
POST nhanh, 2 ảnh success, ảnh giữa lỗi, double start và polling khi đang chạy.
**Phụ thuộc:** F03. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/app.py`, `src/web_api/jobs.py`,
`src/web_api/ocr.py`, `src/web_api/store.py`, `tests/test_web_ocr_jobs.py`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F06 — Hiển thị và đối chiếu OCR thật

**Phạm vi:** Demo.

**Mô tả:** Nối `/ocr/:submissionId` tới nút chạy OCR và progress/DTO, chuyển
trang bằng stable identity, xem ảnh/hai prediction; demo không sửa/duyệt từng dòng.

**Tiêu chí nghiệm thu:**
- [x] Sau upload có nút “Chạy OCR” gửi POST một intent, nhận runId rồi chỉ GET
  polling; refresh không POST lại. Loading/running/partial/failed/404 đúng;
  bỏ ID hardcode/fallback bài đầu và guard grading chưa có engine.
- [x] Nếu hiển thị bbox thì đúng frame/EXIF, không nhầm kiểu tọa độ; thiếu
  mapping thì xem ảnh + text, không vẽ overlay sai. Không thêm vẽ vùng câu hỏi.
- [x] Thấy Hunyuan, SVTR, classification và confidence nullable/skip reason;
  filter phân biệt confidence thấp, không có confidence và cần review.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser fixture 2 ảnh có ID
nguồn trùng, formula/mixed và SVTR lỗi; kiểm ảnh + text/keyboard/route 404 (pending browser).
**Phụ thuộc:** F04, F05. **Cỡ:** M, 5 file.
**File dự kiến:** `src/pages/OcrReviewPage.tsx`, `src/types/exam.ts`,
`src/context/ExamContext.tsx`, `src/App.tsx`, `src/api/examApi.ts`.

### Checkpoint C — OCR có thể quan sát trên web

- [ ] F05–F06 đạt; progress và predictions thật đi qua local API.
- [ ] Có evidence ảnh + text đúng, số trang và source IDs không bị lẫn; demo không vẽ overlay.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F07 — Tiếp tục OCR sau lỗi hoặc restart

**Phạm vi:** Demo.

**Mô tả:** Nối resume/retry vào UI, reconcile job bị ngắt với capture đã lưu;
phân biệt chưa gửi, lỗi xác định và kết quả chưa biết.

**Tiêu chí nghiệm thu:**
- [x] Restart/refresh giữ ảnh và JSON succeeded, resume không POST lại ảnh
  thành công; inventory/hash/model-config sai bị từ chối và đề nghị run mới.
- [x] Unknown không tự retry; user chọn retry mới gửi sau idle check; 429/503
  và deadline tuân theo capture hiện có, không che bằng retry vô hạn ở frontend.
- [x] Global job claim không bị kẹt sau restart; không thu hồi claim khi worker
  còn chạy; job cũ được đối chiếu trước khi dispatch thêm.

**Kiểm chứng:** `python -m pytest tests/test_web_recovery.py -q`; browser ngắt API
giữa 3 trang rồi restart/resume; fake HTTP đếm số POST mỗi ảnh, kiểm model change.
**Phụ thuộc:** F05, F06. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/jobs.py`, `src/web_api/ocr.py`,
`src/api/examApi.ts`, `src/pages/OcrReviewPage.tsx`, `tests/test_web_recovery.py`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F08 — Lưu duyệt dòng và xuất bản ghép đã duyệt

**Phạm vi:** Mở rộng; không chặn bàn giao demo.

**Mô tả:** Lưu sửa tay như overlay/version riêng với source line IDs và hashes;
đọc lại qua API, export snapshot các dòng theo thứ tự trang/reading order.

**Tiêu chí nghiệm thu:**
- [ ] Lưu trang với revision; stale revision trả 409; chuyển trang/refresh không
  mất draft đã lưu; unsaved edits được bảo vệ, JSON OCR gốc không đổi byte/hash.
- [ ] Chỉ `OCR_APPROVED` khi mọi trang đủ và approved cùng run; không đặt
  `GRADED` hoặc gọi grading; draft mới chưa được duyệt, export/approval lịch sử
  vẫn bất biến và có `hasUnpublishedChanges` để tránh hiểu nhầm.
- [ ] Export ghi sourceKind/revision/hash và đúng UTF-8/LaTeX của snapshot;
  download cũ bất biến, chưa duyệt có nhãn draft rõ ràng.

**Kiểm chứng:** `python -m pytest tests/test_web_review.py -q`; browser sửa
2 trang, mở 2 tab gây stale write, tải MD và kiểm hash/raw không đổi.
**Phụ thuộc:** F06, F08a. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/reviews.py`, `src/web_api/app.py`,
`src/context/ExamContext.tsx`, `src/pages/OcrReviewPage.tsx`, `tests/test_web_review.py`.

## F08a — Publish snapshot văn bản đã duyệt

**Phạm vi:** Demo.

**Mô tả:** Chuẩn bị service lưu ApprovedDocumentSnapshot từ bản toàn bài đã duyệt,
để F10 gọi và downstream đọc bằng ID/hash, không phụ thuộc đường dẫn outputs.

**Tiêu chí nghiệm thu:**

- [x] Publish chỉ từ review approved có source hash hợp lệ, lưu canonical UTF-8
  bytes/hash/provenance và approval; idempotent, không ghi đè snapshot cũ.
- [x] Demo reviewed-restoration giữ refs về run/restoration/ảnh và source hash,
  không tạo bbox giả; reviewed-lines chỉ thêm khi thực hiện F08 mở rộng.
- [x] GET/download offline đúng bytes; current pointer đổi rõ ràng khi chọn
  snapshot mới, không đổi vì có draft/candidate mới; dùng chung adapter cho F10.

**Kiểm chứng:** `python -m pytest tests/test_web_documents.py -q`:
reviewed-restoration, tampered hash, stale review, duplicate publish, reload và đổi
current pointer vẫn đọc được snapshot cũ.
**Phụ thuộc:** F03. **Cỡ:** M, 4 file.
**File dự kiến:** `src/web_api/documents.py`, `src/web_api/app.py`,
`src/web_api/reviews.py`, `tests/test_web_documents.py`.

### Checkpoint D — Phục hồi và người duyệt

- [ ] F07/F08a đạt; retry không lặp ảnh thành công hoặc ghi đè raw.
- [ ] Publisher chỉ nhận approved review, snapshot đọc lại đúng ID/hash;
  UI duyệt toàn bài được nối ở F10, không phải chờ F08.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F09 — Khôi phục toàn bài từ backend local

**Phạm vi:** Demo.

**Mô tả:** Thêm job restoration gọi `run_full_correction` và export hiện có,
không tự chạy ngay sau OCR hoặc sau thao tác GET.

**Tiêu chí nghiệm thu:**
- [x] Chỉ nhận run có complete inventory và source hashes đúng; dùng cả hai
  nguồn thô, giữ context/attempt và artifact `mode=full_document` nguyên bản;
  mỗi attempt có context/output path mới, không precreate context_dir trước module.
- [x] Có job/status/idempotency, không dispatch trùng khi click/reload;
  ngắt provider là unknown/failed, retryInterrupted explicit mới cho gọi lại.
- [x] Kết quả luôn review_required; giữ checks/warnings/model/request hash;
  provider lỗi không sinh Markdown giả thành công và không lộ key.

**Kiểm chứng:** `python -m pytest tests/test_web_documents.py -q` với fake
DeepSeek client: source thiếu, duplicate start, timeout, crash trước/sau publish.
Chạy thêm tests hiện có `tests/test_llm_full_document.py` và
`tests/test_document_export.py` nếu adapter tác động vào modules dùng chung.
**Phụ thuộc:** F05, F07. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/restorations.py`, `src/web_api/jobs.py`,
`src/web_api/app.py`, `src/web_api/store.py`, `tests/test_web_documents.py`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F09a — Preview Markdown và công thức an toàn

**Phạm vi:** Demo.

**Mô tả:** Chuẩn bị component preview dùng chung và phép kiểm tự động trước
khi nối trang duyệt toàn bài; chọn dependencies theo tài liệu chính thức lúc triển khai.

**Tiêu chí nghiệm thu:**
- [x] Render tiếng Việt, nhiều trang và math inline/block đúng; lỗi math có
  fallback literal đọc được, không làm mất source Markdown tải xuống.
- [x] Raw HTML/script và URL scheme nguy hiểm không thực thi; renderer math
  không được phép thực thi HTML/command không tin cậy.
- [x] Có fixture độc lập cho text/math, HTML/link độc hại và Markdown lỗi;
  dependency lock và lệnh test tập trung được ghi trong package scripts.

**Kiểm chứng:** Lệnh test preview được thêm ở task này (đề xuất
`npm run test -- src/components/MarkdownPreview.test.tsx`), `npm run build`,
`npm run lint`; browser xem công thức phân số/ma trận và ký tự tiếng Việt.
**Phụ thuộc:** F01, F02. **Cỡ:** M, 5 file.
**File dự kiến:** `src/components/MarkdownPreview.tsx`,
`src/components/MarkdownPreview.test.tsx`, `package.json`, `package-lock.json`,
`vitest.config.ts` (nếu chọn Vitest; contract test runner được chốt trong task).


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F10 — Duyệt toàn bài và tải Markdown trên UI

**Phạm vi:** Demo.

**Mô tả:** Thêm `/documents/:runId`, xem/sửa Markdown cạnh ảnh và review
của model; lưu human revision riêng và tải đúng nguồn đã chọn.

**Tiêu chí nghiệm thu:**
- [x] Hiển thị Hunyuan/SVTR sources, Markdown, review items và checks/warnings;
  không gán bbox dòng cũ cho đoạn DeepSeek mới; số/math đổi được thấy rõ.
- [x] Preview tiếng Việt/math đúng và HTML/link không tin cậy được xử lý;
  save/approve có revision/source hash, không sửa `corrected.json` hoặc raw.
- [x] Tải được bản reviewed-restoration có nhãn/ID rõ; một nút “Duyệt & lưu”
  gọi service F08a, hiển thị current snapshot và unpublished changes;
  “đã khôi phục”, “đã duyệt” và “đã chấm” không lẫn; deep link refresh hoạt động.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser fixture restoration
thành công/cảnh báo/lỗi, HTML độc hại và công thức; kiểm download bytes so snapshot.
Test backend review toàn bài được tạo trong F10; không cần chờ F08 mở rộng.
**Phụ thuộc:** F08a, F09, F09a. **Cỡ:** M, 5 file.
**File dự kiến:** `src/pages/DocumentReviewPage.tsx`, `src/App.tsx`,
`src/api/examApi.ts`, `src/web_api/reviews.py`, `tests/test_web_review.py`.

### Checkpoint E — Đến được document.md

- [ ] F09/F09a/F10 đạt; UI không tự gọi DeepSeek khi refresh và không che warning.
- [ ] Bản tải xuống truy được source/hash/revision và không bị trộn hai nguồn duyệt.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F10a — Chọn câu hỏi cho bài demo đã duyệt

**Phạm vi:** Demo.

**Mô tả:** Trên trang document, thêm dropdown chọn một câu hỏi của exam revision
cho toàn bộ snapshot đã duyệt; giữ AnswerUnit revision độc lập OCR/restoration.
Không xây công cụ vẽ vùng ảnh, tự tách câu hoặc chọn nhiều đoạn văn bản.

**Tiêu chí nghiệm thu:**

- [x] Chọn một trong các câu của kỳ thi và gán toàn bộ snapshot bằng
  selectorKind=whole_document; bài demo một câu có thể gồm nhiều trang.
- [x] Chưa chọn câu là unassigned, chặn grading tương lai nhưng không chặn
  OCR/export; không mặc định Câu 1, tự tách bài nhiều câu hoặc tự đặt điểm 0.
- [x] Lưu/reload có revision và stale-write 409; chọn document snapshot mới
  yêu cầu map lại, giữ mapping/lịch sử cũ theo đúng snapshot IDs.

**Kiểm chứng:** `python -m pytest tests/test_web_documents.py -q` gồm chọn
câu hợp lệ, question ID ngoài kỳ thi, snapshot/hash sai và giữ nguyên nội dung;
`npm run build`, `npm run lint`; browser chọn câu, refresh, đổi snapshot.
**Phụ thuộc:** F10. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/answer_maps.py`, `src/web_api/app.py`,
`tests/test_web_documents.py`, `src/pages/DocumentReviewPage.tsx`, `src/api/examApi.ts`.


**Evidence local:** Source + automated checks ở [frontend_ocr_validation.md](../docs/frontend_ocr_validation.md); kiểm thao tác/hiển thị bằng browser còn pending ở F12.

## F10b — Lưu tài liệu tham chiếu theo version

**Phạm vi:** Mở rộng; không chặn bàn giao demo.

**Mô tả:** Thêm upload/list/download source, immutable versions và manifest
knowledge snapshot gắn exam/question scope; chưa trích xuất/chunk/embedding.

**Tiêu chí nghiệm thu:**

- [ ] PDF/TXT/MD được kiểm loại/giới hạn riêng, text UTF-8, blob server IDs;
  upload thật/restart/download đúng hash, idempotency không tạo bản trùng intent.
- [ ] Thay file tạo SourceVersion mới; thay bộ tài liệu tạo KnowledgeSnapshot
  bất biến, current binding có revision; GET snapshot lịch sử vẫn đúng manifest/hash.
- [ ] Role/scope ngăn index nhầm student_answer hoặc source ngoài tập đã chọn;
  stored luôn NOT_INDEXED/retrievalReady=false, không báo RAG đã hoạt động.

**Kiểm chứng:** `python -m pytest tests/test_web_knowledge.py -q`: hai version
cùng tên file, bind sai question/exam, student_answer, stale binding, giới hạn
upload, path traversal và source hash đổi; không cần vector database.
**Phụ thuộc:** F03, F02a. **Cỡ:** M, 4 file.
**File dự kiến:** `src/web_api/knowledge.py`, `src/web_api/app.py`,
`src/web_api/store.py`, `tests/test_web_knowledge.py`.

## F10c — Panel tài liệu tham chiếu trên trang kỳ thi

**Phạm vi:** Mở rộng; không chặn bàn giao demo.

**Mô tả:** Thay ô thêm tên tài liệu giả bằng upload/version selector thật,
chọn source versions cho kỳ thi/câu hỏi và hiển thị readiness.

**Tiêu chí nghiệm thu:**

- [ ] Upload/list/download thật; thấy source role, version và knowledge snapshot
  hiện hành; chọn version rồi lưu binding còn nguyên sau refresh.
- [ ] Khi chưa index hiển thị “đã lưu, chưa lập chỉ mục”, không sinh citation/
  điểm giả; các nút retrieval/grade/batch vẫn khóa đến khi có engine phù hợp.
- [ ] DTO dùng IDs/versions có cấu trúc, không lưu knowledge bằng string[];
  stale binding/API lỗi hiện rõ, đổi snapshot không xóa kết quả lịch sử;
  giữ tương thích mock route chưa chuyển đổi qua fields additive nếu cần.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser upload hai version
cùng title, đổi binding, refresh, thử non-2xx và kiểm readiness label.
**Phụ thuộc:** F04, F10b. **Cỡ:** M, 5 file.
**File dự kiến:** `src/components/KnowledgePanel.tsx`, `src/pages/ExamAndBatchPage.tsx`,
`src/types/exam.ts`, `src/api/examApi.ts`, `src/context/ExamContext.tsx`.

### Checkpoint K — Tài liệu tham chiếu có phiên bản

- [ ] F10b/F10c đạt; metadata/blob/manifest thật, binding dùng sourceVersionIds.
- [ ] Chưa có index thì retrievalReady=false; không cần OCR bài làm lại khi đổi tài liệu.

## F11 — Crop/xoay từng trang với mapping ảnh gốc

**Phạm vi:** Mở rộng; không chặn bàn giao demo.

**Mô tả:** Mở lại image prep sau khi có đường OCR identity hoạt động;
server tạo ảnh dẫn xuất từ transform snapshot từng trang, giữ originals.

**Tiêu chí nghiệm thu:**
- [ ] Chuyển trang giữ crop/rotate riêng; contract quy định rõ EXIF, frame và
  thứ tự phép biến đổi; không dùng transform trang hiện tại cho toàn bài.
- [ ] Pipeline nhận ảnh dẫn xuất; adapter ghép mapping từ bbox/polygon OCR
  qua derived frame về ảnh gốc, không áp transform hoặc EXIF hai lần.
- [ ] Thay transform sau OCR tạo run mới; resume với cùng snapshot/hashes;
  ảnh dẫn xuất vẫn đạt giới hạn upload/pixels và preview khớp server output.

**Kiểm chứng:** `python -m pytest tests/test_web_transforms.py -q`; browser
2 ảnh không vuông, crop cạnh ảnh, xoay ±90°, EXIF orientation; kiểm polygon
bằng expected tính độc lập và so original hash trước/sau.
**Phụ thuộc:** F04, F06. **Cỡ:** M, 5 file.
**File dự kiến:** `src/web_api/transforms.py`, `src/web_api/submissions.py`,
`src/web_api/mapping.py`, `src/pages/ImagePrepPage.tsx`, `tests/test_web_transforms.py`.

## F12 — Kiểm E2E và bàn giao cách chạy

**Phạm vi:** Demo.

**Mô tả:** Kiểm toàn luồng, ghi evidence và runbook hai worktree/local API/Colab;
chốt cách đóng gói frontend cùng origin mà không merge đè root pipeline.

**Tiêu chí nghiệm thu:**
- [x] E2E HTTP localhost với provider inject: upload 2 trang → partial → resume
  → đủ OCR → restoration → sửa/duyệt/tải MD → restart, count POST và hashes đúng;
  crash/restart recovery kiểm riêng trong `test_web_recovery.py`.
- [ ] Có lượt live Colab/DeepSeek được chủ động khởi chạy và xem ảnh thật;
  nếu chưa có runtime thì giữ checkpoint live pending, không nhận fake thay live.
- [x] Runbook ghi ports/config không secret, proxy/SPA fallback, giới hạn ảnh,
  lỗi/retry và đường dữ liệu; contract fake đọc được approved snapshot/hash và
  questionId, giữ lịch sử nguyên vẹn; không cần knowledge panel/crop để bàn giao.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser desktop/mobile và deep
link reload; `python -m pytest tests/test_web_*.py -q`, rồi full suite Python
một lần tại revision bàn giao; `python -m src.contracts examples/pipeline_scenarios.json`,
`git diff --check`. Không gọi GPU/API trả phí trong automated tests.
**Phụ thuộc:** F07, F10a. **Cỡ:** M, 3 file evidence/tests/docs.
**File dự kiến:** `tests/test_web_flow.py`, `docs/frontend_ocr_runbook.md`,
`docs/frontend_ocr_validation.md`.

### Checkpoint F — Luồng hoàn chỉnh

- [ ] Đủ 13 task demo có evidence; snapshot/hash/questionId dùng được qua
  contract fake downstream; 5 task mở rộng giữ pending, không chặn mốc demo.
- [ ] Có live evidence hoặc ghi rõ live pending; không tự tick GPU/Colab cũ.
- [ ] Review kế hoạch/implementation và ghi revision trước khi push/merge theo yêu cầu riêng.

## Evidence của lượt lập kế hoạch

- [x] Kiểm remote branch frontend khớp `f26d22f`, inventory đủ 4 routes.
- [x] Đọc từng page, context, types, API stub, pipeline/capture/restoration/export.
- [x] Chạy build/lint baseline trên bản sao riêng; ghi lỗi ở kế hoạch.
- [x] Người dùng chọn file riêng; không ghi đè kế hoạch còn việc chưa hoàn tất.
- [x] Review lại theo yêu cầu RAG: thêm snapshot contract, phân câu, versioned
  knowledge sources, structured citations và quy tắc giữ lịch sử/OUTDATED.
- [x] Review demo: chia 13 task bắt buộc/5 task mở rộng, chốt nút chạy OCR,
  raw-vs-final editing, capture directory ownership và web/capture ID mapping.
- [x] Người dùng đã yêu cầu “triển khai kế hoạch nối đi”; triển khai phần demo, giữ backlog mở rộng.

## Bàn giao implementation local — 14/12/2026

- Backend: `../IT3150-3Minh-web-api`, branch `feature/frontend-ocr-api`.
- Frontend: `../IT3150-3Minh-frontend`, branch `feature/frontend-ocr-ui`.
- [Runbook](../docs/frontend_ocr_runbook.md), [evidence](../docs/frontend_ocr_validation.md).
- Demo dùng ảnh + text, chưa nối overlay bbox; không có vẽ vùng theo câu hỏi.
- Publication gộp vào PUT document-review; restoration detail đọc trong GET run,
  không tạo endpoint trùng chỉ để khớp bảng đề xuất ban đầu.
- Không tick checkpoint hoàn tất/live: người dùng xác nhận Colab chưa chạy, chưa có browser
  surface để kiểm desktop/mobile/keyboard. Không dùng mock thay bằng chứng GPU.
