# Kế hoạch mở rộng demo quản lý kỳ thi và chấm bài

Ngày lập: **15/12/2026**. Trạng thái: **kế hoạch tổng thể; đã triển khai một phần OCR theo phạm vi thu hẹp bên dưới**.

Nguồn yêu cầu: cuộc trao đổi về tạo kỳ thi, upload tài liệu RAG/rubric, một PDF theo MSSV tương ứng một bài thi, duyệt OCR và chấm bài qua hai màn hình ba cột, thống kê riêng theo kỳ thi. Người dùng đã đồng ý lưu kế hoạch riêng tại hai đường dẫn này.

Checklist thực thi: [todo-exam-grading-demo.md](todo-exam-grading-demo.md). Đây là kế hoạch tiếp nối demo frontend–OCR; không thay thế hoặc đánh dấu hoàn thành các task OCR/Colab cũ trong `plan.md`, `todo.md` hay `todo-frontend-ocr.md`.

### Phạm vi implementation và lịch sử

Phạm vi ban đầu dừng ở **văn bản OCR đã qua LLM**: tạo/chọn kỳ thi, lưu tài liệu tham chiếu và rubric, tải nhiều PDF (mỗi PDF là một MSSV; mỗi trang thành một ảnh), chạy OCR rồi khôi phục văn bản bằng LLM, và xem/sửa/lưu/duyệt kết quả trong workspace ba cột. Tài liệu tham chiếu mới được lưu, chưa lập chỉ mục hoặc truy xuất RAG. Chấm bài, duyệt/chốt điểm, thống kê, phân câu thủ công và workflow thay thế attempt vẫn là backlog; không coi toàn bộ luồng ở mục 1 đã hoàn thành.

**Bổ sung ngày 15/12/2026:** phạm vi hiển thị review và thử prompt trên OCR đã lưu được thực hiện theo [mục 12](#12-bổ-sung-review-trên-giao-diện-và-thử-prompt), kết quả R01–R07 đã ghi ở mục 12.7. D01–D25 vẫn là backlog riêng.

**Kế hoạch tiếp nối được yêu cầu ngày 15/12/2026:** tái sử dụng `feature/rag-grading`, xử lý các lỗi đã review, tích hợp và merge vào `feature/frontend-ocr-api`, đánh giá tính đúng đắn và chất lượng chấm theo [mục 13](#13-tái-sử-dụng-branch-rag-và-tích-hợp-chấm-điểm). Source RAG đã merge vào integration; code hiện đã có index/retrieval, mapping, grading theo official rubric, UI review/chốt điểm và lịch sử. Chưa merge vào nhánh đích. Checklist G01–G22 ở file todo hiện có là thứ tự thực thi cho phạm vi này; D01–D25 giữ vai trò tiêu chí tổng thể, không thực hiện lại phần đã có.

**Điều chỉnh phạm vi ngày 15/12/2026:** người dùng yêu cầu tiếp tục đến khi hoàn thiện demo và xác nhận chưa có bộ điểm chuẩn, chọn hoàn thiện **demo kỹ thuật trước**. Không tạo điểm chuẩn bằng model; G20/G21 đánh giá độ chính xác/model thật vẫn pending. Trạng thái nghiệm thu kỹ thuật và giới hạn merge được ghi trong `docs/rag_integration_validation.md`.

## 1. Kết quả cần đạt

Luồng sử dụng hoàn chỉnh:

**Tạo kỳ thi → Thiết lập đề/rubric và tài liệu RAG → Upload PDF bài làm → Chạy OCR → Sửa và duyệt văn bản → Gán nội dung theo câu → Chấm bài → Duyệt/chốt điểm → Xem bảng điểm và thống kê.**

Mỗi kỳ thi có dữ liệu, bài làm, bộ tài liệu và kết quả riêng. Người dùng có thể upload bài làm trong lúc chuẩn bị tài liệu; chỉ bước chấm yêu cầu đủ đầu vào đã chốt. Không ép hoàn thành RAG trước khi cho upload hoặc OCR.

### Các yêu cầu đã thống nhất

| Phần | Hành vi mong muốn |
|---|---|
| Kỳ thi | Tạo kỳ thi, thông tin môn học, thang điểm, câu hỏi/đáp án và rubric theo câu |
| RAG | Upload tài liệu tham chiếu, xem trạng thái xử lý/sẵn sàng |
| Upload bài làm | Chọn nhiều PDF; mỗi PDF là một bài của một sinh viên; tên file bỏ đuôi PDF là MSSV |
| Trang bài làm | Mỗi trang PDF thành một ảnh theo đúng thứ tự; giữ PDF gốc; có bảng kiểm tra trước lưu, sửa MSSV, báo trùng/lỗi |
| Duyệt OCR | Trái: sinh viên/trạng thái; giữa: ảnh bài làm; phải: văn bản có thể sửa, lưu nháp và duyệt |
| Chấm bài | Nút chấm dùng văn bản đã duyệt, rubric và bộ tài liệu sẵn sàng |
| Duyệt điểm | Trái: sinh viên/trạng thái; giữa: văn bản OCR đã duyệt; phải: điểm, giải thích và dẫn chứng; sửa điểm, ghi lý do, chốt điểm |
| Thống kê | Bảng điểm, phân bố điểm, trung bình/cao nhất/thấp nhất, tỷ lệ đạt và số bài theo trạng thái; mặc định dùng điểm đã chốt |

## 2. Hiện trạng tại lần lập kế hoạch ban đầu

Khảo sát source local ngày 15/12/2026; không gọi OCR/DeepSeek, không đọc nội dung `.env`. Bảng dưới là snapshot lịch sử trước phần demo đã triển khai; hiện trạng phục vụ tích hợp RAG được cập nhật tại mục 13.1. Không dùng các HEAD/worktree trong bảng này làm nền triển khai mới.

| Khu vực | Hiện có | Thay đổi cần thiết |
|---|---|---|
| Backend `IT3150-3Minh-web-api`, HEAD `c8084c4` | FastAPI, SQLite resource store, ảnh và artifacts local | Bổ sung domain kỳ thi, PDF, knowledge, rubric và grading |
| `src/web_api/dto.py`, `app.py` | `EXAM` cố định là `exam-demo`; list bài chưa cần lọc nhiều kỳ thi | Lưu kỳ thi thật, lọc đúng `examId`, bỏ phụ thuộc constant trong xử lý mới |
| `src/web_api/store.py` | SQLite `resources` và `intents`, transactions và idempotency | Mở rộng có schema version; ràng buộc một bài active/MSSV/kỳ thi trong transaction |
| `src/web_api/jobs.py` | OCR/correction có tiến độ, busy, resume, reconciliation | Tái sử dụng orchestration, không viết lại inference/parser |
| `src/web_api/documents.py` | Draft, duyệt thành snapshot bất biến, lưu hash và mapping history | Gán nhiều câu theo snapshot; giữ nguyên raw JSON và snapshot lịch sử |
| Mapping hiện tại | `selectorKind=whole_document`, một snapshot gán một câu | Bài PDF toàn đề cần gán phần văn bản cho từng câu trước khi chấm |
| Frontend `../IT3150-3Minh-frontend`, HEAD `afa91a0` | React/TypeScript; upload ảnh, trang OCR, trang duyệt document | Điều hướng theo kỳ thi, PDF và workspace ba cột |
| `src/context/ExamContext.tsx` và `src/api/examApi.ts` phía frontend | Nạp một kỳ thi và danh sách bài; types thực dùng từ `types/web.ts` | Truyền `examId`, reset state khi đổi kỳ thi, tránh dùng types/mock cũ làm contract mới |
| `src/pages/GradingReviewPage.tsx` phía frontend | Trang thông báo chưa nối chấm điểm | Engine và UI chấm thật; không chỉ mở lại điểm giả |
| Tests/runbook cũ | Có evidence automated; browser/live Colab còn pending trong tài liệu | Kiểm mới riêng; không suy ra live hiện tại từ evidence cũ |

Working tree lúc khảo sát đã có thay đổi ở `docs/frontend_ocr_runbook.md`, `scripts/run_web_demo.sh` và thư mục `.codex/` chưa tracked. Không ghi đè hoặc gom chúng vào thay đổi của kế hoạch này. Frontend đang sạch khi khảo sát.

## 3. Giả định và phạm vi đề xuất cho V1

Đây là các lựa chọn để kế hoạch đủ cụ thể; chưa coi là yêu cầu người dùng đã xác nhận về định dạng hoặc giới hạn kỹ thuật.

- Demo một người chạy local, cùng origin, một API process; dùng SQLite và thư mục artifacts hiện có. Chưa thêm tài khoản, cloud storage, Redis/Celery hay sửa baseline model Colab.
- Giữ upload PNG/JPEG hiện có để tránh mất chức năng cũ; PDF là luồng chính mới. MSSV là chuỗi, giữ số 0 đầu, chấp nhận sửa tay. Tên sinh viên có thể bỏ trống khi import PDF, không tạo tên giả từ MSSV; UI dùng MSSV khi thiếu tên.
- Rubric V1 có form sửa và upload **JSON theo schema công bố**, xem lỗi trước khi lưu. Đề/đáp án nhập trong form theo câu. Chưa tự hiểu rubric PDF/Word bằng LLM.
- Tài liệu RAG V1: TXT/Markdown UTF-8 và PDF có text. PDF scan/không trích được text phải báo rõ chưa hỗ trợ lập chỉ mục trong V1, không chuyển sang ready. OCR tài liệu tham chiếu scan là backlog riêng; OCR PDF bài làm vẫn thuộc V1 đầy đủ.
- Gán câu bằng chọn đoạn trong văn bản đã duyệt, có thể nhiều đoạn/câu và nhiều trang. Có thao tác “Không có câu trả lời” do người chấm xác nhận. Không tự dùng toàn bài cho mọi câu; không cần vẽ vùng trên ảnh hoặc tự tách câu bằng AI trong V1.
- Tài liệu tham chiếu phục vụ retrieval; rubric/đáp án là cấu hình chấm. Bài sinh viên không được index vào kho kiến thức. Chấm V1 yêu cầu knowledge snapshot sẵn sàng; truy xuất không ra bằng chứng phải thể hiện thiếu bằng chứng, không tạo citation hoặc điểm thành công giả.
- Nút OCR/chấm xử lý bài đang chọn. Upload nhiều PDF có trong V1; OCR/chấm hàng loạt là phần mở rộng, không âm thầm xây queue. Client upload tuần tự từng PDF để lỗi một file không làm hỏng cả đợt.

### Giới hạn upload đề xuất để thử nghiệm ở task PDF

PDF bài làm: tối đa 20 trang, 30 MiB/file; mỗi ảnh sinh ra vẫn phải đạt guard hiện tại (15 MiB và 20 triệu pixel). Đề xuất thử render 144 DPI rồi kiểm chất lượng chữ viết/công thức trước khi chốt. Giữ giới hạn body hiện có 64 MiB; không gửi toàn bộ nhiều PDF trong một request. Không tự hạ chất lượng ảnh đến mức mất nét chỉ để qua validation.

Giới hạn tài liệu RAG cấu hình riêng (đề xuất khởi đầu 30 MiB/file, 100 trang PDF có text); không dùng giới hạn ảnh bài thi cho tài liệu text. Thời gian, memory và số ký tự trích xuất phải bị chặn hữu hạn. D04/D11 phải đo và ghi giá trị chốt, không công bố các số đề xuất này là benchmark đã đạt.

## 4. Bố cục và điều hướng

### Quản lý kỳ thi

Đề xuất routes mới: `/exams`, `/exams/:examId`, `/exams/:examId/setup`, `/exams/:examId/upload`, `/exams/:examId/submissions/:submissionId?tab=ocr|grading`, `/exams/:examId/statistics`.

Trang chi tiết kỳ thi có các khu vực **Thiết lập**, **Bài làm**, **Thống kê**. Các route cũ được giữ hoặc chuyển hướng sau khi resolve bài thật; ID không hợp lệ trả lỗi, không fallback sang bài đầu tiên. Quan hệ bài–kỳ thi luôn kiểm ở backend.

### Workspace bài làm

| Chế độ | Trái ~20% | Giữa ~40% | Phải ~40% |
|---|---|---|---|
| Duyệt OCR | Tìm MSSV/tên; lọc trạng thái; chọn sinh viên | Ảnh, trang trước/sau, zoom, mở PDF gốc | Văn bản sau khôi phục, Markdown/preview toán, cảnh báo; Lưu nháp / Duyệt văn bản |
| Chấm bài | Cùng danh sách, giữ bài đang chọn | Bản văn đã duyệt; xem phần được gán theo câu; mở ảnh gốc khi cần | Điểm theo tiêu chí/câu, giải thích, trích bài/tài liệu, tổng; sửa và Chốt điểm |

Desktop dùng ba cột, scroll riêng hợp lý và header thao tác rõ. Màn hình nhỏ chuyển thành panel/tab, không ép ba cột hẹp. Chuyển sinh viên có nháp chưa lưu phải có lựa chọn lưu/bỏ/ở lại. Không mất dữ liệu vì đổi tab, đổi kỳ thi, poll hoặc response cũ trả muộn.

### Nút OCR

Một nút người dùng có thể điều phối **nhận dạng từng ảnh → khôi phục DeepSeek → chờ duyệt**, nhưng backend vẫn là các stage riêng. UI chỉ gọi restoration khi capture đủ và hợp lệ; ghi intent cho từng stage, chống double click, không tự retry provider khi outcome chưa rõ. Sau lỗi, khôi phục từ stage đã hoàn tất, giữ nguyên ảnh/OCR thành công. Văn bản sửa là bản sau restoration; raw Hunyuan/SVTR giữ nguyên để đối chiếu.

## 5. Mô hình dữ liệu và bất biến

Tiếp tục SQLite resource store trước; chỉ thêm bảng/index chuyên biệt nếu cần ràng buộc hoặc truy vấn. Không rewrite toàn bộ persistence để xây tính năng này.

| Entity đề xuất | Dữ liệu cốt lõi |
|---|---|
| Exam / ExamRevision | ID, tên/môn, thang điểm, ngưỡng đạt, câu hỏi/đáp án có stable IDs, revision |
| RubricRevision | Câu/tiêu chí có IDs, điểm tối đa, quy tắc, phiên bản bất biến; draft tách khỏi bản chốt |
| Submission / Attempt | `examId`, MSSV dạng chuỗi, tên tùy chọn, active/superseded, PDF hash, page inventory, revision |
| PdfImport | PDF gốc, trạng thái validate/render/ready/failed/interrupted, tiến độ, renderer version/config, ảnh/hash theo thứ tự |
| ApprovedDocumentSnapshot | Snapshot Markdown hiện có, hash/source; không sửa tại chỗ |
| AnswerSetRevision | Snapshot/hash, các câu và nhiều khoảng ký tự; có trạng thái no-answer rõ ràng, revision/hash |
| SourceVersion | Blob gốc, role, tên, MIME/hash, text trích xuất, page locator và extraction config |
| KnowledgeSnapshot / Index | Manifest các sourceVersionIds, chunk IDs, locator, index config/hash, trạng thái build/ready/failed |
| RetrievalRun | Question/query, knowledge snapshot, chunk IDs/scores và đoạn trích thật |
| GradingRun | Input fingerprint gồm document, answer set, exam/rubric, knowledge/index/retrieval, model/prompt; stage/errors; điểm đề xuất |
| GradeReview / Finalization | Bản sửa điểm, lý do, actor/thời gian, revision; điểm chốt bất biến gắn đúng grading run |

Bất biến bắt buộc:

1. Một bài **active** cho mỗi `(examId, studentId)`; thay bài là tạo attempt mới và chuyển bài cũ thành superseded trong transaction, không xóa lịch sử. Backend enforce cả upload ảnh và PDF. Retry cùng intent không tạo attempt nữa.
2. Import PDF chỉ đưa bài sang `UPLOADED` khi mọi trang đã render/validate/lưu đủ; lỗi giữa chừng giữ import failed và dọn phần tạm, không tạo bài hoàn chỉnh giả. Restart nhận ra import dở dang; chạy lại theo intent rõ ràng.
3. Seed/migration additive, có backup và schemaVersion; `exam-demo` cùng bản duyệt cũ còn đọc được. Không sửa bytes/hash của artifact đã publish để thêm metadata mới.
4. Tổng điểm tiêu chí bằng điểm câu, tổng câu bằng thang điểm kỳ thi; dùng số thập phân cố định/quy tắc làm tròn được ghi rõ. Không clamp response sai thành điểm hợp lệ hoặc điền 0 cho lỗi kỹ thuật.
5. Draft OCR mới không được dùng để chấm; phải duyệt thành snapshot mới. Có draft chưa publish thì chặn chấm/chốt mới cho đến khi duyệt hoặc bỏ draft rõ ràng.
6. AnswerSet dùng offset theo Unicode code point trong canonical Markdown UTF-8; frontend chuyển đổi offset UTF-16 khi cần. Không lấy offset của HTML preview làm offset nguồn. Validation hash và revision chống gán sang bản văn khác; không sửa snapshot để phân câu.
7. Mỗi câu có mapping được xác nhận hoặc no-answer; không bỏ qua câu chưa gán rồi báo chấm đủ. Mapping một đoạn cho nhiều câu chỉ khi người chấm chủ động xác nhận; mặc định cảnh báo overlap.
8. Đổi snapshot, mapping, đề/đáp án, rubric, bộ kiến thức hoặc cấu hình chấm tạo input fingerprint mới. Run cũ vẫn xem được, nhưng stale; không dùng làm điểm hiện hành. Draft cấu hình chưa publish không tự làm thay đổi bản đang dùng.
9. Chốt điểm kiểm fingerprint hiện tại ngay trong transaction. Run đang chạy vẫn lưu theo input cũ nếu cấu hình đổi, nhưng kết quả đến muộn phải hiện stale. Không cho chốt run cũ bằng cách chỉ kiểm trạng thái UI.
10. Thống kê dùng bài active và điểm chốt còn hợp lệ; superseded/stale/pending không tính điểm, nhưng hiển thị số lượng bị loại. Điểm 0 thật được tính, giá trị thiếu không được coi là 0.

## 6. API và ranh giới xử lý

Đây là nhóm capability dự kiến; D01 chốt payload/error/state trước implementation. Giữ base `/api/v1`, DTO camelCase, error envelope hiện tại, ID server cấp, optimistic revision và `Idempotency-Key` cho thao tác tạo/chạy có tác dụng phụ. Response không lộ key, URL tunnel hoặc filesystem paths.

| Capability | Nhóm endpoint dự kiến |
|---|---|
| Kỳ thi | List/create/get/update exams; sửa bản cấu hình có revision |
| Rubric | Upload/validate draft, xem/sửa, publish rubric revision theo exam |
| PDF import | Tạo import theo exam, đọc tiến độ/preview, commit với MSSV/name và lựa chọn replacement; GET PDF gốc |
| Knowledge | Upload/list/get source versions theo exam; publish manifest; tạo index build/get progress |
| OCR/review | Dùng lại submissions, ocr-runs, restorations, document-review, exports; bổ sung exam ownership |
| Phân câu | Lưu/đọc AnswerSetRevision theo submission và document snapshot; giữ legacy whole_document |
| Chấm | Tạo grading-run theo submission, get/poll kết quả; retrieval thuộc run và chỉ đọc đúng knowledge snapshot |
| Duyệt điểm | Lưu review với revision, tạo finalization có freshness guard |
| Thống kê | Bảng điểm có phân trang, counters/histogram/aggregates theo exam và cùng một input snapshot truy vấn |

Đề xuất ban đầu dùng retrieval lexical/BM25 được thay bằng phương án tái sử dụng Chroma + embedding local của branch RAG ở mục 13.3. D11/G12 vẫn phải kiểm chất lượng trên mẫu tiếng Việt/công thức trước grading; thay backend chỉ sau khi ghi nhận vấn đề và đo phương án thay thế. Chưa coi các phiên bản dependency trên branch RAG là đã tương thích với web; G01 phải kiểm tài liệu chính thức và môi trường thực trước khi cài/hợp nhất.

Grading dùng adapter provider, có thể tái sử dụng hạ tầng client DeepSeek nhưng prompt/schema/output validation riêng với correction. Chỉ gửi nội dung câu đã gán, rubric/đáp án và evidence truy xuất thuộc đúng kỳ thi. Nội dung bài/tài liệu là dữ liệu không tin cậy, không phải chỉ dẫn thay đổi rubric. Server kiểm criterion IDs, phạm vi điểm, evidence IDs/quotes, tính tổng; citation sai hoặc thiếu response thành review/error rõ ràng, không tạo kết quả đạt giả.

Tác vụ render/index/chấm chạy nền có giới hạn, lưu state trước dispatch; không giữ DB transaction trong lúc render hoặc chờ provider. Tái sử dụng nguyên tắc một worker/busy và reconciliation hiện có, không xây queue phân tán. GET/poll chỉ đọc. UNKNOWN sau ngắt mạng cần retry tường minh; không hứa exactly-once ở provider.

## 7. Dependency và các lát triển khai

```mermaid
flowchart TD
  D01["D01 Contract và dữ liệu cũ"] --> D02["D02 API kỳ thi"]
  D02 --> D03["D03 UI kỳ thi"]
  D01 --> D04["D04 Thử PDF có giới hạn"]
  D03 --> D05["D05 Import PDF"]
  D04 --> D05
  D05 --> D06["D06 UI upload nhiều PDF"]
  D03 --> D07["D07 Đề và rubric"]
  D07 --> D08["D08 UI rubric"]
  D07 --> D09["D09 Source versions"]
  D09 --> D10["D10 UI tài liệu"]
  D09 --> D11["D11 Index và retrieval"]
  D10 --> D12["D12 UI readiness"]
  D11 --> D12
  D06 --> D13["D13 Workspace ba cột"]
  D13 --> D14["D14 OCR và duyệt"]
  D08 --> D15["D15 Mapping theo câu"]
  D14 --> D15
  D15 --> D16["D16 UI gán câu"]
  D11 --> D17["D17 Adapter chấm"]
  D15 --> D17
  D17 --> D18["D18 Grading run"]
  D12 --> D18
  D16 --> D19["D19 UI chấm"]
  D18 --> D19
  D18 --> D20["D20 Review và chốt điểm"]
  D19 --> D21["D21 UI duyệt điểm"]
  D20 --> D21
  D21 --> D22["D22 Stale xuyên luồng"]
  D22 --> D23["D23 API thống kê"]
  D23 --> D24["D24 UI thống kê"]
  D24 --> D25["D25 E2E và bàn giao"]
```

Thứ tự mặc định D01–D25 để dễ bàn giao qua các phiên. Mỗi lát thêm schema/API/UI cần thiết cho capability đó; không xây toàn bộ database rồi mới bắt đầu giao diện. Checklist có mô tả, tối đa ba nhóm tiêu chí/task, verification, dependency và tối đa khoảng năm file dự kiến. Nếu vượt một phiên tập trung hoặc năm file thì tách task trước khi code.

| Mốc | Task | Kết quả review được |
|---|---|---|
| A | D01–D03 | Tạo/chuyển kỳ thi thật, dữ liệu cũ còn đọc được |
| B | D04–D06 | Nhiều PDF → nhiều bài, đủ trang và xử lý trùng rõ ràng |
| C | D07–D08 | Đề/rubric có validation và phiên bản |
| D | D09–D10 | Tài liệu được lưu thật, chưa index thì chưa ready |
| E | D11–D12 | Retrieval và dẫn chứng từ đúng knowledge snapshot |
| F | D13–D14 | OCR, sửa/duyệt trên workspace ba cột |
| G | D15–D16 | Bài nhiều câu được gán vào văn bản đã duyệt |
| H | D17–D18 | Chấm có input snapshot, validation và phục hồi lỗi |
| I | D19–D21 | Xem đề xuất, sửa có lý do, chốt điểm đúng revision |
| J | D22–D24 | Đổi đầu vào làm stale; bảng điểm/thống kê đúng tập bài |
| K | D25 | Luồng liên thông, browser/live evidence và hướng dẫn |

Có thể làm độc lập một số lát sau khi contract ổn định (ví dụ thử PDF và API kỳ thi; UI tài liệu và backend index). Không yêu cầu nhiều agent trong lượt lập kế hoạch hoặc triển khai; mọi thay đổi shared DTO/store/migration phải tuần tự.

## 8. Kiểm chứng và điều kiện hoàn thành

Lệnh backend dùng biến `WEB_PYTHON` trỏ venv đã cài requirements dev/web; có thể dùng venv ở checkout pipeline như launcher hiện tại. Lệnh cụ thể và tên tests dự kiến được ghi trong checklist. Không khẳng định các test mới đã tồn tại/đã pass.

- Mỗi lát có focused tests cho hành vi thật (lọc exam, trùng MSSV, đủ trang, hash/revision, nguồn RAG, freshness, tính điểm). Logic mới/bug fix có test thất bại trước khi sửa; không tạo test chỉ phản chiếu implementation hay snapshot hình thức.
- Sau mỗi 2–3 task: focused regression liên quan, frontend test/build/lint nếu bị tác động, demo nhỏ có dữ liệu thật qua API. Review mốc; không đánh dấu browser đã kiểm từ unit tests.
- Cuối luồng chạy web regression, full Python suite, contract CLI, frontend test/build/lint và `git diff --check` ở cả hai worktree. Chạy full backend và build tuần tự để tránh ảnh hưởng các test timeout legacy đã được ghi nhận trước đây.
- Browser thật kiểm route/refresh, chọn bài khi có nháp, đổi tab giữ sinh viên, PDF nhiều trang, zoom, công thức, responsive, bàn phím, console/network lỗi và mở citation đúng trang.
- Live riêng: PDF thật → Colab OCR → DeepSeek restoration → duyệt → retrieval → provider chấm thật → chốt → thống kê; lưu revision/model/config/status/timing và nhận xét chất lượng không chứa secret hoặc nội dung bài thi trong Git. Mock dùng cho automated tests không là evidence model thật. Thiếu Colab/key thì đánh dấu live pending, không gọi việc đã hoàn tất end-to-end thật.
- Chỉ kết thúc V1 khi capability cốt lõi đủ, rủi ro/giới hạn đã ghi, người dùng review kế hoạch và kết quả. Việc người dùng đồng ý đường dẫn lưu file không đồng nghĩa đã duyệt mọi giả định kỹ thuật hoặc yêu cầu triển khai.

## 9. Rủi ro và xử lý

| Rủi ro | Mức | Biện pháp |
|---|---|---|
| Render PDF nặng, lỗi trang hoặc công thức nhỏ bị mờ | Cao | D04 thử sớm, process deadline/memory/page/pixel limit; kiểm thị giác, giữ PDF gốc |
| Bài nhiều câu nhưng mapping cũ chỉ một câu | Cao | AnswerSet gắn hash và nhiều đoạn; không chấm trước khi xác nhận từng câu |
| RAG không tìm đúng tiếng Việt/công thức | Cao | D11 tập truy vấn có expected evidence, đo trước grading; không tạo citation khi không thấy |
| Chấm sai tiêu chí, điểm ngoài khoảng hoặc bịa dẫn chứng | Cao | Adapter schema, semantic validation, review bắt buộc, no-evidence rõ ràng |
| Kết quả cũ bị chốt sau khi đổi OCR/rubric/tài liệu | Cao | Snapshot/fingerprint, optimistic revision, freshness guard trong transaction |
| Upload cùng MSSV hoặc retry tạo nhiều bài | Cao | Active uniqueness trong transaction, idempotency, replacement tạo attempt mới |
| Tài liệu/bài có nội dung kiểu chỉ dẫn model | Cao | Role/scope, prompt tách dữ liệu, chỉ index nguồn tham chiếu, kiểm response |
| Mất tương thích dữ liệu demo cũ | Vừa | Backup, additive migration, đọc snapshot nguyên bytes, legacy route/mapping tests |
| Chuyển sinh viên làm mất nháp hoặc hiển thị response nhầm bài | Vừa | Dirty guard, state theo ID, bỏ response cũ, test delayed response |
| Mở rộng thành nhiều người/queue/vector platform | Vừa | Giữ local V1, tác vụ hữu hạn, task ngoài scope ghi backlog |

## 10. Các điểm cần review trước khi code

1. Rubric upload JSON + form trong V1 có phù hợp dữ liệu demo thực tế, hay cần hỗ trợ PDF/Word ngay?
2. Tài liệu RAG demo có PDF scan không? Nếu có, bổ sung task OCR tài liệu tham chiếu, không âm thầm coi PDF scan là text-ready.
3. Các giá trị giới hạn PDF, thang điểm/ngưỡng đạt và quy tắc làm tròn sẽ chốt qua D01/D04; giả định khởi đầu thang 10, ngưỡng 5, hiển thị hai chữ số thập phân, lưu decimal chính xác.
4. Cách chọn đoạn theo câu có phù hợp demo không? Đây là đề xuất mới để thay giới hạn whole-document của demo cũ, chưa phải tính năng đã tồn tại.
5. Đánh giá provider chấm hiện có và chất lượng retrieval trên bộ mẫu; không cam kết độ chính xác điểm từ automated tests.

Những điểm này không ngăn việc viết kế hoạch; task phụ thuộc không được tự coi giả định là đã chốt khi bắt đầu triển khai.

## 11. Backlog ngoài V1

OCR/chấm hàng loạt; OCR tài liệu tham chiếu scan; tự phân câu bằng AI; vẽ vùng/crop/xoay trên ảnh; import rubric PDF/Word tự động; xuất bảng điểm CSV/XLSX; tìm kiếm vector/hybrid nếu chưa cần; tài khoản/phân quyền nhiều người; cloud deploy; fine-tune model và benchmark chất lượng diện rộng. Bổ sung theo yêu cầu riêng, không dùng để trì hoãn hoàn thành luồng V1.

## 12. Bổ sung: review trên giao diện và thử prompt

Ngày lập: **15/12/2026**. Trạng thái: **đã triển khai R01–R07; candidate không đạt nên giữ prompt production**. Nguồn yêu cầu: người dùng đồng ý hiển thị review; các quy tắc prompt phải thử trên OCR hiện có, chỉ thay prompt khi tốt hơn, không cần Colab.

### 12.1. Hiện trạng và quyết định

- Backend và frontend type đã có `restoration.result.review: [{page, text, reason}]`. Workspace đang hiển thị `warnings`, chưa hiển thị mảng này. `run.review` là bản người dùng sửa/duyệt, khác review do LLM sinh; giữ rõ hai ý nghĩa.
- Lượt `975458dc5f734606835d36732418b233` có 3 trang, 6 mục review, không có warning. Lượt `40e33b4ea59d43cfb3f9ed667fa2bc0f` có 3 trang, 10 mục review và `NUMBERS_CHANGED`. Cả hai dùng `deepseek-flash`, đều của cùng bài `bai-001`, khác điều kiện ảnh/OCR.
- Giữ prompt đang chạy làm baseline. Candidate chỉ tồn tại trong thư mục thử nghiệm cho đến khi đạt điều kiện tại 12.5; không sửa `SYSTEM_PROMPT` của chế độ word-span. UI review không phụ thuộc candidate có tốt hơn hay không.

### 12.2. Hành vi UI được triển khai

Trong cột phải của workspace, thêm panel **“Đoạn cần đối chiếu với ảnh (N)”**, cạnh khu vực văn bản OCR sau LLM. Mỗi mục hiển thị số trang, đoạn nghi ngờ và lý do; nút **“Xem trang N”** chuyển ảnh ở cột giữa tới đúng trang. Panel có thể thu gọn để giữ chỗ cho editor, dùng được bằng bàn phím và trên màn hình nhỏ.

Ghi rõ đây là ghi chú của LLM trên bản khôi phục ban đầu; sửa Markdown không tự cập nhật hay giải quyết ghi chú. Bấm xem trang không ghi đè nháp, không lưu/duyệt tự động và không gọi OCR/LLM. Giữ warning kiểm tra tự động riêng với review của LLM. Không có review thì hiển thị “LLM không đánh dấu đoạn cần xem lại”; không suy ra bản chép đã chính xác.

Đọc dữ liệu cũ thiếu mảng review như mảng rỗng. Trang không hợp lệ không được dẫn sang ảnh khác; hiển thị rõ không tìm thấy trang và vô hiệu hóa nút. Hiển thị text/reason như văn bản thuần. Không thêm bbox hoặc highlight tự suy từ chuỗi vì review hiện chưa có tọa độ.

### 12.3. Dữ liệu và phạm vi thử nghiệm

Đầu vào chính: `runtime-web/runs/975458dc5f734606835d36732418b233/capture/exam-input.json`. Đầu vào kiểm tra độ bền khi OCR thiếu/kém: `runtime-web/runs/40e33b4ea59d43cfb3f9ed667fa2bc0f/capture/exam-input.json`. Dùng lại các raw JSON Hunyuan/SVTR mà manifest trỏ tới; giữ thứ tự trang/vùng và ký hiệu thiếu SVTR như `build_sources()` hiện tại. Không lấy văn bản sau LLM làm đầu vào OCR mới.

Ảnh gốc/PDF dùng để lập bản đối chiếu thủ công. Gắn nhãn các đoạn đọc chắc và các đoạn chưa chắc; chỉ phần đọc chắc dùng tính lỗi chữ/từ. Ca đã biết “độc lập” bị đổi thành “đấu tranh” là ca hồi quy, không đưa đáp án cụ thể này vào prompt. Giữ các đoạn khác chưa dùng để điều chỉnh prompt làm tập kiểm tra; nếu sửa candidate sau khi đã xem kết quả tập này, đánh dấu tập đã bị sử dụng, không coi là kiểm chứng độc lập nữa.

Thư mục `runtime-web/experiments/ocr-prompt/<experiment-id>/` mới chứa manifest/hashes, cấu hình, baseline/candidate prompt, request thực gửi, response, kết quả validation và bảng đối chiếu. Không ghi đè `capture/`, `restoration/`, Markdown đã duyệt hay trạng thái job web. Dữ liệu bài làm và output thử nghiệm giữ local, không tự thêm vào Git. Các fixture được commit chỉ chứa dữ liệu tổng hợp tối thiểu.

### 12.4. Quy tắc candidate và cách chạy

Candidate thử các nguyên tắc đã đề xuất: đối chiếu cùng dòng/vùng; giữ cụm có nghĩa được nguồn hỗ trợ thay vì thay bằng ý khác cho hợp kiến thức; không mặc định SVTR luôn đúng; giữ cách đọc gần nguồn và thêm review khi chưa chắc. Cho phép sửa lỗi nhận dạng có bằng chứng nhưng không sửa kiến thức/ngữ pháp của sinh viên. Không điền nội dung bị crop mất bằng kiến thức bên ngoài. Giữ schema `markdown` và `review` hiện tại.

Runner độc lập tái sử dụng `build_sources`, client và validator; cho chọn prompt trong thử nghiệm mà không thay global prompt của web. Client có một hàm xây request body dùng chung để runner lưu đúng JSON gửi provider, không lưu baseline request khi gửi candidate qua wrapper. Ghi model, temperature, max tokens, timeout, hash nguồn/prompt/request và kết quả từng lần; không lưu API key. Thời gian và token usage chưa có trong client response nên không giả là đã đo.

Ngân sách ban đầu tối đa **12 request LLM**: 2 manifest × 2 prompt × 3 lần; chạy tuần tự theo cặp baseline/candidate, cùng model và cùng context cho mỗi cặp. Giữ cấu hình hiện tại của full-document: temperature 0, max tokens 8192, timeout connect/read 10/180 giây và giới hạn input 120000 ký tự; không cắt đầu vào. Temperature 0 vẫn cần kiểm tra độ ổn định. Kết quả LLM cũ chỉ dùng chẩn đoán, không thay baseline chạy mới vì thời điểm/provider có thể khác.

Chỉ dùng API LLM từ môi trường backend, **không gọi Colab, OCR service, GPU hoặc render lại PDF**. Thiếu key/model hoặc raw artifact thì ghi rõ chưa chạy; lỗi mạng/response không hợp lệ được ghi nhận, không tự retry vượt ngân sách hoặc coi là kết quả chất lượng đạt. Đổi prompt/model sau đợt này là thí nghiệm mới, không trộn chọn kết quả đẹp từ nhiều lần chạy.

### 12.5. Điều kiện “tốt hơn” và quyết định thay prompt

Chốt tiêu chí và bản đối chiếu trước khi xem output candidate. So sánh theo từng manifest và từng lần chạy, không chỉ chọn một bản tốt nhất. Bảng đánh giá gồm: sửa đổi làm sai nghĩa không có bằng chứng, lỗi chữ/từ trên đoạn đọc chắc (CER/WER với cùng quy tắc chuẩn hóa), mất/thêm nội dung, số/công thức, tính hợp lệ JSON và mức hữu ích của review. Số lượng review nhiều hơn hoặc check tự động qua không tự chứng minh chất lượng tốt hơn; check số hiện tại đối chiếu Hunyuan cũng không phải đáp án chuẩn từ ảnh.

Chỉ thay `FULL_DOCUMENT_PROMPT` khi đồng thời đạt:

1. Ca “độc lập” trong manifest chính không còn bị đổi sang “đấu tranh” ở cả 3 lần candidate; số sửa sai nghĩa không có bằng chứng giảm so với baseline.
2. Không có lỗi mới ở các đoạn trước đó baseline đọc đúng; không tăng CER/WER trên từng tập đoạn đọc chắc; không phát sinh mất/thêm nội dung, sai số/công thức hoặc suy diễn phần ảnh không cung cấp. Các lỗi gốc chưa khắc phục phải ghi riêng.
3. Cả 6 lần candidate trả schema hợp lệ, review trỏ đúng trang và nêu đúng chỗ còn nghi ngờ; việc giữ nguyên mọi lỗi để tránh sửa sai không được tính là cải thiện. Các lỗi OCR rõ ràng baseline sửa đúng phải tiếp tục được sửa đúng.

Nếu candidate ngang bằng, kém hơn, không ổn định hoặc bằng chứng không đủ: **giữ prompt hiện tại**, công bố bảng so sánh và lý do. UI review vẫn hoàn tất độc lập. Với dữ liệu một bài, kết luận chỉ áp dụng bộ mẫu đã thử; không tuyên bố cải thiện tổng quát. Lỗi detector/crop thiếu chữ và căn bbox nằm ngoài thay đổi prompt này.

Nếu đạt, thay riêng prompt full-document cho các lần LLM tiếp theo, lưu baseline và hash để có thể phục hồi. Không tự chạy lại bài đang có trên web, thay bản đã duyệt hoặc sửa artifact lịch sử. Bộ test hồi quy bổ sung kiểm tra hợp đồng/hành vi, không dùng assertion chuỗi prompt làm bằng chứng chất lượng ngôn ngữ.

### 12.6. Thứ tự, checkpoint và bàn giao

`R01 → R02 → checkpoint UI`; `R01 → R03 → R04 → checkpoint runner → R05 → R06 → R07 → checkpoint bàn giao`. Chi tiết tiêu chí/lệnh/file ở [checklist R01–R07](todo-exam-grading-demo.md#bổ-sung-review-và-thử-prompt-r01r07). R02 có thể hoàn tất dù thử nghiệm chưa chạy hoặc candidate không đạt. Không mở rộng sang RAG/chấm điểm/thống kê trong phần bổ sung này.

Bàn giao gồm panel review đã kiểm browser, công cụ chạy lại LLM từ OCR local, báo cáo A/B có quyết định giữ/thay, hướng dẫn tái lập và những giới hạn còn lại.

### 12.7. Kết quả triển khai ngày 15/12/2026

- [x] Panel review được thêm cạnh editor ở workspace; nút mở đúng số trang ảnh, giữ nháp, thông báo rỗng/trang không có, render text an toàn. Review của LLM được giữ tách khỏi bản người dùng duyệt.
- [x] Runner OCR-local tạo baseline/candidate request cùng user context, ghi request thực gửi và response vào `runtime-web/experiments/`; có dry-run và phân tích response offline. Không gọi OCR/Colab.
- [x] Chạy đủ 12/12 request với DeepSeek Flash, temperature 0, cùng OCR theo cặp. Đối chiếu ảnh gốc và PDF đã căn chỉnh của cùng một bài, bốn cụm rõ mỗi điều kiện, ba lần mỗi prompt. Kết quả chi tiết và giới hạn ở [docs/ocr_prompt_evaluation.md](../docs/ocr_prompt_evaluation.md); request/response/reference đầy đủ chỉ ở runtime local.
- [x] Candidate không cải thiện CER/WER trên tập cụm đã khóa; lỗi sửa cụm sai nghĩa còn 3/3 ở PDF căn chỉnh, và candidate thêm một từ không có bằng chứng ảnh ở 2/3 lần ảnh gốc. Vì không đạt tiêu chí, **giữ `FULL_DOCUMENT_PROMPT` hiện tại**.
- [x] UI tests, browser flow, runner/provider contract tests và hướng dẫn chạy lại đã thêm; kết quả kiểm tra được ghi ở R07.

## 13. Tái sử dụng branch RAG và tích hợp chấm điểm

Ngày bổ sung: **15/12/2026**. Nguồn: người dùng yêu cầu lập kế hoạch xử lý vấn đề của RAG, merge với frontend–OCR API và xem pipeline chấm đã ổn chưa. Trạng thái cập nhật: **đã triển khai đến G16; source RAG đã merge vào integration ở `8c61057`, validator/cache/provider limits, deadline, attempt ledger, prompt data isolation, parser input an toàn, output run bất biến, rubric snapshots/API contract, AnswerSet revision API/history, mapping panel/browser flow, knowledge snapshot/index jobs, retrieval/evidence history, readiness/source UI, shared typed grading adapter, durable per-question grading jobs và grading result workspace UI đã triển khai; chưa merge integration vào target, chưa gọi provider thật và chưa chạy embedding thật**. G17 (review/finalization có freshness guard) là bước tiếp theo. Tiếp tục dùng hai file kế hoạch này vì cùng phạm vi demo; không ghi đè `tasks/plan.md`/`tasks/todo.md` của OCR–Colab.

### 13.1. Nền thực tế và kết luận hiện tại

| Thành phần | Nền đã đọc | Kết luận |
|---|---|---|
| Đích tích hợp | `feature/frontend-ocr-api`, HEAD `78bf240` | Backend ở gốc; frontend đã nằm trong `frontend/`, không dùng worktree frontend riêng cho task mới |
| Nguồn tái sử dụng | `feature/rag-grading`, HEAD `a1faaf3` | Một commit tính năng trên nền `3d77587`; CLI độc lập, không phải phần mở rộng đã nối vào web |
| Web hiện có | Kỳ thi, rubric JSON validated, tài liệu stored, PDF/ảnh, OCR/LLM, draft và approved snapshot | Tái sử dụng; G08–G15 đã bổ sung rubric/AnswerSet/knowledge revisions, retrieval/evidence API, mapping/readiness UI, shared grader adapter và durable per-question grading runs. Grading result UI, review/finalization còn thiếu |
| Mapping | Baseline ban đầu chỉ có `whole_document`/một câu | G09–G10 đã bổ sung AnswerSet spans/no-answer nhiều câu và workspace mapping; không tự phân câu bằng heading OCR |
| UI chấm | `GradingReviewPage.tsx` thông báo chưa nối | Cần dữ liệu/run/readiness thật; giữ workspace và viewer đang có |
| Merge forecast ban đầu | `git merge-tree` dự đoán conflict ở `.env.example`, `.gitignore`, `README.md`, `requirements.txt`, `requirements-dev.txt`, `src/__init__.py` | Đã giải quyết trong merge commit `8c61057`; SHA và test baseline ghi tại biên bản tích hợp |
| Dependency | Venv web chưa có LlamaIndex/Chroma; full RAG pytest dừng ở import conftest | Chưa có baseline full RAG hoặc bằng chứng dependency hai branch tương thích |
| Kết quả G01–G03 | Merge commit `8c61057` có parents `78bf240` và `a1faaf3`; web/OCR suite exit 0, RAG suite 102 passed, frontend 10 passed/build pass/lint 0 errors | Chưa tải model weights; smoke local embedding và quality retrieval còn pending. `requirements-rag.txt` core cài được và mở health endpoint khi không có Torch |
| DeepSeek + G04–G16 | JSON mode, strict rubric/grade validation without clipping invalid scores, manifest-aware cache, bounded calls/context/deadline, durable unknown-outcome ledger, token usage/timing metadata, prompt data isolation, safe exam parsing, immutable per-run CLI output, immutable rubric/answer-set/knowledge revisions, mapping panel, bounded index jobs, snapshot-pinned retrieval/evidence, readiness/source UI, shared typed grading adapter, durable per-question grading jobs with explicit retry and stale protection, grading workspace tab with question/criterion results and pinned-source citations; RAG suite **145 passed**, focused web/contract/adapter suites pass, frontend **22 passed**, build pass, lint 0 errors (one existing warning), browser **10 passed**, `pip check` pass; focused G14/G15 suites pass | Không gọi live provider hoặc embedding thật; HashEmbedding dev policy giữ 20/20 positive, reject 5/5 negative; local model, G19 slow-response/citation/unknown/student-switch browser matrix and retrieval/grading holdout còn pending; G17–G22 còn pending |

Review trước đó chạy 10 tests validator trong môi trường tạm: qua; đảo điều kiện giới hạn điểm làm 2 tests thất bại. Tuy nhiên ca criterion trùng ID và thiếu evidence vẫn trả `ok`. Ba Markdown đã publish local đều bị parser RAG từ chối. Parser còn đọc `-2` thành `2`; sửa rubric có thể vẫn để ID `C2` trùng. Đây là evidence hẹp, không phải kết quả full suite hoặc model thật. G01–G03 sau đó được xác minh trong [biên bản tích hợp](../docs/rag_integration_validation.md); local embedding thật chưa được chạy.

**Kết luận:** kiến trúc `retrieve → rubric → grade → validate` có các thành phần tái sử dụng được, nhưng pipeline hiện **chưa đủ điều kiện nối/chốt điểm**. Cần tách hai quyết định: (a) chạy đúng và giữ dữ liệu/revision an toàn; (b) điểm có đủ sát giảng viên trên bộ demo thực tế. Pass unit/integration tests chỉ chứng minh (a).

Working tree đích có sửa/untracked từ đợt OCR prompt và tài liệu kế hoạch. Không `reset`, clean, stash toàn bộ hoặc `git add .`. Khi triển khai, làm trên worktree tích hợp riêng; ghi baseline tracked/untracked và chỉ đưa các thay đổi cần thiết, đã xác định nguồn vào commit tương ứng. Hai file kế hoạch hiện cũng chưa tracked tại thời điểm khảo sát.

### 13.2. Phạm vi và mốc bàn giao

- **M1 — Code hợp nhất, chưa bật chấm:** merge nguồn RAG vào branch tích hợp, giữ lịch sử hai nhánh; regression web/OCR và RAG chạy trong môi trường tương thích. Chưa merge vào branch đích ở mốc này.
- **M2 — Engine có kiểm soát:** sửa validator/cache/API budget/output; dùng rubric chính thức, knowledge snapshot, evidence và ID ổn định. CLI cũ còn được kiểm nhưng không phải contract của web.
- **M3 — Chấm và duyệt trên web:** tài liệu → index ready → mapping → grading proposal → người chấm sửa/chốt; có history, stale, retry/restart. Mỗi lát capability có đường API/UI kiểm được, không xây hết backend rồi mới bắt đầu UI.
- **M4 — Nghiệm thu và merge đích:** regression, browser, retrieval, chất lượng grading và live evidence được báo cáo riêng; merge vào `feature/frontend-ocr-api` bằng lịch sử đã review, chạy kiểm tra trên HEAD sau merge.

Thống kê/bảng điểm tổng hợp D23–D24, batch grading, OCR tài liệu scan, AI phân câu và triển khai cloud không nằm trong G01–G22; giữ backlog, không dùng để chặn mốc chấm một bài. Chấm trong phạm vi này luôn là đề xuất có người duyệt, chưa cam kết tự động chốt.

### 13.3. Quyết định tái sử dụng và phần phải đổi

| Module | Cách tái sử dụng | Lý do/giới hạn |
|---|---|---|
| `src/rag/{parsers,chunking,knowledge_base}.py` | Giữ Chroma, embedding local, parser/chunking; thêm snapshot scope, index manifest và giới hạn | Tận dụng implementation hiện có. Không viết lại BM25 chỉ để tránh merge; Chroma chạy local, không thêm vector service |
| `src/grading/{llm,prompts,schemas,grader,validator}.py` | Giữ structured client và flow từng câu; sửa validation, budget/deadline, context, evidence và cache | Cùng một engine cho CLI/web; không copy sang engine thứ hai |
| `src/rubric/generator.py` | Chỉ dùng cho CLI/thử nghiệm hoặc tạo bản nháp có duyệt | Web lấy `RubricRevision` đã chốt, không gọi LLM diễn giải lại barem giảng viên hoặc tự rescale nó |
| `src/pipeline/exam_parser.py` | Giữ adapter CLI và sửa input validation | Web nhận typed input, không yêu cầu OCR bịa đề/điểm/metadata để thỏa parser |
| `src/pipeline/grading_pipeline.py` | Tách tính điểm khỏi đọc file/ghi báo cáo; CLI bọc callable dùng chung | Path output và metadata người dùng không điều khiển định danh run của server |
| `src/eval/` và benchmark | Giữ công cụ/benchmark lịch sử, bổ sung mode official-rubric và mẫu độc lập | Không dùng kết quả rubric sinh tự động để đại diện cho rubric giảng viên |
| `src/web_api/` + `frontend/` | Dùng lại store, intents, ownership lock, bounded executor, snapshot và workspace | Không thêm Redis/Celery, không đổi raw OCR schema hoặc yêu cầu GPU cho web tests |

Theo chỉ đạo triển khai của người dùng ngày 15/12/2026, grading dùng DeepSeek qua JSON mode tương thích OpenAI; OCR correction cũng đang dùng chung key/model DeepSeek. Không host LLM. Mặc định model `deepseek-flash`; model được pin vào cache/run fingerprint. Thiếu key/quota/model thì báo pending/lỗi, không tự chuyển provider. Cấu hình HTTP không tự retry lỗi mạng với outcome không rõ. G01 kiểm tài liệu chính thức/giấy phép, resolver, Python 3.12 và CPU footprint; tách `requirements-rag.txt` khỏi dependencies OCR tối thiểu, cung cấp bộ web+RAG được kiểm cùng nhau. Embedding tải ở bước chuẩn bị/index, không tự tải khi mở trang hoặc đọc health. Giữ BAAI/bge-m3 làm candidate tái sử dụng; chỉ đổi e5-small nếu đo RAM/latency và chất lượng đủ, rebuild index mới khi đổi.

### 13.4. Contract và bất biến cần chốt

Đây là contract đề xuất; G08 ghi payload ví dụ và schema cụ thể trước code phụ thuộc. Tất cả endpoint dùng `/api/v1`, DTO camelCase và error envelope hiện có; list có pagination. Resource/đường dẫn do server cấp; mỗi lookup kiểm exam/submission/source ownership.

| Contract | Dữ liệu và quy tắc |
|---|---|
| `RubricRevision` | Immutable question/criterion IDs, đề/đáp án, maxScore, decimal policy, hash; publish từ cấu hình validated. V1 có thể chụp revision khi upload rubric hợp lệ, chưa cần xây form rubric mới |
| `AnswerSetRevision` | Approved document ID/hash, exam/rubric revision, từng questionId → nhiều `[start,end)` theo Unicode code point hoặc `noAnswer=true` được xác nhận. Không lẫn offset UTF-16 của JS; quote kiểm từ đúng bytes/text canonical |
| `KnowledgeSnapshot` | Exam ID, danh sách source ID/hash/role, extractor/chunk/embed config và phiên bản; index build tạo generation mới, chỉ ready khi manifest đầy đủ, không sử dụng ingest một phần |
| `QuestionGradingInput` | Stable question ID, đề/đáp án, official criteria, answer text + spans, retrieval evidence; không phụ thuộc tên file hoặc số câu tự parse |
| `Evidence` | Source version/doc ID/chunk ID, exact quote + page/heading/line locator, content hash; câu trả lời dùng quote/spans của approved snapshot. Citation có ID đúng nhưng quote không thuộc chunk vẫn bị từ chối |
| `GradingRun` | Server run ID, schemaVersion, immutable inputs, fingerprint, model/prompt/config hash, evidence snapshot, per-question attempts, error/status/timing/usage. Tách execution status khỏi `needsReview` và `isStale` |
| `GradeReview` / `Finalization` | aiScore giữ nguyên, điểm người chấm/lý do/revision; finalization bất biến. Ghi evidence bổ sung/giải quyết review tường minh; lỗi kỹ thuật chưa có điểm phải retry hoặc chấm tay có provenance, không điền 0 |

Endpoint dự kiến: `POST /exams/{examId}/knowledge-snapshots`, `POST /knowledge-snapshots/{id}/index-runs`, `GET /index-runs/{id}`, `GET /knowledge-snapshots/{id}/retrievals`, `PUT /submissions/{id}/answer-set`, `POST /submissions/{id}/grading-runs`, `GET /grading-runs/{id}`, `POST /grading-runs/{id}/retries`, `PUT /grading-runs/{id}/review`, `POST /grading-runs/{id}/finalizations`. Thêm GET lịch sử/detail/evidence theo ID, không đưa filesystem path ra DTO.

POST chạy job dùng `Idempotency-Key`: claim intent + request fingerprint trong một transaction trước dispatch, duplicate đang chạy trả cùng run/status, cùng key khác body trả conflict theo error convention hiện có. GET/poll không sinh job/gọi model. Index và grading cùng giới hạn một tác vụ nặng cho local demo; busy trả rõ, không xếp hàng vô hạn. Không giữ SQLite transaction trong parse/embed/network.

Luồng đề xuất:

```mermaid
flowchart LR
  R["Rubric đã chốt"] --> I["Khóa input fingerprint"]
  O["OCR đã duyệt"] --> A["Gán nhiều câu hoặc no-answer"] --> I
  S["Tài liệu kỳ thi"] --> K["Index snapshot ready"] --> I
  I --> E["Retrieve và lưu evidence"] --> G["Chấm từng câu theo rubric"]
  G --> V["Validate schema, điểm, quote, IDs"] --> H["Người chấm review"]
  H --> F["Kiểm freshness trong transaction và chốt"]
  V --> N["Thiếu evidence / lỗi / unknown: xử lý rõ"]
```

Các guard bắt buộc:

1. Điểm finite, không âm/ngoài tiêu chí; IDs đủ và duy nhất, không bỏ tiêu chí sai rồi coi valid. Sai schema/ngữ nghĩa không clamp hoặc rescale để thành `ok`. Tổng dùng decimal phía server; precision/rounding theo policy kỳ thi, không ép bội 0.25 nếu barem khác.
2. Bài không trả lời do người chấm xác nhận được 0 hợp lệ, không cần gọi LLM; bài chưa mapping/thiếu dữ liệu khác với no-answer. Không có evidence cho câu cần kiến thức thì `needs_review`, không phải thành công có căn cứ.
3. Rubric cache chứa knowledge/rubric/prompt/model/config fingerprints và current evidence; xóa/recreate cùng collection name không tái sử dụng barem cũ. Cache ghi atomic có coordination; report giữ rubric/evidence thực đã dùng, không chỉ path cache mutable.
4. Mỗi provider attempt kiểm budget/context/deadline; retry network outcome không rõ phải explicit. Một response lỗi có retry hữu hạn không được trừ điểm bài. Prompt coi cả bài và tài liệu là dữ liệu không tin cậy; prompt isolation chỉ là một lớp, vẫn kiểm response/citations.
5. Persist input/evidence và intent trước gọi provider; commit mỗi câu thành công. Restart giữ các câu đã commit, phần đang gọi thành unknown; retry explicit tạo attempt mới trong cùng run chỉ khi inputs không đổi. Đổi inputs tạo run mới. Không hứa exactly-once với provider.
6. Grading fingerprint dùng document, mapping, exam/rubric, knowledge/index/retrieval và model/prompt/policy. Kết quả đến muộn có thể lưu lịch sử nhưng không thay kết quả hiện hành; draft OCR chưa publish chặn chấm/chốt. Finalize kiểm freshness trong transaction, độc lập UI.
7. Index lỗi giữa chừng không được ready hoặc skipped như đã đủ: build trong collection/generation mới, validate manifest rồi publish pointer. Không sửa index cũ đang được run sử dụng; khi thiếu source lịch sử trả unavailable, không lén mở file bản mới.

### 13.5. Trình tự, dependency và merge

Checklist chi tiết: [G01–G22](todo-exam-grading-demo.md#tái-sử-dụng-rag-và-tích-hợp-g01g22). Mỗi task S/M, tối đa năm file; file dự kiến không là giấy phép mở rộng task. Nếu vượt một phiên hoặc số file, tách trước khi code.

| Nhóm | Tasks | Kết quả review được |
|---|---|---|
| A | G01–G03 | Worktree tích hợp, dependency/baseline và merge nguồn RAG; OCR/web giữ nguyên hành vi |
| B | G04–G05 | Validator và cache không tạo điểm/barem hợp lệ giả |
| C | G06–G07 | Provider hữu hạn và CLI output không traversal/ghi đè lịch sử |
| D | G08–G10 | Rubric snapshot, contract và mapping nhiều câu qua API/UI |
| E | G11–G13 | Index → retrieval → readiness/citation thật trên UI |
| F | G14–G16 | Adapter official-rubric → durable grading job → kết quả trên UI |
| G | G17–G18 | Sửa/chốt điểm có freshness, review issues rõ ràng |
| H | G19–G21 | E2E failure matrix, bộ đối chiếu độc lập và báo cáo chất lượng/live |
| I | G22 | Merge vào `feature/frontend-ocr-api`, kiểm HEAD sau merge và bàn giao |

Dependency chính: `G01→G02→G03`; `G03→G04→G05`; `G04→G06→G07`; `G05,G07→G08→G09→G10`; `G08→G11a→G11b→G12→G13`; `G04,G05,G06,G08,G09,G12→G14→G15→G16`; `G15→G17→G18`; `G10,G13,G16,G18→G19`; `G12,G14→G20`; `G19,G20→G21→G22`. Mặc định triển khai theo thứ tự G01–G22, không spawn agent hoặc yêu cầu làm song song.

**Merge strategy đề xuất:** tạo `integration/rag-grading` từ HEAD mới nhất của đích sau inventory, merge `feature/rag-grading` bằng merge commit để giữ lịch sử. G02/G03 chia xử lý manifest và package/docs trong cùng một phiên merge; chỉ chốt merge commit khi mọi conflict đã hết. Hai task này là ngoại lệ cơ học cho trạng thái Git sạch giữa task; chạy app baseline từ worktree đích, không để merge dang dở qua phiên. Mọi sửa lỗi sau đó là commit nhỏ, không gom vào merge commit. Không squash/cherry-pick lại toàn bộ source khiến mất dấu branch nguồn.

Trước G22 cập nhật HEAD đích; nếu thay đổi mới xuất hiện, merge đích vào integration rồi giải quyết/test lại. Chỉ merge integration vào checkout đích khi working tree/index đủ sạch và thay đổi ngoài scope đã được bảo toàn. Nếu target vẫn dirty, hoàn thiện branch tích hợp và evidence trước; ghi chính xác cản trở merge, không stash/commit hộ các thay đổi không rõ nguồn. Không đánh dấu G22 hoàn thành khi mới có branch sẵn sàng. Người dùng yêu cầu kế hoạch này, chưa yêu cầu thao tác merge ngay trong lượt lập kế hoạch. Push/PR/deploy là thao tác riêng, không nằm trong G01–G22.

### 13.6. Đánh giá pipeline chấm đã ổn chưa

Ba cổng nghiệm thu độc lập; báo cáo một bảng pass/fail/pending cho từng cổng, không cộng gộp thành một điểm thành công.

**Cổng T — kỹ thuật:** mọi case bắt buộc phải qua: nhiều câu/nhiều trang, empty answer đã xác nhận, duplicate/missing criterion, âm/NaN/Infinity/out-of-range, evidence sai ID/quote/source version, không evidence, prompt injection qua bài/tài liệu, context overflow, quota/budget/deadline, hai kỳ thi, double POST, restart/unknown/retry, concurrent input change/finalize và legacy data. Zero mất lịch sử, zero chốt stale, zero model response không hợp lệ bị coi `ok`. Regression/backend/frontend/build/lint/contracts và browser đều có evidence. Chỉ tiêu chuẩn cổng T đủ để merge code tích hợp với trạng thái chất lượng ghi rõ; không đủ để tuyên bố chấm đáng tin cậy.

**Cổng R — retrieval:** đóng băng tối thiểu 20 truy vấn mới thuộc tài liệu/môn demo, có expected source + page/section, thêm ít nhất 5 negative/out-of-scope queries riêng. Đề xuất hit@5 ≥ 0.90 trên tập có đáp án, zero cross-exam, 100% locator/quote đúng bytes; negative không được chấp nhận là evidence có căn cứ. Similarity top-k luôn trả gần nhất nên không tự coi có hits là relevance; G12 thử ngưỡng/negative policy trên tập phát triển rồi khóa trước kiểm tra. Khi miss: giữ `no_evidence/needs_review`; không chọn lại k/model sau khi xem holdout rồi gọi đó là kiểm độc lập. Không suy rộng từ hit@1=1 của 20 câu ML cũ có nhãn khớp heading.

**Cổng Q — chất lượng grading:** khóa tối thiểu 30 câu trả lời độc lập với benchmark/tuning cũ, có đủ đúng/thiếu/sai/không trả lời, tiếng Việt/công thức và OCR đã duyệt thực. Mỗi mẫu có rubric giảng viên và điểm tham chiếu được duyệt; ít nhất 10 mẫu có hai người chấm độc lập và xử lý bất đồng trước so model. Nếu chỉ có một người chấm, báo giới hạn, chưa coi phần đồng thuận đã đạt. So official-rubric RAG với rubric-only trên cùng mẫu khi cần chẩn đoán; generated-rubric không là production mặc định. Chuẩn hóa mỗi câu về thang 10 trước tổng hợp; báo thêm điểm thực từng câu/bài và sai lệch theo nhóm.

Ngưỡng **đề xuất để người dùng review**, không phải chất lượng đã đạt: MAE ≤ 0.5/10, ≥90% mẫu lệch ≤0.5/10, không mẫu lệch >1/10; không có trường hợp cho điểm đạt thiếu căn cứ do hallucination/injection. Chạy thêm hai lần độc lập trên 10 mẫu đại diện (không dùng cache, cùng config); độ dao động max–min ≤0.5/10. Nếu không đạt: phân loại lỗi OCR/mapping/retrieval/rubric/model, chỉ sửa nguyên nhân có evidence, đánh giá lại bằng holdout mới; không hạ ngưỡng hoặc bỏ mẫu lỗi. Tập nhỏ chỉ chứng minh readiness cho demo đã thử, không đủ cho chấm thi chính thức.

Live grading dự kiến 30 lượt chính + 20 lượt lặp = **tối đa 50 provider calls thành công** (no-answer đã xác nhận không gọi model), chỉ sau khi khóa bộ mẫu/model/config và có chỉ dẫn triển khai/live cùng ngân sách phù hợp. Có thể dry-run trước; trần khởi đầu tối đa 60 attempts gồm lỗi/retry, cần review trước chạy thật, không kế thừa ngân sách 12 calls của OCR prompt. So sánh thêm rubric-only là thí nghiệm chẩn đoán riêng, không âm thầm cộng vào ngân sách này. Đây không là ủy quyền chi phí trong lượt lập kế hoạch. Nếu thiếu dữ liệu tham chiếu/key/quota: vẫn hoàn thiện T bằng injected providers, ghi R/Q/live pending cùng nguyên nhân; không công bố pipeline đạt Q. Lượt live UI dùng OCR đã duyệt có sẵn, không bắt buộc gọi Colab lại; end-to-end model OCR mới là kiểm riêng nếu được yêu cầu.

Manifest/bộ đối chiếu/request/response thật lưu local tại `runtime-web/experiments/rag-grading/<experiment-id>/`, không sửa run/snapshot đã duyệt. Thay rubric/prompt/model sau khi xem holdout là experiment mới; giữ cả kết quả lỗi. Runner ghi số mẫu thành công/thất bại/needs-review trên toàn tập, không tính thiếu kết quả như điểm 0 hoặc loại khỏi tỷ lệ đạt; báo metric có điểm hợp lệ kèm coverage, cổng Q chỉ đạt khi không còn lỗi kỹ thuật chưa xử lý. Tests dùng fixture tổng hợp; Git chỉ nhận aggregate/report đã loại nội dung nhạy cảm.

### 13.7. Kiểm chứng, rủi ro và bàn giao

Lệnh dự kiến chạy từ repository tích hợp; test mới chỉ là tên dự kiến, không khẳng định đã tồn tại hoặc đã pass:

```bash
.venv/bin/python -m pip check
.venv/bin/python -m pytest -c pytest-rag.ini rag_tests/test_validator.py rag_tests/test_rubric_generator.py rag_tests/test_llm.py -q
.venv/bin/python -m pytest tests/test_web_grading_runs.py tests/test_web_grade_reviews.py -q
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m src.contracts examples/pipeline_scenarios.json
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run lint
npm --prefix frontend run test:browser -- --reporter=line
git diff --check
```

G01 phải kiểm pytest.ini/conftest khi merge: RAG có `testpaths=tests`/`pythonpath=.` và autouse fixture chặn DeepSeek; giới hạn fixture vào tests RAG, không vô tình ảnh hưởng các test OCR. Không thay assertion, xóa/skip test hoặc nới timeout production để đạt baseline. Python full suite và frontend build/browser chạy tuần tự để tránh gây nhiễu timeout cũ. Unit/integration tests không tải embedding thật hoặc gọi provider; smoke local index/model tách riêng, ghi thời gian/RAM/config và phần chưa đo.

| Rủi ro | Xử lý / điều kiện dừng bước phụ thuộc |
|---|---|
| Dependency/SDK/parser xung đột hoặc giấy phép chưa phù hợp | G01 resolver + tài liệu chính thức + license review; chưa đạt thì chưa chốt G03, không nâng NumPy/Torch của OCR tùy tiện |
| Ingest dở dang nhưng bị coi added/skipped | Generation mới + manifest completeness; failure/retry tests trước ready |
| Model bịa evidence hoặc sửa barem | Official rubric immutable, strict validator, exact quotes, review; không tự finalization |
| Điểm cũ dùng sau đổi đầu vào | Fingerprint và finalize guard trong transaction, test race/restart |
| Runtime chứa bài thi/response/cache nhạy cảm | Giữ local, synthetic fixtures trong Git; logs chỉ ID/hash/status, không key/nội dung bài |
| Benchmark không đại diện hoặc chưa có người chấm | Báo Q pending; chuẩn bị bộ đối chiếu trước live và giữ review bắt buộc |
| Working tree đích chưa sạch / HEAD thay đổi | Worktree integration, inventory/recheck; không làm mất thay đổi, G22 pending cho tới merge thật |

Bàn giao gồm merge/source/target SHAs; danh sách lỗi đã sửa + regression tương ứng; dependency/config đã kiểm; contract và runbook index/retry/review/backup/restore; kết quả T/R/Q/live có bộ mẫu/hash/cấu hình/thời gian; giới hạn và cách rollback. Rollback trước hết tắt thao tác chấm và dừng job mới, giữ artifact/history; revert merge trên đích khi cần theo workflow, không xóa knowledge/finalization hoặc sửa snapshot cũ. Review kết quả ở mỗi checkpoint sau 2–3 task, không yêu cầu xin lại phép cho từng thao tác thường lệ đã thuộc phạm vi triển khai được giao.

### 13.8. Liên hệ checklist tổng thể và thay đổi quyết định

- G08–G10 chi tiết hóa phần còn thiếu D01/D07/D15/D16; không xây lại tạo kỳ thi/PDF/OCR hoặc form đã có.
- G11–G13 thực hiện phần RAG của D09–D12, thay đề xuất BM25 bằng tái sử dụng Chroma có kiểm chứng.
- G14–G18 chi tiết hóa D17–D22; G19–G21 là nghiệm thu D25 trong phạm vi chấm, chưa bao gồm thống kê D23–D24.
- G01–G07/G22 bổ sung việc sửa branch và merge thực tế; không có task tương đương trong kế hoạch ban đầu.
- Khi G task hoàn thành, chỉ tick D task nếu toàn bộ tiêu chí D cũng đạt; không tick D01–D25 theo mapping tự động. Bảo toàn evidence R01–R07 và kết luận giữ OCR prompt.
- Ngày 15/12/2026: bổ sung mục 13 theo yêu cầu tái sử dụng RAG; cập nhật quyết định retrieval/provider, worktree frontend và cổng nghiệm thu. Các snapshot lịch sử ở mục 2/12 được giữ để giải thích thay đổi; mục 13 là nguồn thực thi mới cho RAG/grading.
