# Evidence triển khai workflow giảm thao tác

## Nền ngày 18/12/2026 và phép đo baseline (U00)

- HEAD trước lượt triển khai: `55e8674a1dd81e44170d4252613791fc9a57d0af`, branch `feature/frontend-ocr-api`.
- Working tree đã có nhiều thay đổi tracked và untracked gồm frontend, RAG/grading, API và kế hoạch. Không reset hoặc commit gộp những thay đổi đó.
- Tại lượt khảo sát trước: build và 19 browser scenarios qua với OCR/LLM giả; đã tái hiện mất mapping chưa lưu khi chuyển tab và mất đề chưa lưu khi rời trang.
- **Baseline kịch bản chuẩn (1 kỳ thi, đề 5 câu, 10 bài PDF nhiều trang, luồng cũ trước automation):**
  - Tạo kỳ thi & nhập thủ công 5 câu hỏi (`RubricGenerationPanel` từng câu) + tạo rubric + duyệt: **21 thao tác điều khiển** (4 trường kỳ thi + 1 tạo, 4 lần thêm câu + 10–15 ô đề/điểm/đáp án + 1 tạo rubric + 1 duyệt; 100% nội dung đề phải gõ hoặc cắt dán từng câu).
  - Tải 10 PDF: **4 thao tác** (vào trang upload, chọn 10 file, bấm tạo, quay lại kỳ thi).
  - Xử lý, duyệt, gán 5 câu thủ công, chuyển tab chấm và chốt cho 10 bài (`25 thao tác/bài` = mở bài 1 + OCR 1 + Hiệu chỉnh 1 + Duyệt 1 + chọn/gán 5 câu 15 + Lưu mapping 1 + tab Chấm 1 + Chấm 1 + Lưu review 1 + Chốt 1): **250 thao tác** (phải đợi máy xong OCR mới bấm Hiệu chỉnh, đợi chấm mới chốt, chưa có batch/proposal/chốt-chuyển-bài).
  - **Tổng baseline luồng cũ:** **275 thao tác điều khiển** (chưa tính bước cài môi trường), phải giữ tab mở xuyên suốt các bước OCR/chấm và phải gõ/chọn thủ công toàn bộ 5 câu × 10 bài (50 lượt chọn đoạn). Thời gian chờ máy phụ thuộc provider thật (không suy từ mock). Mục tiêu giảm >= 50% thao tác sẽ được đối chiếu lại tại U28 trên cùng kịch bản bằng Playwright action log.

## Lát cắt đang thực hiện: API nháp

- RED: `tests/test_web_drafts.py` thất bại vì chưa có endpoint. Sau đó test finalization thất bại vì còn cho phép chốt khi có văn bản nháp khác bản duyệt.
- GREEN: `.venv/bin/python -m pytest tests/test_web_drafts.py tests/test_web_exam_delete.py tests/test_web_grading_freshness.py -q` qua; kiểm riêng draft có bài test hai phiên cùng revision, restart, idempotency và xóa kỳ thi.
- Regression tập trung bổ sung: `.venv/bin/python -m pytest tests/test_web_drafts.py tests/test_web_documents.py tests/test_web_answer_sets.py tests/test_web_grading_runs.py tests/test_web_grade_reviews.py tests/test_web_exam_delete.py -q` qua.
- Giới hạn: chưa có giao diện autosave, xử lý xung đột, giải quyết nháp sau publish, xác thực base hash hoặc gán câu tự động. Chưa nghiệm thu U00/U01 và chưa chạy full regression cho thay đổi này. Không gửi request đến provider thật.

## Phần giao diện và danh sách tiếp tục thực hiện

- Nháp đề/đáp án/rubric được tự lưu theo revision; nháp chưa đồng bộ có bản dự phòng theo tab trong `sessionStorage`. Xung đột giữa hai tab giữ nội dung chưa đồng bộ và hiển thị thông báo, chưa có giao diện hợp nhất tự động.
- Giữ và tự lưu nháp phân đoạn theo snapshot/rubric/AnswerSet; chuyển tab không làm mất state. Backend chặn chốt từ phân đoạn cũ khi có nháp chưa áp dụng. Chưa tự lưu toàn bộ văn bản OCR hoặc hoàn thiện lifecycle U03.
- Dán đề và đáp án; tách theo các tiêu đề `Câu N:`/`Bài N:` và điểm có dạng `(N điểm)`. Câu thiếu điểm giữ giá trị 0 để người dùng bổ sung; cảnh báo nội dung ngoài các câu. Có thể tải tệp UTF-8 TXT/MD; PDF/Word và phân tích LLM theo tài liệu chưa được triển khai.
- Tìm MSSV/tên, lọc trạng thái và phân trang trên danh sách kỳ thi; sidebar tìm và phân trang. API test có 205 bài; chưa có tổng hợp trạng thái chấm/điểm cho U16/U23.
- Kiểm thử frontend: `npm --prefix frontend test` 35 tests, lint 0 lỗi/1 warning Fast Refresh đã có; browser tổng hợp sẽ ghi lại riêng sau khi hoàn tất.

## OCR một thao tác và queue thử nghiệm

- OCR đủ trang tự nối hiệu chỉnh khi người dùng chọn nút tương ứng; OCR partial giữ kết quả và đợi thao tác retry. Kiểm thử dùng provider giả, gồm browser một bài.
- Admission queue mặc định tắt, có kiểm đồng thời tám yêu cầu cho một bài và giới hạn 200; dispatcher được kiểm luồng hoàn chỉnh, FIFO theo lượt bài và không gọi lại run gián đoạn. Trạng thái interrupted được báo unknown thay vì khẳng định thất bại.
- Đã kiểm pause/resume/cancel mục chưa dispatch và từ chối pause/cancel mục đang chạy. Chưa có thử kill process thật, fairness theo stage, retry/batch và xử lý cấu hình lỗi chung; chưa nghiệm thu U04–U07.

- Full backend suite `.venv/bin/python -m pytest -q` đã qua trước khi bổ sung điều khiển queue; focused tests queue, dispatcher và xóa kỳ thi qua sau thay đổi. Chưa coi đây là nghiệm thu U29.

## Thử quy tắc phân đoạn

- Hai fixture kiểm heading đảo thứ tự, emoji/toán, đoạn nhiều dòng, câu thiếu, heading trùng và heading ngoài danh sách. Offset theo Unicode code point; nội dung không gán được trả riêng, không tự kết luận bỏ câu.
- Đây là hàm thử nghiệm chưa nối API hoặc UI, chưa có corpus đánh giá độc lập và chưa xác nhận chất lượng trên bài thật.
- Sau bổ sung điều khiển hàng đợi và hàm phân đoạn: 22 focused tests cho nháp, queue, dispatcher, OCR và phân đoạn qua; `npm --prefix frontend run build` và `git diff --check` qua. Bộ browser tổng hợp ở mốc trước đó có 29 kịch bản qua; nút OCR + hiệu chỉnh được kiểm riêng qua browser. Các kiểm thử này không thay thế ma trận U29.

## Tự lưu văn bản OCR

- Nháp văn bản được lưu độc lập với nháp phân đoạn; cả hai cùng được kiểm tra trước chấm/chốt. UI khôi phục nháp theo bài, giữ sửa tay khi poll và cảnh báo nếu nháp thuộc lượt xử lý khác.
- RED/GREEN: kiểm thử API cho hai nháp độc lập và kiểm thử trình duyệt sửa văn bản, reload, chuyển bài và quay lại. Bộ `tests/test_web_drafts.py`, `tests/test_web_grading_freshness.py`, `tests/test_web_exam_delete.py` qua 24 test; `exam-demo.spec.ts` và `workflow-drafts.spec.ts` qua 21 test. Build và lint qua; lint có một warning Fast Refresh đã tồn tại.
- Chốt hợp đồng API tại [workflow_automation_contract.md](workflow_automation_contract.md), runbook rollout tại [frontend_ocr_runbook.md](frontend_ocr_runbook.md).

## Tổng hợp triển khai và đo lường U01–U30 (18/12/2026)

- **U01–U03 (Nháp, xung đột & navigation guard):** Server lưu nháp đề/văn bản/phân đoạn có revision/CAS/`baseStale`/`staleReasons`/DELETE và flag `WORKFLOW_DRAFTS_ENABLED`; trình duyệt tự lưu scoped + IndexedDB + TTL 7 ngày, banner hòa giải xung đột 2 tab, và `useBlocker` qua `createBrowserRouter` bảo vệ Back/Forward.
- **U04–U09 (Hàng đợi bền vững, single-stage dispatch, phục hồi crash & batch):** Admission giới hạn 200 mục (`WORKFLOW_QUEUE_FULL`), `WorkflowDispatcher` chạy 1 heavy stage tại 1 thời điểm chung với manual jobs, tái dùng artifacts theo `inputFingerprint`, tạm dừng stage khi gặp lỗi cấu hình chung (`SHARED_CONFIG_ERRORS`), yêu cầu `retryUnknown: true` với `attemptLog`, xử lý `SIGKILL` subprocess crash thật thành `unknown_outcome`, và `BatchProcessingPanel` theo dõi pause/resume/cancel tuần tự cả kỳ thi.
- **U10–U12 (Đề xuất Gán câu rule + LLM):** `answer_segmentation.py` hỗ trợ heading đảo thứ tự, Unicode code points, nhiều đoạn/câu và marker trang; `mapping_suggestions.py` định vị exact quote chống bịa/mơ hồ từ `StructuredLLM`; `AnswerMappingPanel` đánh dấu vùng gán/chưa gán và chuyển trang nguồn.
- **U13–U17 (Duyệt & chấm 1 bước, tìm kiếm toàn kỳ thi, Chốt & mở bài tiếp):** `review_commands.py` + `workflow_grading.py` gộp duyệt snapshot + AnswerSet + khởi tạo grading workflow trong 1 transaction; `submission_queries.py` phục vụ filter/search/summary 201 bài và điều hướng bài kế tiếp (mở tab `ocr` hoặc `grading` tùy trạng thái bài kế tiếp).
- **U18–U22 (Chuẩn bị đề từ dán/PDF/DOCX/TXT/MD & nối rubric):** `exam_source_extraction.py` giới hạn `30 MiB` / `100` trang / `200.000` ký tự, XML an toàn cho `.docx` (defusedxml, không fetch ngoài/macro), tách đề/đáp án có provenance, dừng ở `needs_structure_review` khi thiếu điểm/lệch tổng và tự nối sang `rubric-generation` nháp khi đủ cấu trúc.
- **U23–U27 (Bảng điều phối, invalidation, bảng điểm CSV, nhãn nghiệp vụ, mobile 390px & bàn phím):** `WorkflowSummary` + URL query params + `GradebookPanel` + CSV UTF-8 BOM bảo vệ formula injection (`= + - @ \t \r`) và giữ số 0 đầu MSSV; `workflow_freshness.py` bảo vệ race đổi rubric giữa chừng và giữ nguyên `rubric_only` khi đổi tài liệu tham chiếu RAG; `workflowMessages.ts` thống nhất **Gán câu / Lượt chấm / Bản đã duyệt**; mobile 390px không tràn ngang, giữ nguyên nháp khi đổi vùng ảnh/nội dung.
- **U28 (Đo mức giảm thao tác trên kịch bản chuẩn 1 kỳ thi, đề 5 câu, 10 PDF 2 trang — Chrome + server local, provider OCR/LLM giả lập):**
  - Baseline luồng cũ (U00): **275 thao tác điều khiển** (100% nội dung đề và toàn bộ phân đoạn 5 câu × 10 bài chọn/gõ tay).
  - Luồng mới (`frontend/tests/browser/workflow-usability.spec.ts`): **107 thao tác điều khiển** (**giảm 61,1%**, vượt mục tiêu >= 50% ngay cả khi OCR giả lập chỉ trả 1 dòng ngắn nên test phải xác nhận tay từng câu), **0 ký tự phải nhập lại**, thời gian thao tác chủ động `7.445 ms`, thời gian chờ máy mock `18.095 ms` (không suy diễn thời gian/chất lượng provider thật từ mock). Toàn bộ bộ browser suite chạy `41 passed` trên Chrome Playwright sau bản sửa cuối cùng.
- **U29–U30 (Ma trận lỗi, 201 bài & rollout kiểm soát):** `tests/test_web_workflow_e2e.py`, `tests/test_web_workflow_recovery.py`, `tests/test_web_workflow_invalidation.py`, `tests/test_web_gradebook.py`, `tests/test_web_workflow_config.py` và `GET /api/v1/workflow-config` kiểm chứng kill/restart, double-click idempotency, queue full 200, batch lỗi 1/10, stale mid-flight, thiếu artifact disk, 201 bài, legacy/RAG/rubric-only và tắt flags vẫn giữ lịch sử + sao lưu/phục hồi.

## Trạng thái các mục còn chờ (Pending — không tự nghiệm thu)

- **U31 & G20/G21 (Pilot chất lượng với giảng viên và provider thật):** **PENDING** — chưa gọi OCR/LLM trả phí trên dữ liệu thật có gán nhãn và chưa có đánh giá con người về độ chính xác tách câu, gán câu và chấm điểm. Không đánh đồng kỹ thuật đạt (U00–U30) với chất lượng đầu ra của mô hình thật.
