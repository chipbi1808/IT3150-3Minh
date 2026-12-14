# Kế hoạch nối frontend với pipeline OCR

Ngày khảo sát: **14/12/2026**. Trạng thái: **đã triển khai demo local trên hai worktree riêng; live Colab/browser UI còn pending**.
Checklist thực thi: [todo-frontend-ocr.md](todo-frontend-ocr.md).
Người dùng chọn lưu riêng hai file này, giữ nguyên kế hoạch OCR/Colab đang có.
Cập nhật cùng ngày: chuẩn bị dữ liệu và ranh giới tích hợp RAG theo yêu cầu mới.
Điều chỉnh phạm vi demo: mỗi bài demo ứng với một câu hỏi do người dùng chọn;
không xây công cụ vẽ vùng câu hỏi trên ảnh hoặc chọn nhiều đoạn văn bản.
Review lần cuối 14/12: tách **13 task demo** khỏi **5 task mở rộng**; chỉ phần
demo là điều kiện bàn giao. Nội dung RAG chi tiết bên dưới giữ làm thiết kế tiếp nối.

## Mục tiêu và phạm vi

Tái sử dụng giao diện trên branch `frontend` để thực hiện một luồng thật:
upload ảnh theo thứ tự → chạy OCR Hunyuan/SVTR trên Colab → xem hai prediction
→ khôi phục toàn bài bằng DeepSeek → sửa/duyệt văn bản cuối → tải Markdown.
Backend local giữ ảnh, tiến độ, phiên bản duyệt và secrets; Colab chỉ phục vụ OCR.

Đích mở rộng được dùng để thiết kế ngay: văn bản bài làm đã duyệt + câu hỏi/
rubric đúng phiên bản + bộ tài liệu tham chiếu đã chốt → truy xuất bằng chứng
→ đề xuất điểm/giải thích có citation → người chấm duyệt. Trong kế hoạch này,
chuẩn bị snapshot đã duyệt và chọn câu hỏi; quản lý file tham chiếu có version
và engine RAG/chấm điểm được triển khai tiếp sau, không chặn demo OCR.

Giả định triển khai V1: demo một người trên máy local, PNG/JPEG, một OCR run
đang hoạt động tại một thời điểm, polling tiến độ. Chưa xây tài khoản nhiều
người, OCR PDF, Celery/Redis hoặc engine retrieval/chấm điểm. PDF tài liệu tham
chiếu chỉ được lưu khi làm phần mở rộng, chưa đồng nghĩa đã trích xuất/index.
Những trang đã có UI chấm điểm được giữ nhưng khóa hành động chưa có backend thật. Các giả định này
là đề xuất phạm vi, không phải yêu cầu mới đã được người dùng xác nhận.

## Bằng chứng khảo sát

- Frontend: `origin/frontend`, commit `f26d22fb36d28a16d41cf2352ef70fe53944fa39`
  (`Complete frontend UI for AI Exam Grading System`, 12/12/2026).
  `git ls-remote --heads origin frontend` khớp remote-tracking ref tại thời điểm khảo sát.
- Pipeline: branch hiện tại `feature/llm-correction-local`, HEAD
  `9184a90bd44588ee28cd417b865eba5970a3220a`.
- Đọc frontend bằng `git show`/`git grep`, không checkout đè working tree.
  Working tree có notebook sửa sẵn, notebook chưa tracked, `.codex/` và
  `ke_hoach.pdf` bị xóa; không thay đổi các mục này.
- Kiểm build/lint trong bản archive tạm `/tmp/it3150-frontend-audit-BI6piS`:
  `npm ci --ignore-scripts --no-audit --no-fund` thành công;
  `npm run build` exit 2: TS6133 tại `src/api/examApi.ts:1` (`Submission`)
  và dòng 1 của `ExamAndBatchPage`, `GradingReviewPage`, `OcrReviewPage` (`React`).
  `npm run lint` exit 1: import `Submission` thừa; một warning Fast Refresh
  tại `ExamContext.tsx:264`. Không tắt strict/lint để vượt lỗi.
- Khảo sát xác nhận source và compile baseline; chưa kiểm giao diện bằng trình
  duyệt, chưa gọi GPU/DeepSeek trong lượt lập kế hoạch này.
- Review RAG: `src/types/exam.ts` trên frontend hiện dùng `ragDocuments: string[]`,
  `ragCitation: string`, `submissionQuote: string` và chỉ giữ `gradedRubricVersion`.
  Chưa có source version/chunk locator, answer snapshot hoặc retrieval run.
  `docs/architecture.md` và source hiện chưa có engine RAG; đây là thiết kế mới.

## Frontend hiện có những trang nào?

React 18 + TypeScript + Vite, Tailwind CSS, React Router và react-cropper.
`src/App.tsx:53–56` đăng ký **4 routes**, dù nhãn UI đánh số tới màn hình 5:
màn hình 1 và 5 được gộp vào trang đầu.

| Route | Component trên branch frontend | Đã có trong source | Phần còn giả lập/chưa nối |
| --- | --- | --- | --- |
| `/` | `src/pages/ExamAndBatchPage.tsx` | Thông tin kỳ thi, modal rubric/RAG, danh sách và thống kê bài, retry, batch, link duyệt | Một kỳ thi từ mock; chỉ đổi React state; RAG chỉ thêm tên tài liệu, batch/retry không chạy engine |
| `/upload` | `src/pages/ImagePrepPage.tsx` | Chọn nhiều PNG/JPEG, nhập MSSV/tên, chuyển trang, crop/xoay và preview | Giữ blob URL thay vì upload bytes; chỉ lấy transform trang đang mở rồi dùng cho mọi trang; chưa lưu crop từng trang/thứ tự bền vững |
| `/ocr/:id` | `src/pages/OcrReviewPage.tsx` | Ảnh và bbox cạnh editor từng dòng, chuyển trang, lọc confidence <75%, sửa và xác nhận | Nội dung mẫu; chỉ lưu trang hiện tại; xác nhận chuyển sang grading giả; ID không tồn tại lại mở bài đầu tiên |
| `/grading/:id` | `src/pages/GradingReviewPage.tsx` | Điểm từng tiêu chí, giải thích, trích bài/RAG, ghi chú, audit log, chốt điểm | Điểm/giải thích/RAG từ mock; ID sai fallback bài đầu tiên; thiếu engine và lưu trữ thật |

Chưa có trang tiến độ OCR riêng hoặc màn hình duyệt/tải `document.md`.
V1 bổ sung tiến độ vào `/ocr/:id` và thêm `/documents/:runId` để xem bản toàn bài.
Trang `/` sẽ có panel tài liệu tham chiếu khi làm phần mở rộng F10b/F10c;
demo chưa thêm panel này. Trang document chỉ thêm dropdown chọn câu hỏi cho
toàn bộ bản văn bản đã duyệt. Không tự chọn Câu 1; bài demo cần là câu trả lời cho một câu hỏi.
Nếu input chứa nhiều câu, người dùng chuẩn bị bài demo riêng theo câu; tách câu
tự động/chọn đoạn/vẽ vùng nằm ngoài demo. Bbox dòng OCR đã có là chức năng khác,
không mở rộng nó thành công cụ gán vùng ảnh theo câu hỏi.

### Phạm vi demo sau review

| Demo cần có | Để phần mở rộng |
| --- | --- |
| Upload ảnh gốc, thứ tự trang và dữ liệu giữ được sau refresh | Crop/xoay thủ công ở UI (F11); preprocessing OCR hiện có vẫn chạy |
| Nút “Chạy OCR”, polling và resume rõ ràng | Editor/approval từng dòng và export riêng từ dòng đã sửa (F08) |
| Xem OCR thô và sửa bản Markdown sau DeepSeek | Panel upload/version tài liệu tham chiếu (F10b/F10c) |
| Lưu snapshot văn bản đã duyệt, hash và questionId | Schema/index/retrieval/grading đầy đủ (F02a và đợt RAG) |

Luồng UI cụ thể: upload xong mở `/ocr/:submissionId` ở UPLOADED → nhấn
“Chạy OCR” một lần → backend trả runId, UI chỉ GET tiến độ → khi đủ ảnh mới
bật “Khôi phục toàn bài” → mở `/documents/:runId`, sửa và “Duyệt & lưu” →
chọn câu hỏi nếu cần chuẩn bị RAG → tải Markdown. ID trong route OCR là
submissionId, không phải runId; API response giữ ánh xạ rõ ràng.

Không có checkpoint sửa từng dòng trước DeepSeek trong demo. Module
`run_full_correction` hiện đọc hai nguồn raw; nếu cho sửa dòng rồi bấm
restoration, người dùng có thể tưởng DeepSeek dùng bản đã sửa. Vì vậy demo
chỉ sửa bản toàn bài cuối cùng; raw OCR vẫn giữ để đối chiếu.

### Vì sao đổi USE_MOCK=false chưa đủ?

`src/api/examApi.ts` có 5 hàm fetch dự kiến và `USE_MOCK=true`, URL hardcode
`http://localhost:8000/api/v1`. `git grep` cho thấy không có consumer import
`examApi`: các trang gọi thẳng `ExamContext`, context khởi tạo từ `src/mock/data.ts`.
Không có fetch đọc danh sách/chi tiết, gửi ảnh thật, khởi chạy OCR, polling hoặc
tải artifact. Không có persistence ngoài React state. Các fetch dự kiến cũng
chưa kiểm `response.ok` hoặc parse lỗi có cấu trúc.

`addSubmissionFromUpload` tự tạo một dòng mẫu và điểm mẫu; `saveOcrCorrections`
đổi trạng thái sang `GRADED`; `runBatchGrading` đổi trạng thái hàng loạt tại client.
Không thể dùng các trạng thái này làm bằng chứng OCR/chấm thật đã hoàn tất.

## Những phần pipeline dùng lại được

| Module/contract hiện tại | Vai trò tích hợp |
| --- | --- |
| `src/ocr_server/app.py` | Colab `GET /health`, `POST /ocr` multipart field `image`; Bearer key cho OCR; một ảnh/request, trả Document Construct JSON |
| `src/exam_pipeline/pipeline.py:69` (`capture_local`) | Kiểm ảnh local và gọi capture bền vững, độc lập correction |
| `src/llm_correction/capture.py` + `capture_progress.py` | Thứ tự ảnh, lưu response bytes/hash, model fingerprint, partial/blocked, resume và retry có kiểm soát |
| `schemas/document.schema.json` + `src/document_construct/` | `pages[].lines[]`, prediction, geometry, inventory/gaps và trạng thái verification |
| `src/llm_correction/full_document.py` | `run_full_correction`: toàn bộ hai nguồn OCR → một JSON có Markdown/review/checks/warnings |
| `src/document_export/renderer.py` | Export đúng mode từ corrected JSON, không gọi lại provider |
| `src/exam_pipeline/state.py` | Tham khảo các guard ownership, hashes và correction outcome khi viết adapter web |

`run_exam()` hiện tự tiếp tục correction sau khi đủ OCR. Với UI cần các điểm
dừng để đọc/duyệt, backend web nên gọi từng hàm stage có sẵn; không gọi nguyên
CLI cho mỗi HTTP request, không viết lại inference/parser/resume. Adapter stage
phải giữ các guard/hash/lock đang có trong runner, không bỏ chúng khi tách stage.

Đặc biệt, `capture_store()` tự tạo output directory bằng `mkdir()` và tự cấp
capture run ID. Không tạo sẵn directory đó hoặc ép ID capture bằng web run ID.
Layout local đề xuất:

```text
runtime-web/
  submissions/<submissionId>/originals/   # upload giữ nguyên bytes
  runs/<webRunId>/input.json              # snapshot inventory + hashes
  runs/<webRunId>/capture/                # capture tự tạo, lúc start phải chưa tồn tại
  runs/<webRunId>/restoration/attempt-0001/ # context_dir mới cho từng attempt
  runs/<webRunId>/reviews/                # draft/review revisions
  runs/<webRunId>/published/              # approved snapshots + Markdown
```

SQLite map webRunId → captureRunId và đường dẫn server cấp. Lưu intent trước
khi gọi provider, GET progress đọc capture artifacts nguyên bản. Thực hiện
correction tách stage phải giữ source hashes/attempt context/unknown-outcome
guard tương đương `run_exam`, không chỉ gọi `run_full_correction` rồi tự retry.

## Kiến trúc đề xuất

```mermaid
flowchart LR
    UI[React frontend] -->|/api/v1| BFF[FastAPI local]
    BFF --> Store[(SQLite + ảnh và artifacts local)]
    BFF --> Capture[capture_local / capture_exam_run]
    Capture -->|HTTPS + Bearer| Colab[Colab /health và /ocr]
    BFF --> Restore[run_full_correction]
    Restore --> DeepSeek[DeepSeek API]
    BFF --> Export[export_document / reviewed revision]
    Export --> MD[document.md]
    Export --> Snapshot[ApprovedDocumentSnapshot]
    BFF -.-> Knowledge[File tham chiếu ở phần mở rộng]
    Snapshot -.-> FutureRAG[RAG và grading ở đợt sau]
    Knowledge -.-> FutureRAG
    Exam[Câu hỏi và rubric revision] -.-> FutureRAG
```

- FastAPI local mới ở `src/web_api/`, cổng đề xuất 8080. Giữ nguyên OCR server
  để tránh phải load GPU/Paddle trên máy chạy web.
- SQLite lưu metadata kỳ thi/bài nộp, page inventory, run/job, phiên bản duyệt,
  audit, idempotency và quan hệ domain ở phần RAG bên dưới. Filesystem riêng
  lưu ảnh nguyên bản, ảnh dẫn xuất, capture JSON và Markdown. Thư mục dữ liệu
  runtime ngoài Git.
- V1 dùng một process API và một executor chạy nền có giới hạn. Claim job được
  ghi atomically trong SQLite trước khi dispatch; có job đang hoạt động thì
  trả 409 cho yêu cầu OCR mới, không tích lũy queue vô hạn. Polling không chạy inference.
  Khi API restart, đối chiếu artifacts và chuyển job bị ngắt sang interrupted/
  unknown; không tự POST lại hoặc tự gọi lại DeepSeek. Không hứa background task
  sống qua restart hoặc exactly-once ở provider.
- Frontend gọi cùng origin `/api/v1`: Vite dev proxy tới local API; khi đóng gói
  dùng reverse proxy/static hosting cùng origin với SPA fallback cho deep link.
  OCR URL/key, DeepSeek key chỉ đọc ở backend; không đặt key trong biến `VITE_*`.
  V1 bind loopback; nếu đưa lên mạng cần thiết kế auth/ownership riêng trước đó.
- Triển khai ở hai worktree: frontend dựa trên `origin/frontend`; backend dựa
  trên HEAD pipeline đã chốt. Tránh merge trực tiếp hai root có cấu trúc khác nhau.
  Quyết định gom source vào `web/` có thể chốt khi đóng gói, không chặn việc nối API.

## Ranh giới RAG cần giữ khi nối OCR

Demo chỉ triển khai ApprovedDocumentSnapshot và whole-document question mapping.
Các contract knowledge/index/retrieval/grading dưới đây định hướng phần mở rộng,
không yêu cầu triển khai toàn bộ schema hoặc endpoints trước khi chạy demo.

Giả định RAG dùng để tra đáp án/tài liệu giảng dạy phục vụ chấm bài. Việc dùng
kiến thức tham chiếu để sửa OCR là một tính năng riêng: không thêm tài liệu
tham chiếu vào prompt khôi phục hiện tại, tránh biến lời sinh viên thành đáp án.

### Domain và phiên bản dùng chung

| Đối tượng | Dữ liệu tối thiểu cần có | Thời điểm |
| --- | --- | --- |
| ExamRevision / Question / RubricRevision | Exam ID, revision, question ID ổn định, đề bài, criterion ID, maxScore, content hash | Demo seed tối thiểu ở F02/F03; registry/editor đầy đủ làm sau |
| ApprovedDocumentSnapshot | ID riêng với run ID, submission ID, sourceKind/sourceId/revision, canonical Markdown UTF-8, content hash, provenance, người và thời điểm duyệt | F08a; demo dùng reviewed_restoration, reviewed_lines khi mở rộng F08 |
| AnswerUnit | ID, documentSnapshotId/contentHash, questionId/examRevisionId, selectorKind=whole_document | F10a; người dùng gán toàn bộ bài demo cho một câu hỏi |
| KnowledgeSource / SourceVersion | ID logic, version ID bất biến, sourceRole, title, media type, blob ID, file hash và trạng thái lưu/trích xuất | Phần mở rộng F10b; bytes mới tạo version mới, không ghi đè bản cũ |
| KnowledgeSnapshot | ID, examRevisionId, manifest các sourceVersionId được chọn + phạm vi questionIds nếu có, manifest hash | Phần mở rộng F10b; thay membership tạo snapshot mới |
| IndexSnapshot / Chunk | KnowledgeSnapshot ID, profile/hash extraction/chunking/embedding, locator và hash từng đoạn | Đợt RAG; chưa tạo index/chunks trong đợt OCR |
| RetrievalRun / GradingRun | Toàn bộ input snapshot IDs, config/model/prompt hashes, evidence và trạng thái | Phần mở rộng F02a và đợt RAG, không chặn OCR |

Trường `rubricVersion` hiển thị như `v1.2` có thể giữ cho UI, nhưng quan hệ dữ
liệu dùng ID + content hash bất biến. F03 seed ít nhất hai câu để chứng minh
schema không phụ thuộc `questions[0]`. Chưa cần hệ thống course/multi-tenant
hoặc generic plugin framework để đạt ranh giới này.

### Văn bản đã duyệt là đầu vào tích hợp chính

`document.md` vẫn là file tải xuống. RAG đọc ApprovedDocumentSnapshot được chọn
và kiểm hash, không tìm file mới nhất trong `outputs/`, không tự chọn OCR raw
hoặc restoration candidate. Hai đường duyệt dùng cùng contract khi đã triển khai:

- `reviewed_lines`: ghép nội dung theo trang/reading order và giữ segment refs
  về source page/line IDs, transform và OCR response hashes.
- `reviewed_restoration`: lưu Markdown đã được người duyệt; refs về OCR run,
  restoration ID/request hash và inventory ảnh. Không bịa line bbox; nếu chưa
  có alignment thì evidence chỉ link về đoạn Markdown và bộ ảnh để đối chiếu.

Snapshot bất biến chứa canonical bytes và provenance đủ để export/kiểm offline,
không chỉ chứa đường dẫn. Canonical là đúng bytes UTF-8 được chốt lúc publish,
không trim/normalize hoặc đổi newline khi download/đọc lại. Với demo, một
AnswerUnit trỏ toàn bộ snapshot vào một questionId được người dùng chọn;
`selectorKind=whole_document`, không cần text offsets, nhiều vùng chọn hoặc
tọa độ ảnh. Một câu trả lời vẫn có thể dài nhiều trang. Chưa chọn câu thì
`unassigned`; đã chọn hợp lệ thì `assigned`. Chưa gán chỉ chặn grading tương lai,
không chặn OCR/export và không được tự suy là điểm 0.

Sửa draft hoặc sinh candidate mới không xóa approval/export cũ. UI hiển thị
`hasUnpublishedChanges`; người dùng publish/chọn snapshot mới mới đổi đầu vào
hiện hành. AnswerUnit cũ vẫn thuộc snapshot cũ; cần map/review lại khi chọn bản mới.

### Tài liệu tham chiếu và kho tri thức

F10b/F10c nhận file thật, lưu version và bind vào kỳ thi/câu hỏi; thay thao tác
chỉ thêm tên PDF ở mock hiện tại. V1 chấp nhận source PDF/TXT/MD có giới hạn
upload cấu hình; TXT/MD phải UTF-8, file được lưu bằng ID server cấp. PDF mới
được lưu chưa được coi là đã parse hoặc an toàn để render inline; download như
attachment. Giới hạn source file riêng với giới hạn ảnh OCR.

Tách `sourceRole` như `lecture`, `answer_key`, `reference` khỏi `student_answer`.
Bài làm sinh viên không tự đi vào knowledge corpus. KnowledgeSnapshot chỉ
chứa source versions được chọn rõ trong exam/question scope; retrieval về sau
phải lọc scope và phiên bản trước khi xếp hạng. Đáp án/rubric vẫn là input riêng,
có nguồn rõ; xung đột giữa các tài liệu phải được báo cho người chấm.

Giai đoạn OCR hiển thị `ingestionStatus=NOT_INDEXED`, `retrievalReady=false`.
Chỉ bật retrieval khi có IndexSnapshot ready khớp knowledge snapshot/profile.
Đợt RAG sẽ thêm extract/OCR cho tài liệu scan, chunk/index có provenance và
preview truy xuất; không cần chạy lại OCR bài làm để index tài liệu tham chiếu.
Chưa chọn vector database, embedding model, framework RAG hay top-k trong kế
hoạch này; ranh giới input/output đủ để chọn chúng sau theo dữ liệu thực.

### Ranh giới dịch vụ, evidence và trạng thái về sau

Ứng dụng giữ các module rõ vai trò: `ocr`, `reviews/documents`, `knowledge`,
về sau `retrieval` và `grading`. OCR không import retriever; UI không gọi vector
store trực tiếp. Job envelope có `jobType`, `resourceKey`, `inputFingerprint`
và trạng thái thống nhất; giới hạn một OCR active áp dụng tài nguyên OCR,
không mặc định trở thành lock chung cho mọi công việc RAG trong tương lai.
Đây là contract chuẩn bị, không yêu cầu viết service RAG giả trong đợt OCR.

Đầu vào retrieval gồm `examRevisionId`, `questionId`, `rubricRevisionId`,
`documentSnapshotId`, `answerUnitIds`, `knowledgeSnapshotId`, `indexSnapshotId`
và retrieval profile. Query lấy câu hỏi/tiêu chí làm ngữ cảnh chính; bài làm
được truyền dưới vai trò dữ liệu không tin cậy. Đầu ra có `retrievalRunId`,
evidence đã truy xuất và trạng thái `SUFFICIENT/INSUFFICIENT/CONFLICTING`.
Không đủ bằng chứng thì giữ trạng thái thiếu bằng chứng, không sinh citation giả.

GradingRun tham chiếu RetrievalRun cùng snapshot inputs, model/prompt/config
hashes; result từng criterion tách rõ:

- `answerEvidence[]`: documentSnapshotId, answerUnitId, selector, quote/hash
  chứng minh điều gì thực sự có trong bài làm.
- `knowledgeCitations[]`: retrievalRunId, knowledgeSnapshotId, sourceVersionId,
  chunkId, locator trang/section/offset có kiểu rõ, quote và quote hash. Locator
  không có page thì không bịa số trang. Tên tài liệu chỉ dùng hiển thị.

Schema thay `ragCitation: string`/`submissionQuote: string` bằng các cấu trúc
trên khi nối grading; endpoint trả citation theo ID phải kiểm scope/hash. Bản
được đề xuất điểm không tự thành FINALIZED. Thay document snapshot, answer mapping,
rubric revision hoặc knowledge/index snapshot hiện hành làm kết quả cũ OUTDATED
so với bộ input mới; không xóa điểm/approval lịch sử và không âm thầm chấm lại.
Input fingerprint chứa tất cả các phiên bản này, tránh cache theo mỗi submissionId.

Thứ tự đợt RAG tiếp theo: **ingest/version/index source → kiểm retrieval và
citations → grading theo criterion → người chấm duyệt → batch**. Gate đánh giá
retrieval dùng bộ câu hỏi/evidence kỳ vọng riêng với bộ đo chất lượng OCR;
kiểm nguồn đúng kỳ thi, thiếu evidence, citation resolution và version changes.
Nội dung bài làm/tài liệu không được đổi system instructions hoặc gọi công cụ.
Không đưa bài làm hay đáp án riêng tư vào report/log ngoài phạm vi đã chọn.

## Contract cần chốt trước khi nối UI

### Identity, geometry và prediction

- Giữ `submissionId`, `runId`, `pageId`, `lineId` riêng. Mỗi ảnh OCR riêng có thể
  sinh cùng page/line ID nội bộ: ánh xạ UI dùng tuple
  `(runId, imageIndex, sourcePageId, sourceLineId)`, không giả định ID nguồn
  duy nhất xuyên các response. Không thay ID trong JSON gốc để làm vừa UI.
- DTO frontend là view model có version; JSON OCR nguồn vẫn giữ schema hiện có.
  Dòng hiển thị Hunyuan, SVTR `{text, confidence, status, skipReason}`,
  classification và verification riêng. Confidence có thể null; không bịa
  confidence chung, không dùng SVTR confidence như độ tin cậy công thức Hunyuan.
- Frontend đang dùng `[left%,top%,width%,height%]`; pipeline có `bbox` pixel
  `[x1,y1,x2,y2]`, `bbox_normalized` 0–1000 và `source_bbox/source_polygon`.
  Ưu tiên overlay trên ảnh gốc bằng source geometry và kích thước đúng frame:
  `left=100*x1/W`, `top=100*y1/H`, `width=100*(x2-x1)/W`,
  `height=100*(y2-y1)/H`. Khi có xoay dùng polygon, không coi enclosing box
  là đường biên chính xác. Thiếu geometry thì hiển thị text kèm trạng thái
  không có overlay, không tự suy từ image URL hoặc crop path.
- Ảnh do backend local phục vụ bằng ID opaque. `crop_path`/`input_image.path`
  từ OCR có thể đã bị xóa sau request; không đưa chúng thành URL download.
- Mỗi trang lưu File/bytes, thứ tự và transform riêng. EXIF, hệ tọa độ, crop,
  rotation và inverse matrix phải được định nghĩa. Lát cắt đầu chạy ảnh gốc
  với identity transform; UI khóa crop chưa hỗ trợ để không hứa biến đổi giả.
  Task transform sau đó tạo ảnh dẫn xuất ở backend và lưu mapping tới ảnh gốc;
  `/ocr` hiện không nhận transform metadata. Đổi ảnh/thứ tự/transform sau OCR
  tạo run mới; không sửa input của run đang resume.

### Duyệt dòng OCR và duyệt toàn bài

`mode=full_document` hiện trả `markdown`, `review[{page,text,reason}]`,
`checks`, `warnings`, `page_indices`, **không có `pages[].lines[]` hoặc bbox**.
Không gắn Markdown mới vào bbox cũ bằng số thứ tự dòng hoặc character offsets.

- `/ocr/:id`: demo xem hai prediction theo dòng với ảnh và tiến độ, không có
  editor/approval từng dòng. Phần đó thuộc F08 mở rộng. Nút xem/chạy OCR không
  đặt `GRADED`; `OCR_APPROVED` chỉ khi văn bản cuối được duyệt và publish.
- `/documents/:runId`: hiển thị Markdown gợi ý toàn bài, review của model,
  `NUMBERS_CHANGED`, `FORMULAS_CHANGED`, `MALFORMED_MATH_OUTPUT` và ảnh gốc.
  Nút lưu/duyệt tạo artifact riêng, giữ nguyên raw OCR và corrected JSON.
- Demo chỉ có bản khôi phục DeepSeek đã được người duyệt. Bản ghép từ dòng đã
  sửa là phần mở rộng F08. Ghi `sourceKind/sourceHash/revision` cho export;
  không trộn ngầm hai nguồn. DeepSeek vẫn đọc hai nguồn thô đúng module hiện có.
- Kết quả DeepSeek luôn `review_required`; export được không chứng minh đã duyệt.
  Draft mới có trạng thái chưa duyệt; snapshot/export đã publish vẫn bất biến.
  Chọn bản publish mới làm downstream hiện hành cần kiểm lại theo fingerprint.
  Markdown preview xử lý HTML/link không tin cậy, giữ được tiếng Việt và math.

### API local dự kiến — chưa tồn tại

Các URL dưới đây là contract mới cần triển khai ở F02 trở đi, không phải endpoint
có sẵn của Colab. Response dùng camelCase ở DTO web; artifacts giữ snake_case.
Trong bảng, endpoint review từng trang và nhóm knowledge chỉ làm khi mở rộng
F08/F10b/F10c. Demo GET exam có thể trả currentKnowledgeSnapshotId=null và
retrievalReady=false; variant ảnh chỉ hỗ trợ original cho tới khi làm F11.
“Duyệt & lưu” là một thao tác trên UI; backend lưu review và publish snapshot
bằng service dùng chung, không bắt người dùng tự làm ba bước save/approve/publish.

| Endpoint | Input chính | Output và semantics |
| --- | --- | --- |
| `GET /api/v1/health` | Không có | Trạng thái local và tóm tắt OCR readiness đã lọc secrets; timeout hữu hạn |
| `GET /api/v1/exams/:id` | Exam ID | Exam/question/rubric revision và current knowledgeSnapshotId; V1 seed, chưa có editor rubric thật |
| `GET /api/v1/exams/:id/submissions?page=1&pageSize=20` | Phân trang, lọc trạng thái | Danh sách lưu bền vững + pagination |
| `POST /api/v1/submissions` | Multipart `metadata` JSON + `images[]`; thứ tự/page client ID khai báo rõ | 201, submission/page IDs, revision, URL ảnh; không tự gọi OCR |
| `GET /api/v1/submissions/:id` | Submission ID | Chi tiết, inventory, trạng thái, run hiện hành; 404 nếu không tồn tại |
| `GET /api/v1/submissions/:id/pages/:pageId/image` | ID ảnh + variant original/derived đã whitelist | Bytes ảnh đúng media type; không nhận filesystem path |
| `POST /api/v1/submissions/:id/ocr-runs` | Submission revision, snapshot transform, Idempotency-Key | 202 `{runId,status,pollUrl}`; 409 nếu active job khác |
| `GET /api/v1/ocr-runs/:runId` | Run ID | Per-image progress/error, stages, counters, warnings và DTO dòng đã có |
| `POST /api/v1/ocr-runs/:runId/resumes` | Revision, `retryFailed` explicit, Idempotency-Key | 202; skip succeeded, giữ unknown nếu chưa cho retry |
| `PUT /api/v1/ocr-runs/:runId/pages/:pageId/review` | Base revision, line IDs và corrected text, approved flag | Revision mới; 409 nếu stale; validate line inventory |
| `POST /api/v1/ocr-runs/:runId/restorations` | Source hash, retryInterrupted explicit, Idempotency-Key | 202 jobId; chỉ chạy khi đủ OCR; giữ attempt context |
| `GET /api/v1/restorations/:id` | Restoration ID | Status và Markdown/review/checks/warnings nếu hoàn tất |
| `PUT /api/v1/ocr-runs/:runId/document-review` | Base revision, sourceKind/sourceId/sourceHash, Markdown, approved flag | Revision lưu bền vững và audit |
| `GET /api/v1/ocr-runs/:runId/exports/:revision/document.md` | Revision bất biến | Attachment đúng bytes của snapshot đã chọn; bản draft có nhãn rõ |
| `POST /api/v1/ocr-runs/:runId/document-snapshots` | Approved review revision, source hash, selectAsCurrent, Idempotency-Key | 201 ApprovedDocumentSnapshot bất biến; chỉ publish review đã approved |
| `GET /api/v1/documents/:snapshotId` | Snapshot ID | Canonical Markdown, hash/provenance và approval; không chọn file mới nhất |
| `PUT /api/v1/submissions/:id/answer-map` | Base revision, documentSnapshotId/contentHash, một questionId, selectorKind=whole_document | Mapping revision mới; 409 nếu stale; GET submission trả mapping hiện hành |
| `GET /api/v1/knowledge-sources?page=1&pageSize=20` | Filter role/exam binding, phân trang | Source metadata + versions, không trả full blob trong list |
| `POST /api/v1/knowledge-sources` | Metadata + source file, Idempotency-Key | Source và version đầu; NOT_INDEXED, không báo retrievalReady |
| `POST /api/v1/knowledge-sources/:id/versions` | File mới + metadata, Idempotency-Key | Version bất biến mới; không ghi đè source bytes cũ |
| `GET /api/v1/knowledge-source-versions/:id/file` | Version ID | Attachment từ blob ID đã kiểm, không nhận filesystem path |
| `POST /api/v1/exams/:id/knowledge-snapshots` | Base binding revision, examRevisionId, sourceVersionIds và question scope, Idempotency-Key | Manifest bất biến mới + binding hiện hành; không tự index/chấm lại |
| `GET /api/v1/knowledge-snapshots/:id` | Snapshot ID | Manifest đúng hash, kể cả bản lịch sử không còn là current |

Submission DTO trả `currentDocumentSnapshotId`, `answerMapRevision`,
`hasUnpublishedChanges`; exam DTO trả current knowledge snapshot và readiness.
GET source/list cho biết version và binding; retrieval/chunk/grading endpoints
là API của đợt RAG sau, không expose stub trả thành công trong đợt OCR.
GET exam hỗ trợ `revisionId` để đọc lại câu hỏi/rubric của revision lịch sử;
current binding là con trỏ trên aggregate, không phải sửa nội dung revision cũ.
Frontend thêm fields domain có cấu trúc; các strings legacy của mock nếu còn
phục vụ route chưa chuyển đổi thì không được persist làm nguồn kiến thức/citation.

F02 chốt schema/fixture các endpoint demo, gồm mapping ID, review toàn bài,
snapshot và chọn câu hỏi tối thiểu. F02a chốt domain RAG đầy đủ khi mở rộng;
F08/F10b bổ sung contracts các endpoint tương ứng. Không coi bảng này là
OpenAPI đã hoàn thành. Health không tiết lộ URL/key hoặc model filesystem paths.

Lỗi thống nhất `{error:{code,message,requestId,details?}}`; details đã lọc dữ liệu
nhạy cảm. Phân biệt validation 400/413/415/422, 404, stale/busy 409, upstream
429/502/503/504. Fetch phải kiểm `response.ok`. Progress chứa mã lỗi từng ảnh;
HTTP 200 không đồng nghĩa nội dung đã được xác nhận đúng.

Idempotency áp dụng cho create/upload và các lệnh khởi chạy: claim unique
transaction theo key + fingerprint payload, retry cùng intent trả resource cũ,
key khác body trả 422, đang chạy trả 202 resource cũ. Giữ record theo vòng đời run
trong V1; không tự hết hạn khi run còn có thể resume. Nó ngăn dispatch trùng tại
local, không bảo đảm provider chưa chạy khi kết nối bị ngắt.

## Trạng thái và lỗi

Trạng thái nghiệp vụ UI và trạng thái xử lý run/page tách riêng:

| Nguồn | Giá trị | UI/hành động |
| --- | --- | --- |
| Submission | UPLOADED → OCR_PROCESSING → OCR_NEEDS_REVIEW → OCR_APPROVED | Chỉ backend quyết định; không tạo điểm tự động |
| Capture inventory | pending/running/succeeded/failed/unknown_outcome/blocked | Hiển thị tiến độ từng ảnh; không đánh dấu toàn bài thành công khi thiếu trang |
| Capture tổng | complete/partial/blocked | Chỉ complete mới cho restoration toàn bài |
| Restoration | not_started/running/complete/failed/unknown_outcome | Complete vẫn cần review nội dung; trạng thái job không thay `review_required` |
| Human document | draft/approved + revision/hash | Mở download đúng phiên bản, lưu audit người duyệt |
| Published document | ApprovedDocumentSnapshot + current pointer | Snapshot cũ bất biến, draft mới không ghi đè đầu vào đã duyệt |
| Answer mapping | unassigned/assigned + revision | Chưa chọn câu chặn grading, không chặn OCR/export |
| Knowledge | stored/NOT_INDEXED; về sau indexing/ready/failed | Lưu file chưa bật retrieval; ready cần đúng IndexSnapshot |

Giữ các lỗi và guard từ capture hiện có: 429/503 chỉ retry hữu hạn khi chắc job
chưa nhận; read timeout là unknown outcome; failed/unknown cần thao tác retry rõ
ràng và kiểm idle/model fingerprint. Refresh trang chỉ GET tiến độ. Thay tunnel
URL là config server; nếu fingerprint đổi thì tạo run mới. Khi local restart,
giữ ảnh/response trước, reconcile artifacts rồi mới cho resume.

## Thứ tự thực hiện và checkpoint

Chi tiết nghiệm thu và file dự kiến ở checklist; mỗi task S/M, khoảng một phiên
làm việc tập trung. Đây là ước lượng theo số file, chưa phải cam kết lịch.
Task mở rộng được giữ nguyên ID và checkbox; không xóa hoặc đánh dấu đã xong
để làm demo trông hoàn tất. F12 chỉ phụ thuộc các task demo.

| Task | Lát cắt bàn giao | Phụ thuộc | Cỡ | Phạm vi |
| --- | --- | --- | --- | --- |
| F01 | Frontend build/lint đạt trên checkout riêng | Không | M | Demo |
| F02 | Contract API demo, snapshot/question mapping và fixture | Không | M | Demo |
| F03 | Backend nhận ảnh và đọc lại submission sau restart | F02 | M | Demo |
| F04 | Upload từ UI và danh sách `/` đọc dữ liệu thật | F01, F03 | M | Demo |
| F05 | Khởi chạy OCR có job/progress và giữ kết quả từng ảnh | F03 | M | Demo |
| F06 | Nút chạy OCR, polling, ảnh và hai prediction thật | F04, F05 | M | Demo |
| F07 | Resume/retry sau lỗi hoặc restart từ UI | F05, F06 | M | Demo |
| F08a | Publish snapshot văn bản cuối đã duyệt | F03 | M | Demo |
| F09 | Backend khôi phục toàn bài từ hai nguồn OCR | F05, F07 | M | Demo |
| F09a | Preview Markdown/math an toàn với fixture kiểm chứng | F01, F02 | M | Demo |
| F10 | `/documents/:runId` sửa/duyệt và tải đúng artifact | F08a, F09, F09a | M | Demo |
| F10a | Chọn một câu hỏi cho toàn bộ bài demo đã duyệt | F10 | M | Demo |
| F12 | Chạy E2E demo và bàn giao đầu vào RAG tối thiểu | F07, F10a | M | Demo |
| F02a | Contract domain/evidence phục vụ RAG đầy đủ | F02 | M | Mở rộng |
| F08 | Sửa/duyệt từng dòng và export riêng | F06, F08a | M | Mở rộng |
| F10b | Backend lưu/version tài liệu và knowledge snapshot | F03, F02a | M | Mở rộng |
| F10c | Panel tài liệu tham chiếu thật, có trạng thái chưa index | F04, F10b | M | Mở rộng |
| F11 | Crop/xoay từng trang có geometry về ảnh gốc | F04, F06 | M | Mở rộng |

Checkpoint A sau F01/F02: build baseline đạt, contract demo đủ fixture.
Checkpoint B sau F03–F04: ảnh thật lưu/reload được, không sinh OCR mẫu.
Checkpoint C sau F05–F06: OCR thật hoặc fake HTTP có progress/geometry đúng.
Checkpoint D sau F07/F08a: resume và publisher snapshot có evidence.
Checkpoint E sau F09/F09a/F10: full-document luôn chờ người duyệt, export đúng hash.
Checkpoint F sau F10a/F12: demo tải đúng Markdown, snapshot và questionId đọc lại được.
Checkpoint K sau F10b/F10c: chỉ dành cho đợt mở rộng quản lý tài liệu tham chiếu.
Checkpoint là mốc review kết quả, không yêu cầu dừng xin phép giữa task đã được giao.

F01/F02 có thể làm độc lập; sau F02, frontend dùng fixture trong khi backend làm
storage/jobs. Nhánh knowledge, duyệt dòng và crop/xoay không nằm trên đường
bàn giao demo. Chỉ mở chúng khi thực hiện phần mở rộng tương ứng.
Không thay cùng lúc schema capture, source JSON hoặc file state chung ở nhiều phiên.

## Rủi ro và cách kiểm chứng

| Rủi ro | Ảnh hưởng | Cách giảm |
| --- | --- | --- |
| React state/mock bị coi là kết quả thật | Cao | Server là nguồn dữ liệu; không tạo OCR/điểm dự phòng |
| Sai frame bbox, EXIF hoặc transform áp dụng hai lần | Cao | Fixture ảnh không vuông + xoay/crop; lưu frame/matrix và kiểm overlay |
| Line/page ID trùng giữa các response | Cao | Composite identity và fixture nhiều ảnh cùng source ID |
| Full-document mất mapping dòng | Cao | UI toàn bài riêng; không dựng alignment giả |
| Timeout/reload gọi lại OCR/DeepSeek | Cao | Job claim, source hashes, explicit retry và reconciliation |
| API lỗi/mất một ảnh nhưng toàn bài vẫn được xuất hoàn chỉnh | Cao | Kiểm inventory; khóa approval/restoration khi partial |
| Key hoặc nội dung OCR độc hại vào browser | Cao | Key ở backend, render Markdown an toàn, validate uploads và response boundary |
| Metadata ảnh hoặc OCR crop path đã hết hạn | Vừa | Local giữ originals/derived và serve qua IDs riêng |
| Đầu vào RAG chỉ là file MD/tên tài liệu | Cao | ApprovedDocumentSnapshot, AnswerUnit và source versions có hash |
| Index nhầm bài làm sinh viên/nguồn kỳ thi khác | Cao | Role, exam/question scope và pinned knowledge manifest |
| Điểm/citation dùng version cũ mà UI không biết | Cao | Input fingerprint, OUTDATED khi đổi input hiện hành, giữ lịch sử |
| Lưu PDF bị hiểu là index đã ready | Vừa | NOT_INDEXED và retrievalReady=false đến khi đúng index ready |
| Engine chấm điểm/RAG vượt phạm vi | Vừa | Chuẩn bị contract/metadata thật, chưa bật tính năng thiếu engine |

Kiểm tự động tập trung bằng fake HTTP local và fixture, không gọi dịch vụ trả
phí trong test. Kiểm live cuối dùng đề nhiều trang, đối chiếu ảnh/công thức,
giữ hashes/revision/timings và che secrets. Sample
`outputs/bai-001-test-01/full-document-01/comparison.md` ghi bản toàn bài vẫn
còn lỗi từ/thiếu số; không dùng warning rỗng hoặc export thành công làm chứng nhận đúng.
Lượt này không xác nhận lại trạng thái tunnel/GPU hiện tại.

## Backlog và quyết định khi mở rộng

- Extract/chunk/index và retrieval thật, citation resolution, grading theo
  criterion và batch: đợt tiếp theo dùng contracts/snapshots của kế hoạch này.
  Demo giữ snapshot/hash/provenance và questionId; schema đầy đủ, source
  versioning và invalidation của kết quả chấm thuộc phần mở rộng tương ứng.
- Multi-user, auth/permissions, deploy ra Internet, quota/retention và queue phân
  tán: cần yêu cầu vận hành trước khi bổ sung.
- Ánh xạ nhiều câu trong cùng bài, chọn nhiều đoạn và vẽ vùng câu hỏi trên ảnh:
  chưa làm, không thuộc demo đơn giản hiện tại.
- Đóng gói chung `web/` hay duy trì hai checkout: chốt ở F12, không merge thẳng
  root frontend lên pipeline. Không tự push/merge trong công việc lập kế hoạch.
- V1 không đưa dòng sửa tay vào prompt DeepSeek. Nếu muốn restoration ưu tiên
  bản người sửa, cần task riêng về input/provenance và regression, không sửa raw.

Điều kiện hoàn thành demo: người dùng upload nhiều ảnh gốc, xem tiến độ thật,
sửa/duyệt văn bản cuối, refresh/resume không mất kết quả và tải đúng bản
Markdown có nguồn/phiên bản;
publish snapshot mà adapter downstream đọc được và chọn được câu hỏi cho bài demo.
Không cần hoàn tất 5 task mở rộng để đạt mốc này. Giao diện không tuyên bố đã index/chấm khi
chưa có engine tương ứng. Adapter contract fake kiểm đầu vào RAG, không được
báo là đã kiểm chất lượng retrieval hoặc grading thật.

## Evidence implementation — 14/12/2026

Đã thực hiện 12 task demo; F12 có HTTP E2E và runbook, giữ live/UI pending.
Backend ở `../IT3150-3Minh-web-api` (`feature/frontend-ocr-api`), frontend ở
`../IT3150-3Minh-frontend` (`feature/frontend-ocr-ui`). Không push/merge hoặc sửa
notebook đang có. Source core OCR/LLM không đổi; web gọi các stage đã có.

Demo dùng ảnh gốc + prediction text; overlay bbox không phải gate. Công cụ
crop/vẽ vùng vẫn ở backlog. Nút duyệt gọi publication service cùng PUT review;
GET run chứa restoration detail nên không tạo API dư. Secret chỉ đọc trong
backend bằng env/--env-file. Snapshot/hash/questionId sẵn cho RAG nối tiếp.

[Runbook](../docs/frontend_ocr_runbook.md) và [validation](../docs/frontend_ocr_validation.md)
ghi lệnh chạy, checks, dependency audit và giới hạn live/browser. Các checkpoint
trong checklist chưa được tick toàn bộ chỉ vì implementation local đã chạy.

Điều chỉnh DTO khi triển khai demo: job dùng type/status/errorCode, resource là
runId, intent fingerprint giữ trong SQLite. Generic job resourceKey/profile sẽ
được thêm khi RAG cần, không viết scheduler chung trước nhu cầu. OpenAPI và
[API contract hiện thực](../docs/frontend_ocr_api.md) là tên endpoint/fields đang dùng.
