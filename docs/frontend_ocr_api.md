# API demo kỳ thi và OCR — 1.1.0

Base `/api/v1`, same origin. The retained base-contract snapshot is
[`schemas/frontend_api.schema.json`](../schemas/frontend_api.schema.json). Read
`/openapi.json` on the running backend for the complete implemented API, including
the grading and workflow extensions. Pydantic input schemas forbid extra fields; response
DTO fields are mirrored in the frontend `src/types/web.ts`. OCR source artifacts
retain their original snake_case contracts.

| Method/path | Behavior |
| --- | --- |
| GET `/health` | Local readiness and configuration booleans only; no keys, URLs or device paths |
| GET `/exams` | Danh sách kỳ thi, gồm seed `exam-demo` và kỳ thi đã tạo |
| POST `/exams` | Tạo kỳ thi (`title/subject/maxScore/passingScore`), yêu cầu `Idempotency-Key` |
| GET `/exams/:id` | Cấu hình kỳ thi và câu hỏi/rubric hiện tại; 404 nếu không có |
| GET `/exams/:id/submissions?page=1&pageSize=20` | Danh sách bài chỉ thuộc kỳ thi đó; pageSize max 100 |
| GET `/exams/:id/materials` | File rubric/tài liệu tham chiếu đã lưu, không khẳng định tài liệu đã index |
| POST `/exams/:id/materials?kind=reference\|rubric` | Multipart `file`; PDF/TXT/MD tham chiếu hoặc rubric JSON có tổng điểm hợp lệ |
| GET `/exams/:id/materials/:materialId/file` | Download đúng file theo hash đã lưu |
| POST `/submissions` | Multipart `metadata` JSON (`examId/studentId/studentName`) + ordered `images`; 201 |
| POST `/exams/:id/pdf-submissions` | Một PDF, tùy chọn `studentId/studentName`; stem là MSSV mặc định; render 1–20 trang |
| GET `/submissions/:id` | Submission, pages, current run/snapshot and answerMap; 404 for unknown ID |
| GET `/submissions/:id/pages/:pageId/image` | Verified original bytes; server-generated IDs and paths |
| GET `/submissions/:id/original-pdf` | PDF gốc đã upload, kiểm SHA-256 trước download |
| POST `/submissions/:id/ocr-runs` | `{revision}`, 202 `{runId,pollUrl}`; create input snapshot before dispatch |
| GET `/ocr-runs/:runId` | Durable stage state, per-image progress, raw prediction DTOs, restoration and review |
| POST `/ocr-runs/:runId/resumes` | `{revision,retryFailed}`; only explicit retryFailed repeats failed/unknown images |
| POST `/ocr-runs/:runId/restorations` | `{revision,retryInterrupted}`; complete validated capture required |
| PUT `/ocr-runs/:runId/document-review` | `{revision,sourceHash,markdown,approved}`; 200 review + optional published snapshot |
| GET `/documents/:snapshotId` | Immutable approved Markdown + hash/provenance; answerMaps lists saved assignment history |
| GET `/ocr-runs/:runId/exports/:reviewRevision/document.md` | Exact bytes, attachment; historical versions remain accessible |
| PUT `/submissions/:id/answer-map` | `{revision,documentSnapshotId,contentHash,questionId,selectorKind:"whole_document"}` |

Upload/start/resume/restoration require `Idempotency-Key`. A unique SQLite
(scope,key) claim and request fingerprint serialize duplicate intents: same key
and payload returns the original resource; different payload returns 422. Key
records remain for the run lifetime. A different run while a job is active gets
409. Polling never triggers inference. Web run ID and capture run ID are distinct.

Run `job.status`: running/complete/failed/interrupted. Capture retains native
complete/partial/blocked plus per-image pending/running/succeeded/failed/
unknown_outcome/blocked. A terminal web job does not imply complete OCR; inspect
captureStatus. Restoration complete still contains `status=review_required`.

A review revision starts at 0. Each successful PUT advances it; stale writes
return 409. Approval publishes a new snapshot and clears the active answer map;
old exports remain immutable. Each assignment is stored separately by snapshot ID, revision and savedAt; GET document includes answerMaps history, including after restart. This relation does not alter snapshot bytes or contentHash. The UI combines save/approval/publication into
one action. The earlier plan's separate publication/restoration-detail endpoints
were consolidated into this PUT and GET run rather than implemented as duplicate APIs.

Line identity uses `(webRunId,imageIndex,sourcePageId,sourceLineId)`; confidence
is nullable SVTR confidence only. The demo does not expose a polygon drawing
editor or infer line alignment from restored Markdown. Knowledge snapshots, retrieval, grading, review and finalization are described in
[the grading contract](rag_grading_contract.md); drafts, batches, preparation and
workflow endpoints are described in [the workflow contract](workflow_automation_contract.md).

Errors: `{error:{code,message,requestId}}`, no source text or secret echo.
400 invalid image/PDF, 413 body/file limits, 415 MIME mismatch, 422 invalid
inputs/rubric/page count/intent reuse, 404 absent resource, 409 duplicate
MSSV/stale/busy/integrity guard, 503 missing OCR config or Poppler. Stage/provider
failures appear in run job/error and native per-image progress. Unknown outcome
is never silently retried. Only localhost hosts and same-origin/trusted loopback
UI origins are permitted; bind API to loopback. Reference files are indexed explicitly for RAG; rubric-only does not require
indexing. Gradebook and CSV export use the implemented exam endpoints.
