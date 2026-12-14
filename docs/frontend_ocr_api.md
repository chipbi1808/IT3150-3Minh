# API demo OCR local — 1.0.0

Base `/api/v1`, same origin. OpenAPI machine-readable snapshot:
[`schemas/frontend_api.schema.json`](../schemas/frontend_api.schema.json), generated
from the implemented app. Pydantic input schemas forbid extra fields; response
DTO fields are mirrored in the frontend `src/types/web.ts`. OCR source artifacts
retain their original snake_case contracts.

| Method/path | Behavior |
| --- | --- |
| GET `/health` | Local readiness and configuration booleans only; no keys, URLs or device paths |
| GET `/exams/exam-demo` | Seed exam revision, two selectable questions, retrievalReady=false |
| GET `/exams/exam-demo/submissions?page=1&pageSize=20` | Paginated durable list, pageSize max 100 |
| POST `/submissions` | Multipart `metadata` JSON (`examId/studentId/studentName`) + ordered `images`; 201 |
| GET `/submissions/:id` | Submission, pages, current run/snapshot and answerMap; 404 for unknown ID |
| GET `/submissions/:id/pages/:pageId/image` | Verified original bytes; server-generated IDs and paths |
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
editor or infer line alignment from restored Markdown. Knowledge/version/index/
grading endpoints remain in the extension backlog; no success stubs are exposed.

Errors: `{error:{code,message,requestId}}`, no source text or secret echo.
400 invalid image, 413 body/image limits, 415 MIME mismatch, 422 invalid inputs/
intent reuse, 404 absent resource, 409 stale/busy/integrity guard, 503 missing
OCR config. Stage/provider failures appear in run job/error and native per-image
progress. Unknown outcome is never silently retried. Only localhost hosts and
same-origin/trusted loopback UI origins are permitted; bind API to loopback.
