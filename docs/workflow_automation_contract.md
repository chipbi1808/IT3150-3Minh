# Hợp đồng workflow giảm thao tác (U00–U30)

Ngày cập nhật: 18/12/2026. Tài liệu này chốt toàn bộ contract giữa frontend, backend, hàng đợi bền vững và kiểm thử hồi quy cho kế hoạch U00–U30 (mục 15 của `tasks/plan-exam-grading-demo.md`). Các đường dẫn legacy hiện tại vẫn giữ nguyên tương thích.

## 1. Quy ước chung: Revision, Idempotency, Lỗi và Khôi phục

- **Revision & CAS:** Mọi mutation có thể tranh chấp đều kiểm tra `revision` (hoặc `submissionRevision` / `reviewRevision` / `rubricRevisionId` / `documentSnapshotId`) trong SQLite `BEGIN IMMEDIATE` transaction. Sai revision trả `409` với mã lỗi cụ thể (`DRAFT_REVISION_STALE`, `STALE_REVISION`, `STALE_RUBRIC_REVISION`, `ANSWER_SET_STALE`, `GRADING_INPUT_STALE`).
- **Idempotency-Key:** Mọi endpoint tạo/cập nhật trạng thái nhận header `Idempotency-Key` (1–128 ký tự ASCII in được, không khoảng trắng).
  - Thiếu/không hợp lệ → `422 IDEMPOTENCY_KEY_REQUIRED`.
  - Replay cùng `scope` + cùng `key` + cùng hash payload → trả nguyên resource/response đã lưu (kể cả khi resource đó đã sang revision mới hơn).
  - Replay cùng `scope` + cùng `key` + khác hash payload → `422 IDEMPOTENCY_KEY_REUSED`.
- **Chuẩn lỗi:**
  ```json
  {
    "error": {
      "code": "DRAFT_REVISION_STALE",
      "message": "Draft revision stale",
      "detail": "Bản nháp đã được cập nhật ở phiên khác.",
      "action": "Tải lại bản mới để đối chiếu trước khi lưu.",
      "requestId": "..."
    }
  }
  ```
  Trường `code` luôn giữ nguyên để frontend ánh xạ thông báo tiếng Việt thân thiện ở U26; các trường bổ sung mang tính additive.
- **Một heavy stage tại một thời điểm:** Toàn hệ thống chỉ dùng một `ThreadPoolExecutor(max_workers=1)` cho các tác vụ nặng (OCR, hiệu chỉnh, lập chỉ mục RAG, retrieval, chấm điểm, sinh rubric, phân tích đề LLM). Mọi request `GET` không bao giờ dispatch job hoặc gọi provider.
- **Chính sách `unknown_outcome`:** Khi process bị kill hoặc mạng ngắt sau khi đã ghi dispatch record (`_dispatched=True` hoặc attempt `dispatching`) nhưng trước khi commit kết quả hợp lệ, trạng thái chuyển thành `unknown_outcome`. Polling/restart không tự gọi lại provider; chỉ retry khi người dùng gửi lệnh `retry` explicit kèm `Idempotency-Key` mới.

---

## 2. Nháp kỳ thi và bài làm (U01–U03)

### Endpoints
- `GET /api/v1/exams/{examId}/preparation-draft`
- `PUT /api/v1/exams/{examId}/preparation-draft`
- `GET /api/v1/submissions/{submissionId}/review-draft` (nháp phân đoạn + acknowledgements)
- `PUT /api/v1/submissions/{submissionId}/review-draft`
- `GET /api/v1/submissions/{submissionId}/review-text-draft` (nháp văn bản OCR đang sửa)
- `PUT /api/v1/submissions/{submissionId}/review-text-draft`

### DTO & Ràng buộc
- `PUT` body: `{"revision": int (>=0), "data": {...}, "base": {...}}`.
- Tối đa `512 KiB` JSON UTF-8 (`413 DRAFT_TOO_LARGE`).
- Khi chưa có nháp: `GET` trả `{"examId": ..., ("submissionId": ...), "revision": 0, "data": {}, "base": {}}`.
- `base` lưu các hash gốc (`runId`, `documentSnapshotId`, `documentContentHash`, `rubricRevisionId`, `rubricRevisionHash`, `answerSetRevisionId`) để phát hiện thay đổi nền.
- **Cô lập publish & Freshness:** Autosave chỉ lưu vào `preparation-draft` / `review-draft` / `review-text-draft`, không ghi đè `document`, `answer-set-revision`, `rubric-revision`. Nếu `review-text-draft.data.markdown` khác `document.contentHash` hoặc `review-draft.data` còn `dirty: true` trên bản hiện hành, hệ thống chặn chấm mới/lưu review/chốt kết quả (`409 APPROVED_DOCUMENT_REQUIRED` hoặc `GRADING_INPUT_STALE`).
- **Ví dụ xung đột 2 tab (409):**
  - Tab A & B đọc `revision: 0`. Tab A gửi `PUT` (`revision: 0`, `key: kA`) → `200`, `revision: 1`.
  - Tab B gửi `PUT` (`revision: 0`, `key: kB`) → `409 DRAFT_REVISION_STALE`. UI giữ nội dung cục bộ của Tab B và hiển thị bảng đối chiếu.

---

## 3. Hàng đợi đơn bài, Điều phối và Phục hồi (U04–U07)

### Endpoints
- `POST /api/v1/submissions/{submissionId}/processing-workflows` (`202 Accepted`)
  - Body: `{"revision": int (>=1), "stages": ["ocr", "restoration", "mapping_proposal"]}` (tùy chọn `stages`, mặc định đủ chuỗi OCR → hiệu chỉnh → gợi ý gán câu).
  - Response: `{"workflowId": "...", "pollUrl": "/api/v1/workflows/..."}`.
- `GET /api/v1/workflows/{workflowId}`
- `POST /api/v1/workflows/{workflowId}/pause` (`queued -> paused`)
- `POST /api/v1/workflows/{workflowId}/resume` (`paused -> queued`)
- `POST /api/v1/workflows/{workflowId}/cancel` (`queued|paused|failed|unknown_outcome -> cancelled`)
- `POST /api/v1/workflows/{workflowId}/retry` (`failed|unknown_outcome|cancelled -> queued`, yêu cầu `Idempotency-Key`, body `{"revision": int (>=0), "retryUnknown": bool}` — mặc định `retryUnknown=false` chặn retry `unknown_outcome` trừ khi giảng viên xác nhận `retryUnknown=true`).

### State Machine & Admission
- Trạng thái `processing-workflow`: `queued` → `running` → `needs_review` | `failed` | `unknown_outcome` | `paused` | `cancelled`.
- Admission trong SQLite transaction:
  - Kiểm server flag `WORKFLOW_AUTOMATION_ENABLED` (`503 WORKFLOW_DISABLED` nếu tắt nhận mới; workflow đã nhận vẫn được `GET` và chạy tiếp).
  - Tối đa `200` workflow active (`queued`, `running`, `paused`) toàn hệ thống (`409 WORKFLOW_QUEUE_FULL`).
  - Một `submissionId` chỉ có tối đa 1 workflow active (`409 WORKFLOW_ALREADY_ACTIVE`).
  - Kiểm `sub.revision == body.revision` (`409 STALE_REVISION`).
- **Stage Fairness & Shared Config Pause:**
  - Dispatcher giữ một stage đang chạy tại một thời điểm, dùng chung `Jobs.busy(db)` với API thủ công.
  - Nếu lỗi dùng chung xảy ra (`OCR_NOT_CONFIGURED`, `CORRECTION_NOT_CONFIGURED`, `AUTH_INVALID`), dispatcher tạm dừng stage tương ứng (`paused` với `errorCode`) để tránh spam cả lớp.
  - `attemptLog`: mỗi lần chạy OCR / restoration / mapping ghi `{"attempt": N, "stage": "...", "status": "...", "errorCode": "...", "startedAt": "...", "endedAt": "..."}`.

---

## 4. Batch xử lý nhiều bài (U08–U09)

### Endpoints
- `POST /api/v1/exams/{examId}/processing-batches` (`202 Accepted`)
  - Body: `{"submissionIds": ["..."], "stages": ["ocr", "restoration", "mapping_proposal"], "skipApproved": true}`
  - Khóa tập `submissionIds` tại thời điểm bấm; tối đa `500` bài/batch.
  - Trả về `batch` với `items`: từng bài có `outcome`: `"admitted"` | `"reused"` | `"skipped"` | `"rejected"`, `workflowId`, `reasonCode`.
  - Bài thuộc kỳ thi khác bị từ chối ở cấp item (`NOT_IN_EXAM`), bài khác vẫn được nhận. Nếu queue đầy tại item thứ `k`, các item từ `k` trở đi nhận `WORKFLOW_QUEUE_FULL` hoặc transaction trả `409 WORKFLOW_QUEUE_FULL` nếu 0 bài nào được nhận.
- `GET /api/v1/exams/{examId}/processing-batches` (phân trang `page`, `pageSize`)
- `GET /api/v1/processing-batches/{batchId}` (tổng hợp live counts: `queued`, `running`, `paused`, `needsReview`, `failed`, `unknownOutcome`, `cancelled`, `skipped`, `rejected`)
- `POST /api/v1/processing-batches/{batchId}/pause` | `/resume` | `/cancel` (chỉ áp dụng cho child workflows ở trạng thái hợp lệ; không hủy kết quả đã hoàn tất).

---

## 5. Gợi ý gán câu (U10–U12)

### Endpoints
- `POST /api/v1/submissions/{submissionId}/mapping-proposals` (`200` hoặc `201`)
  - Body: `{"documentSnapshotId": "..." | null, "runId": "..." | null, "markdown": "..." | null, "rubricRevisionId": "...", "useLlm": false}`
  - Cho phép tạo đề xuất trên văn bản đã duyệt (`documentSnapshotId`) hoặc văn bản đang chờ duyệt (`runId` + `markdown` với exact hash).
- `GET /api/v1/submissions/{submissionId}/mapping-proposals` (trả danh sách/bản mới nhất kèm `sourceHash`, `rubricRevisionId`, `stale`).

### DTO & Bất biến (Ví dụ bài 3 trang / 2 câu)
```json
{
  "id": "prop-1",
  "submissionId": "sub-1",
  "examId": "exam-1",
  "sourceHash": "<sha256 exact utf-8 text>",
  "rubricRevisionId": "rub-1",
  "rubricRevisionHash": "<sha256>",
  "method": "rule_then_llm",
  "questions": [
    {
      "questionId": "q1",
      "status": "proposed",
      "method": "rule",
      "reason": "heading_match",
      "spans": [{"start": 0, "end": 42, "text": "Câu 1: ...", "page": 1}]
    },
    {
      "questionId": "q2",
      "status": "unresolved",
      "method": "abstain",
      "reason": "missing_or_ambiguous",
      "spans": []
    }
  ],
  "unassigned": [{"start": 42, "end": 95, "text": "..."}],
  "warnings": ["QUESTION_UNRESOLVED"]
}
```
- Offsets là chỉ số **Unicode code point** trên chuỗi nguồn exact (không dùng UTF-16 code unit hay HTML offset).
- Nếu LLM fallback (`useLlm=true`) được gọi khi `rule` còn câu `unresolved`: model chỉ trả `quote` và `questionId`; server tìm exact match trong văn bản nguồn. Quote không khớp hoặc xuất hiện > 1 lần bị từ chối → `unresolved`, không tự tạo `noAnswer`.
- Không trả hoặc hiển thị điểm tin cậy (confidence score) chưa hiệu chuẩn.

---

## 6. Duyệt văn bản, phân đoạn & chấm atomic (U13–U17)

### Endpoint `POST /api/v1/submissions/{submissionId}/review-and-grade` (`202 Accepted` hoặc `200` khi replay)
- Body (`ReviewAndGradeInput`):
  ```json
  {
    "submissionRevision": 3,
    "runId": "run-1",
    "reviewRevision": 0,
    "sourceHash": "<64 hex restoration sha256>",
    "markdown": "Câu 1: ...\nCâu 2: ...",
    "rubricRevisionId": "rub-1",
    "questions": [
      {"questionId": "q1", "spans": [{"start": 0, "end": 10}], "noAnswer": false, "overlapConfirmed": false},
      {"questionId": "q2", "spans": [{"start": 11, "end": 25}], "noAnswer": false, "overlapConfirmed": false}
    ],
    "startGrading": true
  }
  ```
- **Thực thi Atomic:**
  1. Validate toàn bộ ngoài/đầu transaction: `submissionRevision`, `run.restoration.status == "complete"`, `sourceHash`, `rubricRevisionId`, exact spans & overlap acknowledgements, và nếu `startGrading=true` + mode `rag` thì kiểm `retrievalReady` và `knowledgeSnapshot`.
  2. Nếu không thay đổi nội dung so với snapshot hiện tại thì dùng lại snapshot hiện hành; ngược lại stage file snapshot trước, ghi `document` + `answer-set-revision` + `grading-workflow` intent + dọn/mark-clean `review-text-draft` và `review-draft` trong **cùng một SQLite transaction**. Lỗi ở bước stage xóa file orphan, không quảng bá snapshot thiếu file.
  3. Sau commit transaction: background dispatcher chạy retrieval (chỉ khi `gradingMode == "rag"`) → recheck freshness → `grading-runs`. Nếu chấm lỗi sau commit, snapshot & AnswerSet đã duyệt vẫn giữ nguyên; trạng thái workflow báo `approved_grading_failed` / `approved_grading_unknown` để giảng viên bấm retry chấm mà không mất bản duyệt.
- **Tương thích legacy:** `PUT /ocr-runs/{id}/document-review`, `PUT /submissions/{id}/answer-sets`, `POST /submissions/{id}/retrievals`, `POST /submissions/{id}/grading-runs` vẫn hoạt động đầy đủ.

---

## 7. Tìm kiếm toàn kỳ thi, Điều phối & Bảng điểm (U16–U17, U23, U25)

- `GET /api/v1/exams/{examId}/submissions`: hỗ trợ `page`, `pageSize` (tối đa 100), `search`, `status`, `workflowFilter` (`all`, `queued`, `needs_review`, `ready_to_grade`, `grading_failed`, `needs_finalization`, `finalized`), `sort` (`student_asc`, `created_desc`). Trả thêm `nextSubmissionId` khi truyền `afterSubmissionId` để chuyển bài theo đúng filter trên toàn bộ kỳ thi (kể cả > 200 bài).
- `GET /api/v1/exams/{examId}/workflow-summary`: trả counts toàn kỳ thi (`total`, `uploaded`, `processing`, `ocrNeedsReview`, `ocrApproved`, `gradingRunning`, `gradingNeedsAttention`, `readyToFinalize`, `finalized`, `activeWorkflows`, `activeBatches`).
- `GET /api/v1/exams/{examId}/gradebook` & `GET /api/v1/exams/{examId}/gradebook.csv`:
  - Chỉ tổng hợp từ `grade-finalization` hiện hành (kiểm tra stale với rubric/document/answerSet/mode hiện tại).
  - Tách rõ `aiScore` và `finalScore`; chưa chốt trả `finalScore: null` (khác `0`).
  - CSV dùng UTF-8 BOM + bảo vệ spreadsheet formula injection (thêm `'` trước các chuỗi bắt đầu bằng `=`, `+`, `-`, `@`, `\t`, `\r`), giữ nguyên số `0` đầu MSSV.

---

## 8. Nhập đề và đáp án từ văn bản / tài liệu (U18–U22)

### Endpoints
- `POST /api/v1/exams/{examId}/preparation-sources` (upload `.txt`, `.md`, `.pdf`, `.docx`; role `exam` | `answer` | `combined`)
  - Giới hạn: `30 MiB/file`, `100 trang PDF`, `200.000 ký tự` sau trích xuất, `60s` timeout, DOCX kiểm tổng bytes giải nén ≤ `50 MiB`, số entries ≤ `1000`, từ chối external relationships/XML DTD/XXE.
  - Báo lỗi rõ ràng cho PDF scan/rỗng text (`EXTRACTION_NO_TEXT_SCAN_SUSPECTED`) hoặc DOCX mất công thức/ảnh (`EXTRACTION_FORMULA_OR_IMAGE_LOSS`) kèm warning chi tiết từng trang/mục.
- `GET /api/v1/exams/{examId}/preparation-sources`
- `POST /api/v1/exams/{examId}/preparation-runs` (`202 Accepted`): nhận `sourceIds` hoặc `examText`/`answerText`, `autoGenerateRubric: bool`, `useReferences: bool`, `useLlm: bool`.
- `GET /api/v1/exams/{examId}/preparation-runs/{runId}`:
  - Phân tích đề/đáp án → danh sách câu có `provenance` (`sourceId`, `page`, `excerpt`, `start`, `end`), `missingFields`, `issues` (`DUPLICATE_QUESTION_NUMBER`, `MISSING_SCORE`, `SCORE_SUM_MISMATCH`, `PROMPT_TOO_LONG`).
  - Nếu `autoGenerateRubric=true` và cấu trúc hợp lệ (không missing score, tổng điểm khớp `exam.maxScore`), tự động nối sang tạo `rubric-generation-run` nháp trong cùng workflow. Nếu thiếu cấu trúc, dừng ở `needs_structure_review` để giảng viên chỉnh và tiếp tục.

---

## 9. Feature Flags & Rollout (U30)

- `GET /api/v1/workflow-config`: trả trạng thái các server flags (`draftsEnabled`, `workflowAutomationEnabled`, `batchEnabled`, `mappingProposalEnabled`, `documentImportEnabled`, `limits`) và cấu hình mặc định an toàn.
- Tắt bất kỳ flag nhận mới nào chỉ chặn endpoint tạo mới (`503 FEATURE_DISABLED` / `WORKFLOW_DISABLED`); việc đọc lịch sử và tiếp tục/hoàn tất các job đã nhận trong queue vẫn hoạt động bình thường.
