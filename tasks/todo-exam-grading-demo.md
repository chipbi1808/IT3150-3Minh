# Checklist thực thi: demo kỳ thi → PDF → OCR → chấm → thống kê

Ngày lập: **15/12/2026**. Trạng thái: **đã có luồng OCR → mapping → RAG → grading → review/chốt điểm; đã kiểm chứng demo kỹ thuật bằng injected providers; D01–D25 chưa nghiệm thu tổng thể**. Thiết kế, giả định và rủi ro: [plan-exam-grading-demo.md](plan-exam-grading-demo.md).

Checklist D01–D25 tiếp tục theo dõi kế hoạch tổng thể. Không tick task tính năng dựa trên việc đã viết tài liệu hoặc dựa trên phần triển khai hẹp; không sửa checklist OCR/Colab cũ.

**Phạm vi bổ sung đã hoàn tất:** [R01–R07: hiển thị review và thử prompt trên OCR đã có](#bổ-sung-review-và-thử-prompt-r01r07), theo mục 12 của plan. Candidate không cải thiện nên giữ prompt production; D01–D25 vẫn là backlog riêng.

**Phạm vi đang triển khai:** [G01–G22: tái sử dụng RAG và tích hợp](#tái-sử-dụng-rag-và-tích-hợp-g01g22). Source RAG đã merge vào integration; G04–G16 đã có code và kiểm thử. G17 API review/finalization, G18 UI sửa/chốt/lịch sử và G19 E2E/failure matrix đã hoàn tất kiểm kỹ thuật: 1407 backend + 66 subtests (gồm 6 tests local OCR được bảo toàn), 146 RAG không skip, 26 frontend và 15 Chrome scenarios pass sau merge. Evidence ở `docs/rag_integration_validation.md`. Ngày 15/12/2026 người dùng chọn **hoàn thiện demo kỹ thuật trước**, xác nhận chưa có bộ điểm giảng viên: G20/G21 chất lượng/live chưa đánh giá. G01 smoke embedding thật còn pending; G22 đã merge ở `b2a6a93`, full kiểm chứng sau merge đã qua; không tự tick D01–D25.

## Phạm vi đã triển khai trong lượt hiện tại

- Tạo/chọn kỳ thi; upload rubric JSON có kiểm tra tổng điểm và tài liệu tham chiếu theo kỳ thi.
- Upload tuần tự nhiều PDF; mặc định lấy tên file làm MSSV, kiểm tra trùng, giữ PDF gốc và render từng trang thành ảnh cho pipeline OCR.
- Workspace ba cột để chọn sinh viên, xem ảnh/PDF gốc, chạy OCR rồi chạy LLM, xem/sửa/lưu nháp/duyệt Markdown.
- Đã có index/retrieval theo snapshot, mapping nhiều câu, chấm official rubric, sửa/chốt điểm và lịch sử qua restart. Thống kê, thay thế bài/attempt và preview trước commit PDF vẫn chưa triển khai trong phạm vi G. D01–D25 giữ checklist tổng thể độc lập.
- Người dùng đã yêu cầu kiểm thử ở lượt tiếp theo: full Python **1.334 tests + 66 subtests** qua, frontend **6 unit tests** và **7 Chrome scenarios** qua (gồm lỗi chọn kỳ thi cũ sau khi tạo hai kỳ thi từ trang chủ); build/lint/contracts/diff checks qua. Kết quả và các lỗi đã sửa ở [exam_grading_validation.md](../docs/exam_grading_validation.md); provider OCR/LLM giả lập, chưa xác minh chất lượng model live.

## Quy ước thực thi và kiểm chứng

- Các task D/R bên dưới giữ ký hiệu worktree lịch sử: `B` = backend, `F` = `../IT3150-3Minh-frontend`. Với task G mới, backend ở gốc và frontend dùng **`frontend/` trong cùng checkout**; không thực thi đường dẫn `F` cũ cho task G.
- `WEB_PYTHON` phải trỏ Python venv có requirements dev/web. Ví dụ đặt `WEB_PYTHON=../IT3150-3Minh-vlm-pipeline/.venv/bin/python` nếu môi trường đó sẵn sàng; kiểm executable/dependencies trước khi chạy. Không sửa `.env` để làm test.
- Tên file mới, test và endpoint dưới đây là dự kiến; chốt ở D01/task liên quan. `"$WEB_PYTHON" -m pytest ... -q` chạy tại B; `npm test`, `npm run build`, `npm run lint` chạy tại F.
- S = 1–2 file; M = 3–5 file. File tests tính vào cỡ. Nếu cần hơn năm file hoặc quá một phiên tập trung, tách task trước implementation; không hạ validation/tests để giữ cỡ.
- Mỗi task giữ app chạy được; capability chưa nối phải báo rõ, không trả mock thành công. Chỉ chạy test/build cần thiết cho phần thay đổi; full suite tại mốc cuối hoặc khi regression chưa rõ.
- Các mốc checkpoint có review kết quả; chỉ bắt đầu implementation khi người dùng đã yêu cầu và review kế hoạch. D/R không có push/merge/deploy. G02–G03/G22 có merge được lập kế hoạch riêng theo yêu cầu mới; lượt hiện tại chỉ viết kế hoạch, không thao tác merge. Push/deploy vẫn ngoài phạm vi.

## D01 — Chốt contract và chiến lược tương thích

**Mô tả:** Chốt capability/API states, schema versions, giả định định dạng rubric/RAG, cách phân câu và giữ dữ liệu cũ trước khi thêm code. Tách domain mới khỏi raw OCR contract.

**Tiêu chí nghiệm thu:**
- [ ] Ghi DTO/request/response/error/revision/idempotency cho từng capability trong plan; sơ đồ trạng thái có import/render, capture/restoration/review, index, grading/finalization và stale.
- [ ] Review định dạng rubric, loại tài liệu RAG, mapping nhiều câu, decimal/rounding và ngưỡng đạt; quyết định nào chưa chốt được ghi là dependency cần xử lý trước task liên quan.
- [ ] Có phương án backup/migration additive cho `exam-demo`, ảnh/run/snapshot/mapping cũ; chỉ rõ dữ liệu immutable và hướng phục hồi khi migration lỗi.

**Kiểm chứng:** Review ví dụ JSON cho một bài ba trang/hai câu, bài trùng MSSV và run cũ; `git diff --check`. Chưa chạy provider hoặc đổi schema production.

**Phụ thuộc:** Không. **File dự kiến:** `tasks/plan-exam-grading-demo.md`, `docs/exam_grading_contract.md` (mới), `docs/exam_grading_validation.md` (mới). **Cỡ:** M.

## D02 — Tạo và đọc kỳ thi bền vững

**Mô tả:** Thêm persistence/API kỳ thi để tạo nhiều kỳ thi thật và đọc danh sách bài đúng phạm vi.

**Tiêu chí nghiệm thu:**
- [ ] Create/list/detail/update có validation, stable IDs/revision và lưu qua restart; seed `exam-demo` chỉ một lần, không ghi đè bản đã sửa.
- [ ] List/upload submission kiểm kỳ thi tồn tại; list chỉ trả bài của kỳ thi yêu cầu, ID sai không fallback; publication/mapping resolve kỳ thi thật thay vì dùng `EXAM` cố định.
- [ ] Migration có schema version/backup; các snapshot/exports/mapping cũ đọc được, không đổi bytes/hash.

**Kiểm chứng:** RED→GREEN `"$WEB_PYTHON" -m pytest tests/test_web_exams.py tests/test_web_submissions.py tests/test_web_documents.py -q`; restart với dữ liệu seed cũ.

**Phụ thuộc:** D01. **File dự kiến:** `src/web_api/exams.py` (mới), `src/web_api/app.py`, `src/web_api/documents.py`, `src/web_api/dto.py`, `tests/test_web_exams.py` (mới). **Cỡ:** M; bootstrap/schema-version resource dùng transaction store hiện có, nếu cần đổi store thì tách task migration trước.

## D03 — Chọn và tạo kỳ thi trên UI

**Mô tả:** Thay trạng thái một kỳ thi hardcode bằng danh sách và điều hướng theo examId thật.

**Tiêu chí nghiệm thu:**
- [ ] Người dùng tạo/chọn kỳ thi; refresh/deep link giữ đúng kỳ thi; context/API truyền examId và types khớp contract.
- [ ] Đổi kỳ thi reset list/page/errors, không hiển thị bài hay response chậm của kỳ thi trước.
- [ ] Upload ảnh và route bài cũ tiếp tục dùng được; ID sai hiển thị lỗi, không chọn bài khác tự động.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser tạo hai kỳ thi có bài khác nhau rồi đổi nhanh và refresh.

**Phụ thuộc:** D02. **File dự kiến:** `F/src/pages/ExamAndBatchPage.tsx`, `F/src/App.tsx`, `F/src/context/ExamContext.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`. **Cỡ:** M.

### Checkpoint A — Nhiều kỳ thi, không mất demo cũ

- [ ] D01–D03 đạt; hai kỳ thi không lẫn bài, dữ liệu cũ đọc được sau restart.
- [ ] Focused backend tests và frontend test/build/lint qua; ghi evidence và review mốc.

## D04 — Thử nghiệm chuyển PDF thành ảnh có giới hạn

**Mô tả:** Kiểm rủi ro PDF sớm bằng adapter renderer độc lập trước khi nối luồng upload. Chọn dependency sau đối chiếu tài liệu chính thức và môi trường hiện có.

**Tiêu chí nghiệm thu:**
- [ ] PDF 1/nhiều trang, xoay trang, chữ viết và công thức sinh ảnh đúng thứ tự/hướng; ghi config/version và so ảnh tại DPI đề xuất trước khi chốt.
- [ ] Có giới hạn bytes/trang/pixel, thời gian và memory thực thi được; PDF hỏng/mật khẩu/rất lớn không làm treo API hoặc để process con tiếp tục chạy sau deadline.
- [ ] Ghi quyết định renderer, giấy phép/cài đặt, giới hạn chốt và mẫu kiểm; không gọi OCR/DeepSeek trong unit test.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_pdf_rendering.py -q`; render mẫu local và xem ảnh từng trang; đo thời gian/RSS, thử timeout và cleanup.

**Phụ thuộc:** D01. **File dự kiến:** `src/web_api/pdf_rendering.py` (mới), `tests/test_pdf_rendering.py` (mới), `requirements-web.txt`, `docs/exam_grading_validation.md`. **Cỡ:** M.

## D05 — Import một PDF thành bài thi

**Mô tả:** Nối renderer vào import có tiến độ, preview và commit; lưu PDF gốc cùng ảnh từng trang để OCR hiện tại dùng lại.

**Tiêu chí nghiệm thu:**
- [ ] Import lấy stem file làm MSSV dạng chuỗi, nhận MSSV đã sửa/tên tùy chọn khi commit; lưu hash/PDF gốc/page inventory, download qua ID server, chỉ `UPLOADED` khi đủ trang hợp lệ.
- [ ] Enforce một bài active/MSSV/kỳ thi cho cả upload ảnh/PDF; trùng trả conflict; replacement explicit tạo attempt mới và supersede bài cũ atomically, giữ lịch sử và PDF gốc.
- [ ] Import nền có state/idempotency, không giữ DB lock khi render; lỗi/restart dọn file tạm và reconcile, retry cùng intent không tạo bài trùng; import preview chưa commit có chính sách dọn hữu hạn.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_pdf_imports.py tests/test_web_submissions.py -q`; kiểm cạnh tranh hai commit cùng MSSV, retry, thiếu một trang và restart giữa render/commit.

**Phụ thuộc:** D02, D04. **File dự kiến:** `src/web_api/pdf_imports.py` (mới), `src/web_api/app.py`, `src/web_api/store.py`, `src/web_api/dto.py`, `tests/test_web_pdf_imports.py` (mới). **Cỡ:** M; tách tiếp nếu orchestration vượt năm file.

## D06 — Upload nhiều PDF và kiểm tra trước lưu

**Mô tả:** Tạo UI upload nhiều file nhưng gửi/commit độc lập từng PDF, nhìn được kết quả từng file.

**Tiêu chí nghiệm thu:**
- [ ] Bảng kiểm có tên file/MSSV/số trang/trạng thái; sửa MSSV, bỏ file, tên tùy chọn; giữ số 0 đầu và thứ tự trang, báo trùng ngay trong đợt chọn.
- [ ] Hiện validate/render/ready/error; file lỗi không xóa kết quả file khác; không gửi tổng đợt vượt body limit; commit theo intent ổn định, refresh đọc lại imports đã lưu.
- [ ] Trùng với bài active cho chọn bỏ qua hoặc thay có xác nhận cụ thể; replacement hiển thị lịch sử; nút lưu không bật khi import chưa đủ trang.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser chọn ba PDF gồm hợp lệ, hỏng, trùng MSSV; sửa tên rồi lưu và mở bài sau refresh.

**Phụ thuộc:** D03, D05. **File dự kiến:** `F/src/pages/ImagePrepPage.tsx`, `F/src/components/PdfImportTable.tsx` (mới), `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/api/pdfImport.test.ts` (mới). **Cỡ:** M.

### Checkpoint B — PDF thành bài, không lỗi âm thầm

- [ ] D04–D06 đạt; PDF thật ba trang thành đúng một bài, ba ảnh, MSSV đúng và mở PDF gốc được.
- [ ] PDF hỏng/trùng/retry/restart có kết quả kiểm chứng; upload ảnh cũ còn chạy; review chất lượng ảnh render.

## D07 — Đề, đáp án và rubric có phiên bản

**Mô tả:** Thêm API sửa cấu hình chấm và upload/validate/publish rubric JSON theo schema đã review.

**Tiêu chí nghiệm thu:**
- [ ] Câu hỏi/đáp án/tiêu chí có stable IDs; tổng điểm tiêu chí=câu và tổng câu=thang điểm; từ chối điểm âm/NaN/trùng ID, ngưỡng đạt ngoài khoảng và JSON sai schema.
- [ ] Draft tách revision đã publish; publish tạo bản bất biến, optimistic revision chống ghi đè; snapshot cũ giữ nguyên khi sửa cấu hình mới.
- [ ] Có JSON mẫu đúng/sai và lỗi theo field; không dùng LLM tự diễn giải rubric upload; cấu hình chưa publish không được làm đầu vào chấm.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_rubrics.py -q`; kiểm decimal và ví dụ nhiều câu, thiếu tiêu chí, stale write.

**Phụ thuộc:** D01, D02. **File dự kiến:** `src/web_api/rubrics.py` (mới), `src/web_api/app.py`, `src/web_api/dto.py`, `tests/test_web_rubrics.py` (mới), `examples/exam_rubric.json` (mới). **Cỡ:** M.

## D08 — Thiết lập rubric trên UI

**Mô tả:** Cho người dùng nhập đề/đáp án, chỉnh tiêu chí hoặc upload JSON, xem trước và chốt cấu hình.

**Tiêu chí nghiệm thu:**
- [ ] Form theo câu có điểm tối đa/tiêu chí, tổng điểm và lỗi field; import JSON cho preview trước lưu, không ghi đè ngay.
- [ ] Phân biệt draft/đã chốt và phiên bản hiện hành; publish thất bại giữ nội dung người dùng nhập.
- [ ] Refresh đọc đúng bản lưu; chưa publish thì trạng thái chấm báo thiếu cấu hình, vẫn upload/OCR được.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser import rubric đúng/sai, sửa tổng điểm, publish và refresh.

**Phụ thuộc:** D03, D07. **File dự kiến:** `F/src/pages/ExamSetupPage.tsx` (mới), `F/src/App.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/api/rubric.test.ts` (mới). **Cỡ:** M.

### Checkpoint C — Cấu hình chấm được chốt rõ

- [ ] D07–D08 đạt; rubric đúng mới publish, draft không thay bản chốt; lỗi không làm mất form.
- [ ] Tests validation/revision và UI build qua; review định dạng mẫu trước nối grading.

## D09 — Lưu tài liệu tham chiếu theo SourceVersion

**Mô tả:** Thêm upload/list/download tài liệu tham chiếu, scope theo kỳ thi và lưu phiên bản bất biến.

**Tiêu chí nghiệm thu:**
- [ ] TXT/MD/PDF kiểm MIME/nội dung/size, path server cấp; metadata/blob/hash giữ qua restart, tải lại đúng bytes.
- [ ] Thay file tạo SourceVersion mới, chọn bộ tài liệu tạo KnowledgeSnapshot manifest; không thay blob/version đã dùng trong run cũ.
- [ ] Từ chối role student_answer và nguồn ngoài kỳ thi; sau upload vẫn `retrievalReady=false` khi index chưa hoàn tất.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_knowledge_sources.py -q`; cùng tên file khác bytes, sai exam/role, path độc hại, download/hash và restart.

**Phụ thuộc:** D02, D07. **File dự kiến:** `src/web_api/knowledge_sources.py` (mới), `src/web_api/app.py`, `src/web_api/dto.py`, `src/web_api/store.py`, `tests/test_web_knowledge_sources.py` (mới). **Cỡ:** M.

## D10 — Panel tài liệu RAG

**Mô tả:** Cho upload và chọn tập tài liệu tham chiếu trên trang thiết lập kỳ thi.

**Tiêu chí nghiệm thu:**
- [ ] List/upload/download thật, tên/loại/version/trạng thái rõ, không chỉ giữ tên file trong React state.
- [ ] Người dùng thấy tài liệu nào thuộc bộ đang dùng; thay tập tài liệu có version mới, giữ lịch sử cũ.
- [ ] Chưa index ghi “Đã lưu, chưa lập chỉ mục”; lỗi upload hiển thị theo file, không bật chấm từ upload success.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser hai kỳ thi, file trùng tên, refresh và tải lại.

**Phụ thuộc:** D08, D09. **File dự kiến:** `F/src/components/KnowledgePanel.tsx` (mới), `F/src/pages/ExamSetupPage.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/api/knowledge.test.ts` (mới). **Cỡ:** M.

### Checkpoint D — Lưu tài liệu thật, chưa giả ready

- [ ] D09–D10 đạt; source bytes/version/manifest bền vững và không lẫn kỳ thi/bài sinh viên.
- [ ] UI hiển thị đúng chưa index, không có citation hoặc điểm mẫu; focused tests/build qua.

## D11 — Lập chỉ mục và truy xuất có dẫn chứng

**Mô tả:** Tạo đường đi từ source snapshot đến text chunks/index và retrieval đúng phạm vi, thử chất lượng trước khi chấm.

**Tiêu chí nghiệm thu:**
- [ ] TXT/MD/PDF có text trích được đoạn và locator (PDF page; text heading/line); PDF scan/không text báo unsupported, không ready; chunk/index có config/hash, rebuild không sửa index cũ.
- [ ] Index job có progress/failure/reconcile và giới hạn tài nguyên; `ready` chỉ khi manifest đầy đủ, text/index kiểm hợp lệ; retrieval lọc đúng knowledge snapshot và trả chunk ID, đoạn thật, locator, score.
- [ ] Tập truy vấn tiếng Việt/công thức có expected evidence; kiểm hit/miss/cross-exam, ghi đánh giá retrieval lexical/BM25; không tự bịa chunk khi không có kết quả.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_retrieval.py -q`; chạy bộ mẫu query/evidence và review chất lượng, thử restart index dở dang. Đối chiếu docs chính thức trước chọn extractor/index dependency.

**Phụ thuộc:** D01, D09. **File dự kiến:** `src/web_api/knowledge_index.py` (mới), `src/web_api/knowledge_sources.py`, `src/web_api/retrieval.py` (mới), `tests/test_web_retrieval.py` (mới), `docs/exam_grading_validation.md`. **Cỡ:** M; tách extractor nếu cần thêm dependency/file.

## D12 — Tiến độ index và điều kiện sẵn sàng

**Mô tả:** Nối UI với index job, phân biệt trạng thái cấu hình và khả năng chấm bài.

**Tiêu chí nghiệm thu:**
- [ ] Có thao tác lập chỉ mục, tiến độ và lỗi/retry rõ; polling không kích hoạt build, không auto-retry unknown.
- [ ] UI hiển thị snapshot/version đang ready; thay tập tài liệu hiển thị bản mới chưa sẵn sàng, không gán ready của bản cũ sang bản mới.
- [ ] Checklist chấm nêu thiếu rubric/knowledge; thiếu cấu hình vẫn dùng upload/OCR bình thường.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser ready→đổi tài liệu→building/failed→ready, refresh giữa build.

**Phụ thuộc:** D10, D11. **File dự kiến:** `F/src/components/KnowledgePanel.tsx`, `F/src/components/GradingReadiness.tsx` (mới), `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/api/knowledge.test.ts`. **Cỡ:** M.

### Checkpoint E — Retrieval có nguồn thật

- [ ] D11–D12 đạt; query mẫu có dẫn chứng đúng trang, miss rõ ràng, scan không bị coi ready.
- [ ] Có evidence chất lượng đủ cho bộ demo trước triển khai grading; chưa có thì giữ checkpoint pending và xử lý retrieval.

## D13 — Khung workspace ba cột theo sinh viên

**Mô tả:** Tạo workspace chung với sidebar sinh viên và hai chế độ OCR/chấm; tận dụng viewer ảnh và Markdown hiện có.

**Tiêu chí nghiệm thu:**
- [ ] Ba cột desktop đúng nội dung; chọn sinh viên bằng ID, tìm/lọc/phân trang theo kỳ thi; đổi tab giữ cùng sinh viên.
- [ ] Deep link/refresh/404 chính xác; response trả chậm không đổi bài đang xem; chế độ chấm chưa nối hiển thị chưa sẵn sàng.
- [ ] Responsive dùng panel/tab, bàn phím/focus hợp lý, viewer chuyển trang/zoom và mở PDF gốc; không mất nội dung khi chuyển panel.

**Kiểm chứng:** `npm run build`, `npm run lint`; browser desktop/mobile, deep link, delayed network, sidebar nhiều bài và phím Tab.

**Phụ thuộc:** D03, D06. **File dự kiến:** `F/src/pages/SubmissionWorkspacePage.tsx` (mới), `F/src/components/SubmissionSidebar.tsx` (mới), `F/src/components/SubmissionImageViewer.tsx` (mới), `F/src/App.tsx`, `F/src/api/examApi.ts`. **Cỡ:** M.

## D14 — OCR, khôi phục và duyệt ngay trong workspace

**Mô tả:** Nối nút OCR và editor duyệt vào khung ba cột, giữ nguyên stage artifacts và semantics resume/retry hiện có.

**Tiêu chí nghiệm thu:**
- [ ] Nút OCR điều phối capture→restoration khi đủ trang, hiển thị hai tiến độ; double click/refresh không tạo job hoặc gọi provider lặp, lỗi/unknown chờ retry explicit.
- [ ] Cột phải sửa bản sau restoration, preview công thức, lưu nháp/duyệt thành snapshot; ảnh và raw predictions không bị sửa theo editor.
- [ ] Có dirty guard khi đổi bài/route, chống stale revision và response cũ; approved snapshot/download cũ còn đúng bytes, draft chưa publish chặn chấm mới.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; `"$WEB_PYTHON" -m pytest tests/test_web_ocr_jobs.py tests/test_web_documents.py tests/test_web_recovery.py -q`; browser partial→resume→restoration→sửa→duyệt và chuyển bài có nháp.

**Phụ thuộc:** D13. **File dự kiến:** `F/src/pages/SubmissionWorkspacePage.tsx`, `F/src/components/OcrReviewPanel.tsx` (mới), `F/src/pages/OcrReviewPage.tsx`, `F/src/pages/DocumentReviewPage.tsx`, `F/src/api/ocrFlow.test.ts` (mới). **Cỡ:** M; route cũ dùng chung panel nếu phù hợp.

### Checkpoint F — Duyệt OCR ba cột

- [ ] D13–D14 đạt; ảnh đúng bài/trang, editor đúng snapshot, nháp không mất khi đổi tab/bài.
- [ ] Các guard source/hash/revision/busy/resume cũ còn hiệu lực; có browser evidence riêng với automated tests.

## D15 — Lưu đáp án theo câu trên snapshot đã duyệt

**Mô tả:** Bổ sung AnswerSetRevision để một bài toàn đề được chấm đúng từng câu thay cho chỉ whole-document.

**Tiêu chí nghiệm thu:**
- [ ] Mỗi câu nhận nhiều range trên canonical Markdown hoặc trạng thái no-answer được xác nhận; hash/revision/offset validation, không chấp nhận range ngoài bounds hoặc câu khác kỳ thi.
- [ ] Dùng Unicode code-point offsets, không HTML/UTF-16 offsets; lưu provenance và selected text/hash, cảnh báo overlap; câu chưa gán chưa đủ điều kiện chấm.
- [ ] Đổi approved snapshot buộc mapping mới; legacy whole_document vẫn đọc được và dùng được cho bài một câu khi hợp lệ; không sửa snapshots cũ.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_answer_sets.py tests/test_web_documents.py -q`; mẫu tiếng Việt/emoji/LaTeX, nhiều range/câu, no-answer, overlap, snapshot đổi và stale write.

**Phụ thuộc:** D07, D14. **File dự kiến:** `src/web_api/answer_sets.py` (mới), `src/web_api/documents.py`, `src/web_api/dto.py`, `src/web_api/app.py`, `tests/test_web_answer_sets.py` (mới). **Cỡ:** M.

## D16 — Gán đoạn văn bản cho từng câu trên UI

**Mô tả:** Cho người chấm chọn đoạn từ bản văn đã duyệt, gán câu và xác nhận đủ trước khi chấm.

**Tiêu chí nghiệm thu:**
- [ ] Câu hỏi và phần văn bản đã gán hiển thị rõ, nhiều đoạn/câu được; lựa chọn lấy từ canonical text, Unicode offsets chuyển đổi chính xác.
- [ ] Có no-answer tường minh, cảnh báo overlap/câu chưa gán, không tự gán toàn bài cho mọi câu; lưu/refresh đọc đúng revision.
- [ ] Khi snapshot đổi, mapping cũ xem được như lịch sử nhưng không dùng cho chấm mới; UI giải thích cần gán lại.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser PDF hai câu qua nhiều trang, chọn đoạn tiếng Việt/công thức và refresh.

**Phụ thuộc:** D08, D15. **File dự kiến:** `F/src/components/AnswerMappingPanel.tsx` (mới), `F/src/pages/SubmissionWorkspacePage.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/utils/answerSelection.test.ts` (mới). **Cỡ:** M; nếu cần utility riêng thì tách test/utility thành task nhỏ trước.

### Checkpoint G — Chấm đúng câu

- [ ] D15–D16 đạt; bài hai câu không bị gửi toàn bài vào mọi câu, no-answer khác mapping thiếu.
- [ ] Hash/Unicode/range/version tests và thao tác chọn đoạn thực tế đạt; review cách phân câu cho demo.

## D17 — Adapter chấm có kiểm chứng response

**Mô tả:** Xây ranh giới grading provider riêng, nhận câu trả lời/rubric/evidence có cấu trúc và kiểm response trước lưu kết quả.

**Tiêu chí nghiệm thu:**
- [ ] Input khóa model/prompt, question/criterion IDs, answer/rubric/evidence; giới hạn context và số request; vượt budget báo rõ, không cắt dữ liệu âm thầm.
- [ ] Validate schema và ngữ nghĩa: IDs đầy đủ, điểm trong khoảng, decimal/tổng hợp lệ; quote bài và citation chunk/locator đúng nguồn, không bịa evidence khi retrieval miss.
- [ ] Prompt tách dữ liệu không tin cậy; lỗi API/malformed/no-evidence thành lỗi hoặc needs-review có nguyên nhân, không điền điểm 0 giả và không tự retry unknown.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_grading_provider.py -q`; provider injected cho JSON lỗi, thiếu criterion, điểm quá max, citation giả và prompt injection. Ghi đánh giá model thật tại D25, không từ mock.

**Phụ thuộc:** D07, D11, D15. **File dự kiến:** `src/grading/contracts.py` (mới), `src/grading/provider.py` (mới), `src/grading/__init__.py` (mới), `tests/test_grading_provider.py` (mới). **Cỡ:** M.

## D18 — Chạy chấm bền vững từ đầu vào đã chốt

**Mô tả:** Tạo grading run API/job với retrieval theo câu, input snapshot và tiến độ; giữ kết quả từng stage đã commit.

**Tiêu chí nghiệm thu:**
- [ ] Chỉ nhận bài active, document/mapping/rubric/knowledge hợp lệ, không có draft chưa publish; lưu input fingerprint và retrieval evidence trước gọi provider, không lẫn exam.
- [ ] POST tạo intent atomically, một job hữu hạn/busy, GET chỉ đọc; mỗi câu có progress, response lỗi không biến cả bài thành graded; restart giữ complete và đánh dấu interrupted/unknown đúng stage.
- [ ] Retry tường minh chỉ phần cần chạy lại theo snapshot, không overwrite run cũ; config đổi giữa run thì kết quả cũ lưu lịch sử và stale, không được chốt hiện hành.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_grading_runs.py -q`; double POST, busy, partial, provider timeout, restart và thay rubric khi provider đang chạy.

**Phụ thuộc:** D12, D15, D17. **File dự kiến:** `src/web_api/grading_runs.py` (mới), `src/web_api/app.py`, `src/web_api/jobs.py`, `src/web_api/dto.py`, `tests/test_web_grading_runs.py` (mới). **Cỡ:** M; không mở rộng worker framework nếu adapter nhỏ đủ dùng.

### Checkpoint H — Chấm thật có provenance

- [ ] D17–D18 đạt với integration provider injected; input/evidence/run history đúng và lỗi không sinh điểm giả.
- [ ] Chưa gọi provider thật thì ghi live pending; review chất lượng rubric/retrieval và giới hạn context trước test live.

## D19 — Màn hình kết quả chấm ba cột

**Mô tả:** Nối nút chấm, tiến độ và kết quả thật vào workspace dùng chung danh sách sinh viên.

**Tiêu chí nghiệm thu:**
- [ ] Tab chấm giữ bài đang chọn; giữa là OCR snapshot đã dùng cho run, phải là điểm theo câu/tiêu chí, giải thích/trích bài/evidence/tổng.
- [ ] Nút chấm hiển thị điều kiện thiếu đầu vào, loading/errors/unknown; polling không khởi chạy lại, đổi bài không hiển thị kết quả request cũ.
- [ ] Citation mở đúng source version/trang, có đường mở ảnh/PDF gốc; kết quả stale/needs-review hiển thị rõ, chưa có kết quả không hiện điểm mẫu.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser hai bài, chuyển tab lúc đang chấm, citation và lỗi mạng.

**Phụ thuộc:** D16, D18. **File dự kiến:** `F/src/components/GradingPanel.tsx` (mới), `F/src/pages/SubmissionWorkspacePage.tsx`, `F/src/pages/GradingReviewPage.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`. **Cỡ:** M.

## D20 — Duyệt điểm và finalization có freshness guard

**Mô tả:** Thêm API lưu điểm người chấm sửa và chốt kết quả bất biến, tách khỏi điểm đề xuất của provider.

**Tiêu chí nghiệm thu:**
- [ ] Review giữ aiScore/finalScore riêng, bắt buộc lý do khi thay điểm; validation từng criterion/tổng/decimal, optimistic revision và audit actor/time.
- [ ] Finalize chỉ khi run đầy đủ/hợp lệ, không draft chờ duyệt và fingerprint khớp đầu vào hiện hành trong transaction; stale/outdated/missing evidence chưa giải quyết không được chốt.
- [ ] Idempotent finalize/restart không tạo bản chốt trùng; lịch sử sửa/chốt cũ không mất, finalization cũ không tự áp sang run mới.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_grade_reviews.py -q`; stale write, thay mapping/rubric đồng thời finalize, điểm 0, thiếu lý do, out-of-range và restart.

**Phụ thuộc:** D18. **File dự kiến:** `src/web_api/grade_reviews.py` (mới), `src/web_api/app.py`, `src/web_api/dto.py`, `tests/test_web_grade_reviews.py` (mới). **Cỡ:** M.

## D21 — Sửa và chốt điểm trên UI

**Mô tả:** Hoàn thiện thao tác người chấm trong cột phải, thể hiện rõ điểm đề xuất và điểm đã chốt.

**Tiêu chí nghiệm thu:**
- [ ] Sửa điểm từng tiêu chí, nhập lý do, xem tổng và lưu nháp review; form không làm mất aiScore hoặc nội dung sau API lỗi.
- [ ] Chốt điểm có summary câu/tổng, disabled khi thiếu điều kiện; conflict/freshness hiển thị cách tải lại, không ghi đè review mới từ tab khác.
- [ ] Điểm chốt giữ sau refresh/đổi sinh viên; dirty guard bảo vệ review chưa lưu; audit history đọc được.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser sửa→lưu→refresh→chốt, hai tab stale, mất mạng khi lưu và chuyển bài có nháp.

**Phụ thuộc:** D19, D20. **File dự kiến:** `F/src/components/GradeReviewEditor.tsx` (mới), `F/src/components/GradingPanel.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/api/gradeReview.test.ts` (mới). **Cỡ:** M.

### Checkpoint I — Người chấm chốt được điểm hợp lệ

- [ ] D19–D21 đạt; ba cột/citation/đề xuất/sửa điểm/chốt điểm chạy liên thông.
- [ ] Backend chặn stale độc lập với UI; review/audit giữ qua restart; ghi evidence browser và tests.

## D22 — Hiển thị stale xuyên các thay đổi đầu vào

**Mô tả:** Hoàn thiện tính hiệu lực hiện hành từ các freshness guards đã có, cập nhật list/workspace khi đầu vào được publish/thay thế.

**Tiêu chí nghiệm thu:**
- [ ] Publish OCR/mapping/đề/đáp án/rubric/knowledge hoặc thay bài làm khiến run không khớp fingerprint hiện hành được đánh dấu cần chấm lại; sửa draft cấu hình chưa publish không làm stale bản đang dùng.
- [ ] Run đến muộn không đặt lại bài thành graded hiện hành; finalization cũ vẫn xem được theo lịch sử nhưng không tính điểm hiện hành.
- [ ] UI nêu nguyên nhân stale và đường quay lại bước cần làm; không tự OCR/chấm lại hoặc xóa điểm cũ khi đổi tài liệu.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_grading_freshness.py tests/test_web_grade_reviews.py -q`; browser lần lượt đổi từng input và finalize/restart, kiểm UI không tự gọi provider.

**Phụ thuộc:** D21. **File dự kiến:** `src/web_api/grading_freshness.py` (mới), `src/web_api/grading_runs.py`, `src/web_api/grade_reviews.py`, `tests/test_web_grading_freshness.py` (mới), `F/src/components/GradingPanel.tsx`. **Cỡ:** M.

## D23 — API bảng điểm và thống kê đúng tập bài

**Mô tả:** Tính bảng điểm/counters/histogram/aggregates từ bài active và finalization còn hiệu lực trong từng kỳ thi.

**Tiêu chí nghiệm thu:**
- [ ] Bảng điểm phân trang và số bài theo trạng thái đúng exam; chỉ finalization hợp lệ tính điểm, bài stale/superseded/chưa chốt hiện số bị loại và không bị coi là 0.
- [ ] Histogram có bins xác định theo thang điểm, bao gồm điểm max; trung bình/min/max/tỷ lệ đạt dùng cùng tập dữ liệu và ngưỡng kỳ thi; điểm 0 thật được tính, tập rỗng trả null chứ không NaN/0 giả.
- [ ] Query nhất quán khi có finalize/replacement đồng thời; counters theo trạng thái được định nghĩa rõ, không đếm một bài hai lần ngoài các nhãn stage được ghi riêng.

**Kiểm chứng:** `"$WEB_PYTHON" -m pytest tests/test_web_statistics.py -q`; fixture biết trước điểm gồm 0/ngưỡng/max, hai kỳ thi, stale, replacement, tập rỗng và pagination.

**Phụ thuộc:** D20, D22. **File dự kiến:** `src/web_api/statistics.py` (mới), `src/web_api/app.py`, `src/web_api/dto.py`, `tests/test_web_statistics.py` (mới). **Cỡ:** M.

## D24 — Bảng điểm và biểu đồ của kỳ thi

**Mô tả:** Tạo tab thống kê từ API thật, có đường mở lại bài cần xử lý.

**Tiêu chí nghiệm thu:**
- [ ] Hiện counters, bảng điểm MSSV/sinh viên, số bài được tính, trung bình/min/max/tỷ lệ đạt và histogram có nhãn thang điểm/số bài.
- [ ] Phân biệt điểm đề xuất/đã chốt/cần chấm lại; empty/loading/error có nghĩa, không vẽ biểu đồ hoặc điểm mẫu khi chưa có dữ liệu.
- [ ] Đổi kỳ thi/refresh/finalize cập nhật đúng; biểu đồ có bảng số liệu hoặc mô tả cho accessibility, màu không là cách duy nhất phân biệt trạng thái.

**Kiểm chứng:** `npm test`, `npm run build`, `npm run lint`; browser đối chiếu tập điểm chuẩn của D23, tab rỗng, stale sau đổi rubric và mobile/keyboard.

**Phụ thuộc:** D03, D23. **File dự kiến:** `F/src/pages/ExamStatisticsPage.tsx` (mới), `F/src/App.tsx`, `F/src/api/examApi.ts`, `F/src/types/web.ts`, `F/src/components/ScoreDistribution.tsx` (mới). **Cỡ:** M.

### Checkpoint J — Điểm hiện hành và thống kê nhất quán

- [ ] D22–D24 đạt; thay đầu vào làm stale, cả workspace/bảng điểm/biểu đồ loại đúng điểm cũ.
- [ ] Bộ điểm chuẩn và phân bố khớp tay, tập rỗng/0/max đúng; focused tests và UI build/lint qua.

## D25 — Kiểm toàn luồng và bàn giao

**Mô tả:** Kết nối kiểm chứng xuyên module, lỗi phục hồi, browser và live; cập nhật hướng dẫn chạy với các giới hạn V1.

**Tiêu chí nghiệm thu:**
- [ ] Integration test đi qua tạo kỳ thi→rubric/knowledge→PDF→OCR→duyệt/mapping→grading→chốt→statistics và restart; có lỗi PDF/provider/unknown/stale, không lẫn exam hay mất history.
- [ ] Browser thật kiểm desktop/mobile/keyboard/công thức/citation, nháp và delayed response; có lượt live OCR/correction/grading từ dữ liệu demo hoặc ghi rõ live pending cùng lý do, không nhận mock là xác minh chất lượng model.
- [ ] Runbook ghi setup/dependencies/giới hạn/định dạng/retry/backup/restore và migration; evidence có revisions/config/results, không secrets/bài thi trong Git; chỉ công bố hoàn thành live khi có evidence thật.

**Kiểm chứng:**

```bash
# Tại backend, WEB_PYTHON đã trỏ đúng venv:
"$WEB_PYTHON" -m pytest tests/test_web_*.py -q
"$WEB_PYTHON" -m pytest tests/ -q
"$WEB_PYTHON" -m src.contracts examples/pipeline_scenarios.json
git diff --check

# Sau khi backend suite xong, tại frontend:
npm test
npm run build
npm run lint
git diff --check
```

Review API schema thực sinh ra so với contract, kiểm network/console bằng browser và chạy live có chủ đích. Không sửa timeout/assertion hoặc bỏ test để làm checkpoint xanh.

**Phụ thuộc:** D24 và toàn bộ checkpoint A–J. **File dự kiến:** `tests/test_web_grading_flow.py` (mới), `docs/frontend_ocr_runbook.md`, `docs/frontend_ocr_api.md`, `schemas/frontend_api.schema.json`, `docs/exam_grading_validation.md`. **Cỡ:** M; bảo toàn edits người dùng đang có trong runbook.

### Checkpoint K — Bàn giao V1

- [ ] D01–D25 đạt theo tiêu chí; full regression/contracts/frontend build/lint và diff checks có evidence.
- [ ] Browser kiểm thực tế đạt; live có kết quả thật hoặc trạng thái pending minh bạch, không công bố end-to-end model verified khi chưa chạy.
- [ ] Người dùng review kết quả; ghi vấn đề/giới hạn còn lại và backlog, không tự push/merge/deploy.

## Evidence của lượt lập kế hoạch

- [x] Đọc skill `planning-and-task-breakdown`, source backend/frontend và tài liệu demo hiện tại; phát hiện giới hạn exam cố định và whole-document mapping.
- [x] Người dùng đồng ý đường dẫn hai file riêng, giữ nguyên các kế hoạch OCR/Colab đang có.
- [x] Có task với tiêu chí nghiệm thu/verification/dependency/file/cỡ; checkpoint sau mỗi 2–3 task, có task PDF/retrieval để xử lý rủi ro trước grading.
- [ ] Người dùng review nội dung kế hoạch và các giả định ở mục 10 trước khi yêu cầu triển khai.

## Bổ sung: review và thử prompt (R01–R07)

Ngày lập: **15/12/2026**. Chi tiết thiết kế và điều kiện thay prompt: [mục 12 của plan](plan-exam-grading-demo.md#12-bổ-sung-review-trên-giao-diện-và-thử-prompt). Các task R01–R07 đã triển khai; `B`, `F`, `WEB_PYTHON` theo quy ước phía trên. Không cần Colab cho toàn bộ R01–R07.

### R01 — Chốt bộ mẫu và tiêu chí đánh giá

**Mô tả:** Khóa hai manifest OCR đã lưu của cùng `bai-001`, hash nguồn và baseline prompt; đối chiếu ảnh để có bản tham chiếu, nhãn chắc/chưa chắc và tập đoạn kiểm tra chưa dùng chỉnh prompt.

**Tiêu chí nghiệm thu:**
- [x] Hai manifest cùng raw artifact đọc được; ghi đây là hai điều kiện của một bài, không phải hai bài độc lập; xác định ca sai nghĩa đã biết và các đoạn cần kiểm số/công thức/thiếu SVTR.
- [x] Bản đối chiếu thủ công và tiêu chí 12.5 chốt trước khi xem candidate; không dùng output LLM làm đáp án chuẩn hoặc đưa đáp án của bài vào prompt.
- [x] Chốt tối đa 12 request, cùng model/config, nguồn chỉ đọc; thư mục thí nghiệm mới ngoài lịch sử run, không chứa secret và không tự đưa nội dung bài làm vào Git.

**Kiểm chứng:** dùng `build_sources()` đọc cả hai manifest và so hash trước/sau; kiểm bằng mắt từng đoạn tham chiếu với ảnh. Khi có runner ở R03, chạy `"$WEB_PYTHON" scripts/evaluate_ocr_prompts.py --config runtime-web/experiments/ocr-prompt/<id>/experiment.json --dry-run` để xác minh đầu vào, số request và cấu hình không gọi mạng.

**Phụ thuộc:** không. **File dự kiến:** `B/docs/ocr_prompt_evaluation.md`, config local trong `runtime-web/experiments/config/` (reference đã khóa trong config). **Cỡ:** M, 2 file.

### R02 — Hiển thị review trong workspace

**Mô tả:** Thêm panel ghi chú của LLM cạnh editor, đọc dữ liệu API hiện có và điều hướng ảnh theo trang, tách với bản người dùng đã duyệt.

**Tiêu chí nghiệm thu:**
- [x] Có số mục, text/reason/trang và nút xem đúng ảnh; render văn bản an toàn, có trạng thái rỗng/thiếu dữ liệu/trang sai, dùng được bằng bàn phím và màn hình nhỏ.
- [x] Hiển thị được 6 mục dạng dữ liệu lượt OCR chính dù warnings rỗng; ghi rõ ghi chú thuộc bản LLM ban đầu, không tự thay đổi theo nháp và không giả định đã giải quyết khi lưu/duyệt.
- [x] Xem trang/thu gọn panel giữ nguyên nháp; đổi sinh viên không lẫn review; không gọi OCR/LLM, tự lưu hay tự duyệt khi xem ghi chú.

**Kiểm chứng:** tại F chạy `npm test -- src/components/RestorationReviewPanel.test.tsx`, `npm run build`, `npm run lint`; kiểm thao tác chuyển trang và nháp bằng browser ở R07. Unit test dùng fixture tổng hợp kiểm nội dung, rỗng và escaping, không chỉ snapshot hình thức.

**Phụ thuộc:** R01 để thống nhất ca review, không phụ thuộc thử prompt. **File dự kiến:** component/unit test, workspace/types, tương thích `DocumentReviewPage` và browser fixture/spec hiện có. **Cỡ:** M, 7 file; tận dụng API hiện có.

### Checkpoint R-A — UI review độc lập với prompt

- [x] R01–R02 đạt; UI render được review, build/lint và focused unit test qua.
- [x] Baseline prompt, raw OCR và bản đã duyệt giữ nguyên; không gọi model trong test UI.

### R03 — Tạo runner đánh giá từ OCR local

**Mô tả:** Thêm CLI độc lập nhận manifest/config và baseline/candidate prompt, tái dùng nguồn/client/validator hiện có, xuất từng trial vào thư mục mới.

**Tiêu chí nghiệm thu:**
- [x] Dry-run không gọi mạng; live chỉ gọi LLM trong số request chốt, input hai nhánh giống nhau; không tải OCR model/gọi Colab/render PDF hoặc ghi vào run web.
- [x] Lưu đúng messages thực gửi, prompt/input/request hashes, model/config, thời gian, response/validation/trạng thái lỗi từng trial; không log key, không ghi đè kết quả hoặc tự retry lỗi mạng/timeout.
- [x] Test chứng minh request lưu khớp request gửi, lỗi schema không bị tính đạt, giới hạn request được giữ, nguồn không đổi và baseline/candidate thực sự khác system prompt nhưng cùng user context.

**Kiểm chứng:** tại B chạy `"$WEB_PYTHON" -m pytest tests/test_ocr_prompt_evaluation.py tests/test_llm_full_document.py tests/test_llm_full_document_client.py -q`; chạy CLI dry-run theo R01 bằng transport giả để chứng minh không có request provider.

**Phụ thuộc:** R01. **File dự kiến:** `B/scripts/evaluate_ocr_prompts.py`, `B/scripts/analyze_ocr_prompt_run.py`, `B/src/llm_correction/evaluation.py`, `B/src/llm_correction/client.py`, `B/tests/test_ocr_prompt_evaluation.py`. **Cỡ:** M, 5 file. Không đổi default production để hỗ trợ thử nghiệm.

### R04 — Chuẩn bị candidate bảo thủ

**Mô tả:** Viết một candidate với các nguyên tắc ở 12.4, đặt ngoài `prompts.py`; chạy thử runner bằng response giả để kiểm hợp đồng và cấu hình trước khi tốn request thật.

**Tiêu chí nghiệm thu:**
- [x] Quy tắc giữ bằng chứng nguồn, không sửa ý theo kiến thức và review khi nghi ngờ được diễn đạt nhất quán; không ưu tiên SVTR vô điều kiện hoặc cấm mọi sửa lỗi chính tả.
- [x] Schema markdown/review và số trang giữ nguyên; prompt không chứa đáp án `bai-001`; khóa candidate hash trước vòng live, baseline là bản đang dùng.
- [x] Dry-run hiển thị 12 request dự kiến, cùng model/temperature/token/timeout/input limit; test giả lập không bị trình bày là đánh giá chất lượng LLM.

**Kiểm chứng:** tại B chạy `"$WEB_PYTHON" -m pytest tests/test_ocr_prompt_evaluation.py -q` và CLI `--dry-run` theo R01; review thủ công diff baseline/candidate và bảng request trước live.

**Phụ thuộc:** R03. **File:** `B/experiments/prompts/full_document_conservative_v1.txt`, `B/docs/ocr_prompt_evaluation.md`, config local trong `runtime-web/`. **Cỡ:** M, 3 file.

### Checkpoint R-B — Sẵn sàng chạy A/B

- [x] R03–R04 đạt; kiểm request thực gửi, bất biến nguồn, validator và giới hạn bằng tests.
- [x] Có bộ tham chiếu và hashes khóa trước live; production prompt chưa đổi, dry-run không gọi OCR/LLM.

### R05 — Chạy A/B thật và chấm kết quả

**Mô tả:** Gọi lại LLM từ raw OCR đã lưu, mỗi manifest 3 cặp baseline/candidate; đối chiếu toàn bộ output và review với ảnh/bản tham chiếu.

**Tiêu chí nghiệm thu:**
- [x] Tối đa 12 request tuần tự, cấu hình giống nhau theo cặp, đủ evidence từng trial; lỗi/thiếu cấu hình ghi rõ chưa đánh giá đủ, không tự retry hoặc chọn riêng output đẹp.
- [x] Bảng so sánh theo manifest/trial có lỗi sai nghĩa, CER/WER ở đoạn đọc chắc, nội dung mất/thêm, số/công thức, schema và review hữu ích; đo trên phần giữ lại để kiểm tra và ghi độ ổn định.
- [x] Kiểm hash xác nhận raw OCR/lịch sử web không đổi; báo cáo rõ hai điều kiện cùng một bài và phần ảnh không đủ bằng chứng, không quy mọi lỗi crop cho prompt.

**Kiểm chứng:** tại B chạy `"$WEB_PYTHON" scripts/evaluate_ocr_prompts.py --config runtime-web/experiments/ocr-prompt/<id>/experiment.json`; kiểm evidence local và chấm đối chiếu từng trial với ảnh. Lệnh này gọi API LLM, không chạy OCR/Colab; không chạy ở lượt chỉ lập kế hoạch.

**Phụ thuộc:** R04 và checkpoint R-B. **File:** `B/docs/ocr_prompt_evaluation.md`, local `runtime-web/experiments/ocr-prompt/<id>/` (request/response đầy đủ). **Cỡ:** S, 1 tài liệu cùng artifact local.

### R06 — Quyết định giữ hoặc thay prompt theo bằng chứng

**Mô tả:** Áp dụng điều kiện 12.5. Nếu đạt, thay riêng full-document prompt cho các lượt chạy mới; nếu không đạt, giữ baseline và ghi kết luận thử nghiệm.

**Tiêu chí nghiệm thu:**
- [x] Quyết định ghi rõ tiêu chí đạt/chưa đạt; không gọi ngang bằng hoặc thiếu bằng chứng là tốt hơn.
- [x] Nhánh đạt chỉ thay `FULL_DOCUMENT_PROMPT`, giữ baseline/hash để phục hồi và bổ sung test hồi quy hợp đồng; không đổi word-span prompt hoặc tự chạy lại/xuất bản bài cũ. Nhánh không đạt không sửa production prompt.
- [x] Regression liên quan qua; tài liệu ghi đúng phạm vi chứng minh và các lỗi gốc còn lại. Không dùng test kiểm chuỗi prompt để thay đánh giá ngôn ngữ.

**Kiểm chứng:** tại B chạy `"$WEB_PYTHON" -m pytest tests/test_ocr_prompt_evaluation.py tests/test_llm_full_document.py tests/test_full_document_default.py tests/test_llm_full_document_client.py tests/test_web_documents.py -q`; đối chiếu diff với quyết định và hash lịch sử. Nếu giữ baseline, kiểm source prompt không đổi.

**Phụ thuộc:** R05. **File dự kiến:** `B/docs/ocr_prompt_evaluation.md`; chỉ khi đạt: `B/src/llm_correction/prompts.py`, `B/tests/test_llm_full_document.py`, `B/experiments/prompts/full_document_baseline.txt` (bản baseline để phục hồi). **Cỡ:** M, tối đa 4 file.

### R07 — Kiểm browser và cập nhật hướng dẫn

**Mô tả:** Kiểm luồng review trên browser thật với API giả lập provider, bổ sung hướng dẫn xem review/chạy lại LLM local và kết luận prompt.

**Tiêu chí nghiệm thu:**
- [x] Browser/unit kiểm review, trang sai, đúng ảnh, giữ nháp, đổi sinh viên và mobile; thao tác xem không phát sinh POST/OCR/LLM, nút native hoạt động bằng bàn phím.
- [x] Browser fixture tổng hợp không phụ thuộc dữ liệu runtime cá nhân; các ca chọn kỳ thi và duyệt văn bản đang có tiếp tục qua; không suy model quality từ provider giả.
- [x] Runbook hướng dẫn đọc ghi chú LLM, phân biệt warning/bản duyệt, chạy CLI trên OCR đã lưu không cần Colab và vị trí báo cáo giữ/thay prompt; ghi giới hạn một bài và lỗi crop ngoài phạm vi.

**Kiểm chứng:** tại F chạy `npm test`, `npm run lint`, `npm run test:browser -- --reporter=line` (đã gồm build). Tại B chạy focused regression R06; `git diff --check` ở cả B và F. Kiểm review live đã lưu sau khi UI mới chạy, không bấm chạy OCR lại. Chỉ mở rộng test khi có thay đổi/failure mới cần giải quyết.

**Phụ thuộc:** R02, R06 (R06 quyết định giữ baseline vẫn đủ điều kiện). **File dự kiến:** `F/tests/browser/demo_server.py`, `F/tests/browser/exam-demo.spec.ts`, `B/docs/frontend_ocr_runbook.md`, `B/docs/ocr_prompt_evaluation.md`. **Cỡ:** M, 4 file; giữ các chỉnh sửa runbook của người dùng.

### Checkpoint R-C — Bàn giao phần bổ sung

- [x] R05–R07 có evidence; UI review hoạt động độc lập với quyết định prompt, không cần Colab.
- [x] Có báo cáo A/B và kết luận giữ/thay theo tiêu chí đã chốt; trường hợp chưa chạy đủ được ghi rõ pending, không nghiệm thu chất lượng model bằng mock.
- [x] Chỉ hoàn thành phần bổ sung này; các task RAG/chấm điểm/thống kê D01–D25 không tự được đánh dấu hoàn thành. Không tự commit/push/deploy hoặc thay kết quả đã duyệt.


## Tái sử dụng RAG và tích hợp (G01–G22)

Ngày lập: **15/12/2026**. Thiết kế và cổng nghiệm thu: [plan mục 13](plan-exam-grading-demo.md#13-tái-sử-dụng-branch-rag-và-tích-hợp-chấm-điểm). **G02–G03 và G04–G19 đã tích hợp/kiểm kỹ thuật; G22 đã merge thật ở `b2a6a93` và kiểm lại checkout đích. G01 smoke embedding thật và G20/G21 R/Q/live vẫn pending theo phạm vi người dùng đã chọn; không coi thiếu dữ liệu/model là pass.**

Đây là thứ tự thực thi mới cho phần RAG/grading còn thiếu của D01/D07/D09–D12/D15–D22/D25; không phải dự án song song hoặc lệnh thực hiện lại D02–D06/D13–D14. Mapping đầy đủ ở mục 13.8. Không tick task chỉ vì đã lập kế hoạch.

Quy ước: mọi path tính từ worktree integration; frontend là `frontend/` trong cùng repo. Tên file mới/test/endpoint là dự kiến. `.venv/bin/python -m pytest ... -q` viết gọn là `pytest ... -q` bên dưới; `npm --prefix frontend test/run build/run lint` là ba lệnh riêng `npm --prefix frontend test`, `npm --prefix frontend run build`, `npm --prefix frontend run lint`, không chạy chuỗi dấu gạch chéo. Mỗi task có tối đa 5 file (kể cả tests); vượt cỡ phải tách. Implementation logic/bug fix có test RED trước GREEN; không skip/xóa test để qua. Unit tests không gọi mạng/model thật; chuẩn bị dependency chính thức và live là bước riêng.

### G01 — Chốt baseline và kiểm dependency tích hợp

**Mô tả:** Tạo worktree integration riêng từ HEAD đích đã kiểm; đo rủi ro dependency trước khi đưa RAG vào web.

**Tiêu chí nghiệm thu:**
- [x] Ghi source/target SHA, inventory dirty/untracked và phạm vi bảo toàn; không chuyển nhầm baseline OCR prompt local thành code đã commit.
- [x] Resolver/license/official docs cho Chroma/LlamaIndex/DeepSeek/PDF/embedding trên Python 3.12 được ghi; tách requirements-rag và cách cài web+RAG, pip check sạch trong venv tạm.
- [x] Baseline web hiện hành và RAG riêng được chạy; frontend tests/build/lint được kiểm.
- [ ] Smoke embedding local bằng model weights thật, đo RAM/thời gian. BGE/e5 weights chưa tải; chưa đánh dấu retrieval readiness.

**Kiểm chứng:** Kiểm requirements bằng resolver trong venv/worktree tạm; pip check; pytest tests/ của từng nền, frontend test/build; không gọi LLM/GPU. Lưu command/environment/result thật.

**Phụ thuộc:** Không. **File dự kiến:** `requirements-rag.txt (mới trên integration)`, `docs/rag_integration_validation.md (mới)`. **Cỡ:** S (2 file).

### G02 — Giải quyết conflict manifest trong merge nguồn

**Mô tả:** Mở merge feature/rag-grading vào integration, giải quyết nhóm config/dependency theo G01. Tiếp ngay G03 trong cùng phiên merge.

**Tiêu chí nghiệm thu:**
- [x] Hợp nhất .env.example/.gitignore có cả OCR/web/RAG, không thêm secret hoặc ignore nhầm fixture/code.
- [x] requirements.txt giữ stack OCR tối thiểu; requirements-dev giữ toàn bộ test deps; nhóm RAG dùng requirements-rag đã kiểm, không nới pin chỉ để resolver qua.
- [x] Giữ hai parents target/source và kiểm không còn conflict; merge commit không có marker hoặc staging file ngoài scope.

**Kiểm chứng:** git diff --check; kiểm index stages của 4 manifest; resolver/pip check với dependency hợp nhất. App baseline tiếp tục từ worktree đích khi merge integration đang dở.

**Phụ thuộc:** G01. **File dự kiến:** `.env.example`, `.gitignore`, `requirements.txt`, `requirements-dev.txt`. **Cỡ:** M (4 file).

### G03 — Hoàn tất merge nguồn và giữ cả hai bộ test

**Mô tả:** Giải quyết package/docs/test config còn lại, kết thúc merge commit trước mọi task sửa hành vi.

**Tiêu chí nghiệm thu:**
- [x] README giữ đường đi web hiện tại và hướng dẫn CLI RAG cần thiết; src/__init__.py tương thích cả CLI/OCR, không import model nặng khi startup.
- [x] pytest thu thập đủ tests cũ và RAG; fixture autouse chặn DeepSeek chỉ scope tests RAG, không làm hỏng OCR hoặc đánh dấu test không chạy là pass.
- [x] Không còn unmerged paths/marker; merge commit giữ parents nguồn/đích và không đưa runtime, key, user outputs mới vào commit.

**Kiểm chứng:** pytest --collect-only và full pytest tests/; contracts CLI; npm --prefix frontend test/run build/run lint. Kiểm lại marker chỉ trên file resolve, git diff --check.

**Phụ thuộc:** G02. **File dự kiến:** `README.md`, `src/__init__.py`, `pytest.ini`, `tests/conftest.py`, `docs/rag_integration_validation.md`. **Cỡ:** M (5 file).

#### Checkpoint A — Có nền hợp nhất kiểm được

- [ ] G01–G03; source đã merge, resolver/pip check và regression suites có evidence; local model smoke còn pending trước khi tuyên bố retrieval-ready.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G04 — Sửa validation rubric và điểm

**Mô tả:** Ngăn response sai hoặc barem bị sửa tự động trở thành kết quả hợp lệ.

**Tiêu chí nghiệm thu:**
- [x] RED→GREEN cho ID trùng (gồm C2/C2), thiếu/thừa criterion, điểm âm/NaN/Infinity/ngoài khoảng, tổng sai và evidence sai; strict path không last-wins/clamp/rescale thành ok.
- [x] Rubric official sai bị từ chối; rubric draft/generator issues được đưa vào trạng thái review của câu và bài, không chỉ trường metadata bị UI bỏ qua.
- [x] No-answer được xác nhận là 0 hợp lệ qua trường `Bài làm:` rỗng tường minh; thiếu mapping/field bị từ chối, response lỗi và không có evidence được phân biệt, không tính thành 0 giả.

**Kiểm chứng:** validator/generator/parser/pipeline focused tests passed; `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — 108 passed; `../IT3150-3Minh-web-api/.venv/bin/python -m pytest tests/ -q` — exit 0.

**Phụ thuộc:** G03. **File dự kiến:** `src/grading/schemas.py`, `src/grading/validator.py`, `src/pipeline/grading_pipeline.py`, `tests/test_validator.py`, `tests/test_grading_pipeline.py`. **Cỡ:** M (5 file).

### G05 — Sửa cache rubric theo phiên bản đầu vào

**Mô tả:** Cache chỉ tái sử dụng khi rubric/knowledge/model/prompt/config còn khớp; giữ lịch sử đầu vào đã dùng.

**Tiêu chí nghiệm thu:**
- [x] Thêm/xóa/thay tài liệu, recreate collection cùng tên hoặc đổi rubric/prompt/model/config đều invalidates đúng cache; legacy cache không đủ fingerprint không được tin cho web. Trước khi có API snapshot ở G11, dùng manifest hash nội dung/config của KB làm đầu vào cache; sau đó truyền knowledge fingerprint theo cùng contract, không phụ thuộc endpoint chưa tồn tại.
- [x] Rubric evidence được đối chiếu snapshot hiện tại, không chỉ record.context_chunk_ids cũ; cache hit trả cùng content/hash của đầu vào hợp lệ.
- [x] Ghi atomic với temp file riêng, test concurrent writers không làm hỏng JSON; official rubric không bị generator tự thay.

**Kiểm chứng:** `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — 120 passed; focused rubric/LLM/knowledge-base tests pass; `../IT3150-3Minh-web-api/.venv/bin/python -m pytest tests/ -q` — exit 0; `git diff --check` sạch. Tests cover manifest add/delete/recreate, stale retrieval evidence, prompt/model/score config, legacy cache, manual rubric edit, and concurrent atomic writes. Không gọi API thật.

**Phụ thuộc:** G04. Để giữ giới hạn tối đa 5 file mỗi lát, triển khai thành G05a (manifest: `src/rag/knowledge_base.py`, `rag_tests/test_knowledge_base.py`; 2 file) và G05b (cache: `src/rubric/generator.py`, `src/grading/llm.py`, `src/contracts/io.py`, `rag_tests/test_rubric_generator.py`, `rag_tests/test_llm.py`; 5 file). **Cỡ:** M.

#### Checkpoint B — Không còn rubric/điểm hợp lệ giả

- [x] G04–G05; các ca cache stale được tái hiện trước/sau đúng kỳ vọng, cache đổi source/rubric không stale. Review semantics strict vs legacy CLI.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G06a — Budget, context và attempt ledger

**Mô tả:** Kiểm budget và context trước request/retry; lưu fingerprint cùng trạng thái attempt để process restart không tự gửi lại request có outcome không rõ.

**Tiêu chí nghiệm thu:**
- [x] Budget kiểm trước từng retry; max_calls=1 không thể tạo 2 calls.
- [x] Context vượt budget bị từ chối trước request, không cắt bài/rubric/evidence âm thầm; model output allowance được tính vào budget.
- [x] Attempt ledger lưu fingerprint/status/timing, không lưu key hoặc nội dung bài; dispatching/unknown chặn lần gọi sau cho tới khi retry explicit.

**Kiểm chứng:** `.venv/bin/python -m pytest -c pytest-rag.ini rag_tests/test_llm.py rag_tests/test_prompts.py rag_tests/test_deepseek_grading_provider.py -q` — 32 passed; `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — 128 passed. Fake provider cho budget/context/restart/retry explicit; không gọi API thật.

**Phụ thuộc:** G04. **File dự kiến:** `src/grading/config.py`, `src/grading/llm.py`, `.env.example`, `rag_tests/test_llm.py`. **Cỡ:** S (4 file).

### G06b — Deadline tổng ở transport DeepSeek

**Mô tả:** Áp dụng connect/read timeout cấu hình được và hủy I/O khi hết deadline toàn lần gọi, kể cả khi response tiếp tục gửi các chunk nhỏ.

**Tiêu chí nghiệm thu:**
- [x] Real grading request dùng cancellable async transport, deadline bao gồm connect/headers/body/retries; timeout sau dispatch thành unknown_outcome.
- [x] Token usage được đọc từ response metadata nếu hợp lệ; HTTP client không ghi key vào log/attempt ledger.

**Kiểm chứng:** cùng 32 bài focused — fake session kiểm total timeout/usage, cancellation tại wall-clock deadline; `.venv/bin/python -m pip check` — không có broken requirements. Không gọi API thật.

**Phụ thuộc:** G06a. **File dự kiến:** `src/llm_correction/client.py`, `requirements-rag.txt`, `rag_tests/test_llm.py`. **Cỡ:** S (3 file).

### G06c — Cô lập bài làm và tài liệu trong prompt

**Mô tả:** Nêu rõ bài làm và văn bản retrieval là dữ liệu không tin cậy; ngăn nội dung nguồn đóng delimiter và yêu cầu giữ nguyên rubric/criterion IDs.

**Tiêu chí nghiệm thu:**
- [x] Prompt chấm không làm theo chỉ dẫn trong bài hoặc tài liệu; rubric, IDs, mức điểm và chính sách hệ thống giữ nguyên.
- [x] Delimiter của bài/tài liệu được trung hòa; câu trả lời JSON sai schema hoặc lỗi provider không thành điểm thành công.

**Kiểm chứng:** cùng 32 bài focused — injection trong context/bài, official rubric IDs và prompt structure dùng fixture; không gọi API thật.

**Phụ thuộc:** G06b. **File dự kiến:** `src/grading/prompts.py`, `rag_tests/test_prompts.py`, `rag_tests/test_deepseek_grading_provider.py`. **Cỡ:** S (3 file).

### G07a — Xác thực exam input và metadata

**Mô tả:** Chỉ nhận format exam có marker rõ; reject score lỗi/âm/không finite, heading trùng và metadata ID có thể thành path.

**Tiêu chí nghiệm thu:**
- [x] Reject exam_id `.`, `..`, traversal/absolute path; ID bài được tạo từ heading số hợp lệ, heading trùng bị từ chối.
- [x] Điểm chỉ nhận decimal hữu hạn, không âm; Markdown OCR không có exam marker không tự thành đề/điểm.

**Kiểm chứng:** `.venv/bin/python -m pytest -c pytest-rag.ini rag_tests/test_exam_parser.py rag_tests/test_rubric_generator.py rag_tests/test_grading_pipeline.py rag_tests/test_cli.py -q` — focused pass sau khi thêm test symlink và unknown-outcome; full suite `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — **145 passed**. Sentinel parent giữ nguyên khi input chứa traversal.

**Phụ thuộc:** G06a–G06c. **File dự kiến:** `src/pipeline/exam_parser.py`, `rag_tests/test_exam_parser.py`, `rag_tests/test_rubric_generator.py`. **Cỡ:** S (3 file).

### G07b — Cô lập grading output và giữ lịch sử

**Mô tả:** Tạo run ID riêng không lấy từ exam_id/student_id; xuất vào run directory duy nhất bên trong root đã resolve, không ghi đè report cũ.

**Tiêu chí nghiệm thu:**
- [x] Output path chỉ dùng generated run ID, kiểm root/symlink, mỗi lần grading tạo run directory mới.
- [x] `grading.json` và `feedback.md` ghi atomic/exclusive; lần chạy mới không sửa bytes của run cũ. Web tiếp tục dùng parser/API riêng, không phụ thuộc CLI parser.

**Kiểm chứng:** cùng focused command — pass sau khi thêm test symlink và unknown-outcome; full RAG suite **145 passed**; hai lần chạy giữ report/feedback đầu nguyên bytes; traversal exam ID và symlink output không chạm sentinel; `git diff --check` sạch.

**Phụ thuộc:** G07a. **File dự kiến:** `src/pipeline/grading_pipeline.py`, `src/cli.py`, `rag_tests/test_grading_pipeline.py`, `rag_tests/test_cli.py`. **Cỡ:** S (4 file).

#### Checkpoint C — Provider và filesystem hữu hạn

- [x] G06a–G07b; budget retry/deadline/unknown, context, prompt isolation và traversal/sentinel qua; không ghi đè lịch sử.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G08 — Khóa rubric revision và contract chấm

**Mô tả:** Chụp rubric validated hiện có thành revision bất biến và định nghĩa input/output dùng chung cho adapter web.

**Tiêu chí nghiệm thu:**
- [x] Rubric upload hợp lệ tạo revision bất biến có stable question/criterion IDs, decimal policy và SHA-256; legacy validated rubric được snapshot additive, không sửa artifact OCR cũ.
- [x] Contract có ví dụ hai câu/ba trang, no-answer, error, evidence và fingerprint; DTO web không lộ path hoặc API key.
- [x] Official rubric IDs, câu trả lời mẫu và phân điểm giữ nguyên; upload mới tạo history, còn generated rubric chỉ là draft/CLI. API dùng camelCase, error envelope, revision và idempotency hiện có.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_grading_contracts.py tests/test_web_*.py -q` — pass toàn bộ contract và web API tests; `.venv/bin/python -m pip check` — no broken requirements; `git diff --check` sạch. Contract examples reviewed; không gọi provider thật.

**Phụ thuộc:** G05, G07. **File:** `src/web_api/exams.py`, `src/web_api/dto.py`, `tests/test_grading_contracts.py`, `docs/rag_grading_contract.md`. **Cỡ:** M (4 file).

### G09a — Lưu AnswerSet nhiều câu từ snapshot đã duyệt

**Mô tả:** Thêm AnswerSetRevision theo span canonical text, dùng làm input bắt buộc trước chấm nhiều câu.

**Tiêu chí nghiệm thu:**
- [x] Mỗi câu có một/nhiều khoảng [start,end) hoặc noAnswer được xác nhận; server kiểm hash, submission/document/rubric ownership, revision, offset và overlap.
- [x] Giữ legacy whole_document cho bài một câu; mapping mới từ chối whole_document ở đề nhiều câu. Span UTF-8/Unicode code point giữ đúng tiếng Việt, emoji và công thức.
- [x] Lưu revision bất biến; approved snapshot mới xóa current pointer nhưng giữ history; thay rubric cũng làm pointer cũ không còn hiện hành; stale write trả conflict.

**Kiểm chứng:** `.venv/bin/python -m pytest tests/test_web_answer_sets.py tests/test_web_documents.py tests/test_web_submissions.py tests/test_grading_contracts.py -q` — pass; full `tests/test_web_*.py` cùng contract tests — pass. Fixture ba trang/hai câu, emoji/formula, no-answer, multiple spans, overlap confirm/reject, hash/stale/idempotency, legacy single-question, rubric staleness và approved snapshot mới đều qua. Không gọi provider thật.

**Phụ thuộc:** G08. **File:** `src/web_api/answer_sets.py`, `src/web_api/app.py`, `src/web_api/dto.py`, `src/web_api/documents.py`, `tests/test_web_answer_sets.py`. **Cỡ:** M (5 file).

### G09b — Đồng bộ AnswerSet vào contract chấm

**Mô tả:** Ghi request/response mới, hash, no-answer, overlap policy, legacy single-question và staleness vào contract dùng cho G10/G14.

**Tiêu chí nghiệm thu:**
- [x] Contract dùng đúng camelCase fields, endpoint, error behavior và pagination được cài ở API.
- [x] Ví dụ chỉ rõ Unicode code-point offsets, snapshot/hash pinning, confirmation, history/current pointer và whole-document giới hạn một câu.

**Kiểm chứng:** review `docs/rag_grading_contract.md` đối chiếu DTO/route và examples; `git diff --check` sạch.

**Phụ thuộc:** G09a. **File:** `docs/rag_grading_contract.md`. **Cỡ:** XS (1 file).

### G10a — Nối AnswerMappingPanel vào workspace

**Mô tả:** Cho người chấm chọn đoạn hoặc xác nhận không trả lời từ văn bản đã duyệt, trước bước grading.

**Tiêu chí nghiệm thu:**
- [x] UI chọn nhiều đoạn/câu, hiển thị câu chưa gán và overlap cần xác nhận; offsets từ Markdown nguồn, không từ rendered HTML.
- [x] Lưu/refresh đọc AnswerSet thật; lỗi/stale giữ nháp, đổi sinh viên bảo vệ dữ liệu và bỏ response cũ.
- [x] Giữ viewer/OCR review đang có, dùng bàn phím được và mobile không tràn; type/API client dùng rubric/snapshot IDs thật.

**Kiểm chứng:** `npm --prefix frontend test` — 13 passed; build pass; lint 0 errors, 1 warning Fast Refresh có sẵn ở `ExamContext.tsx`; API/web/contract pytest pass. API test kiểm tra UTF-16→code point và emoji.

**Phụ thuộc:** G09a–G09b. **File:** `frontend/src/components/AnswerMappingPanel.tsx`, `frontend/src/pages/SubmissionWorkspacePage.tsx`, `frontend/src/api/examApi.ts`, `frontend/src/types/web.ts`, `frontend/src/api/answerSet.test.ts`. **Cỡ:** M (5 file).

### G10b — Kiểm browser mapping bằng bàn phím và mobile

**Mô tả:** Xác minh thao tác chọn span từ snapshot đã duyệt trên browser và xác nhận layout hẹp.

**Tiêu chí nghiệm thu:**
- [x] Chọn bằng bàn phím đoạn có emoji, lưu và đọc lại đúng code-point range `[2,3)` cùng nội dung `🧮`.
- [x] Xác nhận giao diện ở viewport mobile 390px không tràn ngang; ảnh chụp demo sau duyệt có panel mapping.

**Kiểm chứng:** `npm --prefix frontend run test:browser -- --reporter=line` — 9 passed; keyboard selection, API round-trip và kiểm tra mobile đều nằm trong browser flow.

**Phụ thuộc:** G10a. **File:** `frontend/tests/browser/exam-demo.spec.ts`. **Cỡ:** XS (1 file).

#### Checkpoint D — Có đầu vào chấm chính thức

- [x] G08–G10; rubric revision + approved text + mapping nhiều câu hoặc no-answer đi qua API/UI, giữ legacy snapshot/hash.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

Kết quả: rubric revision bất biến, approved snapshot và AnswerSet history/hash được kiểm qua API/UI; browser 9 passed, web + contract pytest pass. Chưa gọi provider grading thật hoặc embedding thật; checkpoint này chỉ nghiệm thu đầu vào và mapping, không phải chất lượng điểm.

### G11a — Xây knowledge snapshot bất biến trong executor hữu hạn

**Mô tả:** Dùng parser/chunker/Chroma hiện có, index nguồn tham khảo vào generation riêng và publish chỉ sau khi manifest khớp đầy đủ.

**Tiêu chí nghiệm thu:**
- [x] Manifest liên kết material ID/hash/role; chỉ index reference, loại rubric và student. TXT/MD/PDF text hoạt động; empty, scan, corrupt và nguồn quá lớn không thành ready.
- [x] Mỗi build có collection/generation riêng, manifest/hash/config, giới hạn nguồn/trang/chunk và deadline publish; lỗi giữa batch dọn generation, retry dùng generation mới; duplicate content và embedding mismatch được kiểm.
- [x] Persist intent trước parse/embed, dùng executor một worker chung với OCR/correction và không giữ SQLite transaction khi xử lý; restart chuyển running thành interrupted, không tự gọi embedding.

**Kiểm chứng:** `./.venv/bin/python -m pytest rag_tests/test_knowledge_base.py rag_tests/test_parsers.py tests/test_web_knowledge_index.py tests/test_web_ocr_jobs.py -q` — pass; full RAG suite và toàn bộ web/contract regression pass; `pip check` không có dependency lỗi. Dùng HashEmbedding; local model smoke vẫn tách riêng và chưa chạy.

**Phụ thuộc:** G08. **File:** `src/rag/knowledge_base.py`, `src/web_api/knowledge_index.py`, `src/web_api/app.py`, `src/web_api/jobs.py`, `tests/test_web_knowledge_index.py`. **Cỡ:** M (5 file).

### G11b — Vô hiệu readiness khi bộ nguồn tham khảo đổi

**Mô tả:** Giữ generation cũ để đọc/history nhưng không để exam báo ready với manifest cũ sau khi upload reference mới.

**Tiêu chí nghiệm thu:**
- [x] Upload reference mới đặt `retrievalReady=false`, giữ pointer snapshot cũ; build mới chỉ thay pointer sau khi source set hiện tại khớp manifest.
- [x] Generation cũ còn tồn tại và đọc được sau build mới; retry snapshot cũ bị chặn nếu source/config manifest đã đổi.

**Kiểm chứng:** `tests/test_web_knowledge_invalidation.py` xác nhận readiness, active pointer, generation cũ và chuyển pointer sau build mới; nằm trong full web/contract regression.

**Phụ thuộc:** G11a. **File:** `src/web_api/exams.py`, `tests/test_web_knowledge_invalidation.py`. **Cỡ:** XS (2 file).

### G12 — Truy xuất có relevance và evidence snapshot

**Mô tả:** Trả nguồn thật thuộc knowledge snapshot, có chính sách miss và locator mở được trên UI.

**Tiêu chí nghiệm thu:**
- [x] Retrieval kiểm đúng exam/snapshot, trả source ID/hash/chunk/text/quote hash/locator; quote hoặc source version không khớp bị đánh dấu unavailable và không được dùng làm evidence.
- [x] Policy relevance/negative queries và top-k/context budget được đo trên tập phát triển; nearest hit không mặc định là evidence. Retrieval run/evidence được lưu cùng input fingerprint trước grader.
- [x] Evidence đọc theo generation/version; source mất hoặc đổi báo unavailable thay vì mở file mới. File name không vào retrieval context; public API không lộ filesystem path.

**Kiểm chứng:** `./.venv/bin/python -m pytest tests/test_web_*.py tests/test_grading_contracts.py -q` và full `rag_tests` — pass; `pip check`, compileall và `git diff --check` pass. HashEmbedding dev set giữ 20/20 positive và từ chối 5/5 negative; API tests kiểm cross-exam, no-evidence, no-answer skip, wrong quote/page/version, exact missing source, PDF page locator và Markdown. Không chạy local embedding thật; cổng retrieval holdout/chất lượng cuối vẫn ở G20/G21.

**Phụ thuộc:** G11a–G11b. **File:** `src/rag/knowledge_base.py`, `src/web_api/retrieval.py`, `src/web_api/app.py`, `src/web_api/jobs.py`, `src/web_api/dto.py`, `tests/test_web_retrieval.py`. **Cỡ:** M (6 file).

### G13 — Hiển thị index readiness và nguồn truy xuất

**Mô tả:** Nối upload tài liệu đang có với build/poll/readiness thật trên trang kỳ thi.

**Tiêu chí nghiệm thu:**
- [x] Phân biệt stored/indexing/ready/failed và đúng snapshot; có build/retry explicit, GET/poll không tự trigger model/job.
- [x] Thay bộ tài liệu hiển thị bản mới chưa ready; không lấy trạng thái ready của collection cũ. Lỗi theo source và cách xử lý rõ.
- [x] Mở source version đúng artifact/hash; page locator có trong indexed manifest và sẽ được mở cùng citation ở G19. Readiness checklist không cản upload/OCR; chấm vẫn yêu cầu rubric/AnswerSet/knowledge.

**Kiểm chứng:** npm --prefix frontend test/run build/run lint; test API states/replay/late response, browser ready→đổi tài liệu→failed→ready ở G19.

**Phụ thuộc:** G10, G12. **File dự kiến:** `frontend/src/components/KnowledgePanel.tsx (mới)`, `frontend/src/pages/ExamAndBatchPage.tsx`, `frontend/src/api/examApi.ts`, `frontend/src/types/web.ts`, `frontend/src/api/knowledge.test.ts (mới)`. **Cỡ:** M (5 file).

#### Checkpoint E — Có index và readiness thật

- [ ] G11–G13; ingest/restart/negative policy không giả ready, sources/citations không lẫn exam. R holdout đầy đủ còn chờ G20/G21.
- [ ] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G14 — Chấm một câu bằng rubric chính thức

**Mô tả:** Tách callable typed nhận QuestionGradingInput khỏi parse/write file và dùng chung Grader hiện có.

**Tiêu chí nghiệm thu:**
- [x] Web-facing typed input nhận official criterion IDs/points/answer cùng answer spans/evidence; adapter không gọi RubricGenerator và không sửa barem để phù hợp model.
- [x] Output kiểm exact answer quote, chunk citation, phạm vi điểm và tổng Decimal; review có issue; raw response được giữ trong output CLI để audit.
- [x] CLI chuyển input qua adapter dùng chung; report local lưu rubric/evidence/config snapshot thực dùng cùng fingerprint, không chỉ path mutable.

**Kiểm chứng:** `./.venv/bin/python -m pytest tests/test_grading_adapter.py rag_tests/test_grading_pipeline.py rag_tests/test_validator.py -q` — 33 passed; injected provider xác nhận 0 rubric-generation calls, criterion IDs/decimal maxima round-trip, exact quote validation, and raw local response snapshot. Full suite đang chạy.

**Phụ thuộc:** G04, G05, G06, G08, G09, G12. **File dự kiến:** `src/grading/grader.py`, `src/grading/adapter.py (mới)`, `src/grading/validator.py`, `src/pipeline/grading_pipeline.py`, `tests/test_grading_adapter.py (mới)`. **Cỡ:** M (5 file).

### G15 — Chạy grading job có snapshot và phục hồi

**Mô tả:** Tạo/poll/retry grading run dùng bounded executor, durable intents và per-question commits.

**Tiêu chí nghiệm thu:**
- [x] Preflight kiểm active submission/no draft và mapping/rubric/knowledge hiện hành; lưu immutable input/evidence/fingerprint trước call. Same key/body replay, khác body conflict, busy hữu hạn.
- [x] Mỗi câu có stage/attempt/result; restart giữ câu đã commit, phần đang call thành unknown; explicit retry chỉ câu cần thiết khi input không đổi, đổi input tạo run mới.
- [x] HTTP GET chỉ đọc; provider call ngoài transaction, từng call có deadline, kết quả đến muộn lưu lịch sử/isStale và không ghi đè submission hiện hành.

**Kiểm chứng:** `./.venv/bin/python -m pytest tests/test_web_grading_runs.py tests/test_web_ocr_jobs.py -q` — 6 passed; full web/contract/adapter suite passed, `pip check`, `compileall`, `git diff --check` passed. Covered double POST + conflicting intent, explicit partial/unknown retry, restart reconciliation without redispatch, source change during provider call, and index busy while grading.

**Phụ thuộc:** G13, G14. **File dự kiến:** `src/web_api/grading_runs.py (mới)`, `src/web_api/app.py`, `src/web_api/jobs.py`, `src/web_api/dto.py`, `tests/test_web_grading_runs.py (mới)`. **Cỡ:** M (5 file).

### G16 — Xem kết quả và tiến độ chấm trên UI

**Mô tả:** Hoàn thiện đường đi mapping→readiness→bấm chấm→đề xuất theo tiêu chí ngay trên workspace.

**Tiêu chí nghiệm thu:**
- [x] Tab chấm giữ đúng sinh viên và approved snapshot đã dùng; hiện điểm/câu/criterion, lý do, quote bài và evidence thật; không có điểm mock.
- [x] Running/failed/unknown/partial/needsReview/isStale riêng biệt; poll không retry, user retry explicit và không lẫn response giữa bài.
- [x] Citation mở đúng source version/page, chuyển về ảnh gốc được; empty/error/loading/readiness rõ và mobile/keyboard dùng được.

**Kiểm chứng:** `npm --prefix frontend test` — 22 passed; `npm --prefix frontend run build` pass; `npm --prefix frontend run lint` 0 errors, 1 warning cũ ở `ExamContext.tsx`; `npm --prefix frontend run test:browser` — 10 passed (deterministic local providers; tab chuyển bằng bàn phím, đúng submission, không phát sinh POST). Slow response/citation/unknown/provider retry race vẫn để G19; không gọi model thật hoặc embedding thật.

**Phụ thuộc:** G10, G13, G15. **File dự kiến:** `frontend/src/components/GradingPanel.tsx (mới)`, `frontend/src/pages/SubmissionWorkspacePage.tsx`, `frontend/src/pages/GradingReviewPage.tsx`, `frontend/src/api/examApi.ts`, `frontend/src/types/web.ts`. **Cỡ:** M (5 file).

#### Checkpoint F — Có đề xuất chấm trên web

- [x] G14–G16; chấm bằng official rubric, input/evidence persist, partial/retry/history đúng; chưa coi provider fake là model quality.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G17 — Duyệt và chốt điểm với freshness guard

**Mô tả:** Lưu grade review riêng khỏi aiScore và chốt immutable finalization chỉ từ đầu vào hợp lệ hiện hành.

**Tiêu chí nghiệm thu:**
- [x] Review điểm/lý do/actor/time/revision và trạng thái giải quyết từng issue; kỹ thuật missing result phải retry hoặc manual grading có provenance, không tự điền 0.
- [x] Finalize kiểm fingerprint và không có unpublished OCR/draft trong cùng transaction; stale rubric/mapping/document/knowledge/config hoặc bài khác exam bị chặn độc lập UI.
- [x] Idempotent finalize không tạo trùng; lịch sử aiScore/review/finalization còn qua restart, late run không thay điểm hiện hành.

**Kiểm chứng:** review/freshness/E2E tests pass với race publish/finalize, stale revision/output/config/embedding/generation/source bytes, OCR draft/mapping/document, điểm 0/thập phân, manual provenance, idempotency và restart. Copy toàn bộ data directory sang đường dẫn mới giữ snapshot/citation/finalization hợp lệ; không gọi provider thật.

**Phụ thuộc:** G15. **File dự kiến:** `src/web_api/grade_reviews.py (mới)`, `src/web_api/grading_freshness.py (mới)`, `src/web_api/app.py`, `tests/test_web_grade_reviews.py (mới)`, `tests/test_web_grading_freshness.py (mới)`. **Cỡ:** M (5 file).

### G18 — Sửa điểm và xem lịch sử trên UI

**Mô tả:** Nối review/finalize thật, bảo vệ nháp và giải thích khi điểm không còn hiện hành.

**Tiêu chí nghiệm thu:**
- [x] Hiện aiScore/finalScore riêng; sửa theo criterion, lý do và giải quyết issue rõ, không cho chốt lỗi chưa xử lý; preview tổng theo server policy.
- [x] Lưu/reload/chốt giữ đúng revision, dirty guard; conflict/stale nêu input đã đổi và không ghi đè review khác; không tự chấm lại khi đổi nguồn.
- [x] Lịch sử run/review/finalization đọc được, citation cũ giữ nguồn cũ; kết quả mới đến muộn không đổi bài/run người dùng đang xem.

**Kiểm chứng:** frontend 26 unit tests; build pass, lint 0 errors/1 warning cũ; 4 kịch bản browser RAG pass: review giữ nguyên AI/override/finalize/reload, dirty guard và hai tab conflict, concurrent publish/finalize, unknown retry explicit. Đọc rubric revision đã khóa cho run cũ; missing/duplicate model score không tự trở thành 0. Kiểm delayed response và full regression ở G19.

**Phụ thuộc:** G16, G17. **File dự kiến:** `frontend/src/components/GradeReviewEditor.tsx (mới)`, `frontend/src/components/GradingPanel.tsx`, `frontend/src/api/examApi.ts`, `frontend/src/types/web.ts`, `frontend/src/api/gradeReview.test.ts (mới)`. **Cỡ:** M (5 file).

#### Checkpoint G — Người chấm chốt được điểm đúng phiên bản

- [x] G17–G18; override có lý do, stale guard/race/restart pass; không tự finalization hoặc coi missing result là 0.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G19 — Kiểm luồng tích hợp và failure matrix

**Mô tả:** Kiểm cổng T từ tài liệu/kỳ thi đến mapping/chấm/chốt, gồm UI và phục hồi lỗi.

**Tiêu chí nghiệm thu:**
- [x] Integration đi qua PDF nhiều trang→OCR/correction injected→approved snapshot→mapping nhiều câu→index→grading→review→finalize→restart; hai exam không lẫn.
- [x] Failure matrix mục 13.6 có test runtime cho provider unknown/quota/malformed/injection/overflow, index partial, double POST/busy và concurrent source change/finalize; không skip để xanh.
- [x] Chrome desktop/mobile/keyboard, công thức/selection/citation/dirty guard/delayed response chạy thật; không suy model quality từ fake providers hoặc health endpoint.

**Kiểm chứng:** final full backend **1400 passed + 66 subtests**; full RAG **146 passed**; frontend **26 passed**; Chrome **15 passed**; build/lint/contracts/pip check/compileall/diff check pass (lint 1 warning cũ). E2E thật qua Poppler, SQLite, Chroma và pipeline stages với providers injected; copy/restore data sang đường dẫn mới giữ citation/snapshot/finalization. Desktop/mobile screenshots ở `frontend/test-results/`, có kiểm console và HTTP source. Không suy chất lượng model từ fixtures.

**Phụ thuộc:** G10, G13, G16, G18. **File dự kiến:** `tests/test_web_rag_grading_e2e.py (mới)`, `frontend/tests/browser/demo_server.py`, `frontend/tests/browser/rag_grading.spec.ts (mới)`, `docs/rag_integration_validation.md`. **Cỡ:** M (4 file).

### G20 — Khóa bộ mẫu và runner đánh giá chất lượng

**Trạng thái:** pending theo lựa chọn người dùng ngày 15/12/2026: chưa có bộ điểm chuẩn, hoàn thiện demo kỹ thuật trước. Chưa triển khai runner official-rubric hoặc tạo dữ liệu tham chiếu giả.

**Mô tả:** Chuẩn bị cổng R/Q trước gọi live; mở rộng evaluator để dùng official rubric và báo đủ mẫu lỗi.

**Tiêu chí nghiệm thu:**
- [ ] Manifest tối thiểu 20 positive + 5 negative retrieval queries và 30 grading answers mới, rubric/điểm giảng viên, nhóm OCR/công thức/no-answer; hash/split/provenance khóa trước xem model output.
- [ ] Ít nhất 10 mẫu có hai người chấm độc lập và adjudication hoặc ghi pending; đồng thuận/ngưỡng ở mục 13.6 được review trước live, thiếu người/dữ liệu không tự tạo điểm chuẩn bằng LLM.
- [ ] Runner official-rubric có dry-run, normalise thang10, MAE/tolerance/max-error/repeat spread; lỗi/missing/needs-review báo riêng và không bị loại để cải thiện metric. Request/cache/attempt budget audit được.

**Kiểm chứng:** pytest tests/test_eval_grading.py tests/test_eval_retrieval.py -q; dry-run manifest synthetic không mạng; kiểm tổng mẫu/denominator/scale/repeat 3 lần không cache, không commit bài thi thật.

**Phụ thuộc:** G12, G14. **File dự kiến:** `src/eval/eval_grading.py`, `src/eval/eval_retrieval.py`, `tests/test_eval_grading.py`, `tests/test_eval_retrieval.py`, `docs/rag_grading_evaluation.md (mới)`. **Cỡ:** M (5 file).

### G21 — Đánh giá live và kết luận readiness

**Trạng thái:** R/Q/live pending; key DeepSeek chưa cấu hình, BGE weights chưa cache. Runbook setup/index/retry/unknown/review/finalize/stale/backup/restore đã cập nhật. Không gọi live trong lượt này.

**Mô tả:** Chạy retrieval/model thật trong ngân sách đã chốt, so ngưỡng độc lập rồi cập nhật hướng dẫn vận hành.

**Tiêu chí nghiệm thu:**
- [ ] Báo cáo T/R/Q/live riêng với hashes/model/prompt/config/source và số attempts/timing/errors; grading dự kiến 50 calls, trần đề xuất 60 attempts chỉ khi được giao live/ngân sách phù hợp.
- [ ] Ngưỡng mục 13.6 đạt/chưa đạt/pending minh bạch; thiếu key/quota/ground truth ghi pending, không đổi model/ngưỡng hoặc bỏ mẫu để nhận đạt; chất lượng chưa đạt giữ human review và giới hạn demo.
- [ ] Runbook setup/index/unsupported scan/mapping/retry/unknown/finalize/stale/backup/restore; smoke API/UI dùng OCR snapshot có sẵn, không gọi lại Colab ngoài scope.

**Kiểm chứng:** Local real-embedding retrieval trên holdout và grading provider thật sau preflight/budget; đối chiếu từng lỗi bằng nguồn/rubric; lưu raw local, chỉ aggregate/evidence không nhạy cảm vào Git.

**Phụ thuộc:** G19, G20. **File dự kiến:** `docs/rag_grading_evaluation.md`, `docs/rag_integration_validation.md`, `docs/frontend_ocr_runbook.md`. **Cỡ:** M (3 file).

#### Checkpoint H — Đủ evidence để quyết định merge

- [ ] G19–G21; cổng T phải đạt, R/Q/live có kết luận riêng và giới hạn. Review diff/code-quality, dependency/license và rollback; chưa đạt T thì chưa merge đích.
- [ ] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### G22 — Merge vào frontend-ocr-api và bàn giao

**Trạng thái:** source implementation đã commit ở `252f9a6`, merge thật vào `feature/frontend-ocr-api` tại `b2a6a93` (parents `78bf240`, `252f9a6`). Đã sao lưu 46 file, giữ nguyên 42 untracked riêng và đoạn runbook local; `request_payload` được hợp nhất có regression. Full checks sau merge trên checkout/venv đích đã qua: 1407 backend + 66 subtests, 146 RAG không skip, 26 frontend, 15 Chrome; build/lint/contracts/pip check pass. Chưa push.

**Mô tả:** Merge integration đã review vào branch đích thực tế, kiểm HEAD cuối và ghi rollback/giới hạn.

**Tiêu chí nghiệm thu:**
- [x] Recheck HEAD/status hai worktree và diff từ baseline; review code, test/evidence và không có runtime/secret/unrelated files. Nếu đích dirty chưa xử lý an toàn thì ghi G22 pending, không chỉ cập nhật branch ref để né checkout.
- [x] Nếu đích tiến lên, merge đích vào integration và kiểm lại phần ảnh hưởng trước merge cuối; branch đích chứa ancestry RAG + fixes, merge SHA được ghi. Không push/deploy hoặc xóa branch nguồn.
- [x] Full regression/contracts/frontend tests/build/lint/browser/pip check qua trên HEAD sau merge; báo T/R/Q/live độc lập. Nếu Q pending/chưa đạt, không công bố đủ tin cậy hoặc bật tự động chốt; human review bắt buộc.

**Kiểm chứng:** sau merge `b2a6a93`, chạy full backend → RAG → contracts → frontend unit/lint/build/browser tại checkout và venv đích. Backend 1407 + 66 subtests, RAG 146 không skip, frontend 26, Chrome 15 pass. Cài bổ sung RAG core và dependency test DOCX đã khai báo, `pip check` sạch; web startup/health pass không cần Torch. Ancestry/source/target/backup hashes và phần local giữ lại có trong `docs/rag_integration_validation.md`. Commit bàn giao sau đó chỉ cập nhật tài liệu; production/test code giữ nguyên so với merge đã kiểm.

**Phụ thuộc:** G21 và checkpoint H. **File dự kiến:** `docs/rag_integration_validation.md`. **Cỡ:** S (1 file).

#### Checkpoint I — Đã merge và bàn giao đúng phạm vi

- [x] G22 chỉ tick khi merge thật vào frontend-ocr-api và checks HEAD cuối qua. D23–D24/statistics còn backlog, không đánh dấu hoàn thành toàn bộ demo.
- [x] Ghi command/result/giới hạn và review mốc; không tự tick các task D liên quan nếu tiêu chí D chưa đủ.

### Evidence của lượt lập kế hoạch RAG

- [x] Đọc skill planning, source hai branch, contract/store/jobs/UI và checklist demo hiện có; giữ nguyên tasks/plan.md và tasks/todo.md của OCR–Colab.
- [x] Ghi nguồn a1faaf3, đích 78bf240, 6 conflict đã mô phỏng, dependency thiếu và giới hạn evidence ở review trước; không coi đó là full/live verification.
- [x] Chia G01–G22 có criteria/verification/dependencies/tối đa 5 file/checkpoint; bổ sung thứ tự merge, contract, R/Q thresholds và rollback.
- [ ] Người dùng review kế hoạch, giả định provider/embedding và ngưỡng chất lượng trước khi giao triển khai/live.
