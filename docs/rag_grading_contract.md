# RAG grading API contract (V1)

This contract is the boundary between the existing OCR workspace and the grading workflow. It keeps the current `/api/v1` routes, camelCase DTOs, server-assigned resource IDs, and the standard error envelope. Public responses never include local file paths, API keys, or provider request bodies.

## Rubric revisions

Uploading a validated JSON rubric to `POST /api/v1/exams/{examId}/materials?kind=rubric` publishes a new immutable `RubricRevision`. The exam points to it with `rubricRevision`, `rubricRevisionHash`, and `rubricRevisionNumber`. The upload response includes `rubricRevisionId` and `rubricRevisionHash`; use the exam pointer as the current revision. Read one revision with `GET /api/v1/exams/{examId}/rubric-revisions/{revisionId}` or list this exam's history with `GET /api/v1/exams/{examId}/rubric-revisions`.

An example revision for a two-question, ten-point exam is:

```json
{
  "schemaVersion": 1,
  "id": "rr_7f9a",
  "examId": "exam_123",
  "revisionNumber": 3,
  "hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "sourceMaterialId": "material_456",
  "sourceHash": "1111111111111111111111111111111111111111111111111111111111111111",
  "maxScore": "10",
  "decimalPolicy": {"maxFractionDigits": 4, "rounding": "reject", "sum": "exact"},
  "questions": [
    {
      "id": "integral",
      "number": 1,
      "prompt": "Tính tích phân xác định.",
      "answer": "Tìm nguyên hàm rồi thay cận.",
      "maxScore": "4",
      "criteria": [
        {"id": "I1", "description": "Nêu nguyên hàm đúng", "maxScore": "1.25"},
        {"id": "I2", "description": "Thay cận và tính đúng", "maxScore": "2.75"}
      ]
    },
    {
      "id": "continuity",
      "number": 2,
      "prompt": "Xét tính liên tục tại x = 0.",
      "answer": "So sánh giới hạn hai phía với giá trị hàm.",
      "maxScore": "6",
      "criteria": [
        {"id": "L1", "description": "Tính giới hạn trái", "maxScore": "0.5"},
        {"id": "L2", "description": "So sánh giới hạn và giá trị hàm", "maxScore": "5.5"}
      ]
    }
  ],
  "createdAt": "2026-12-15T08:00:00+00:00"
}
```

Question IDs default to `q{number}` and may be supplied explicitly. Missing criterion IDs are `auto-` plus the first 16 hex characters of SHA-256 over `questionId + NUL + normalized description`. Explicit IDs are preserved. IDs are unique within their question scope. Decimal scores are represented as strings in immutable revisions so serialization cannot change their value. V1 accepts at most four fractional digits, rejects rather than rounds, requires positive criterion/question maxima, and checks every criterion sum and the exam total exactly. A published revision is never edited; another upload creates another revision.

`hash` is SHA-256 over the UTF-8 bytes produced by `json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)`, using exactly `schemaVersion`, `examId`, `maxScore`, `decimalPolicy`, and normalized `questions`. Decimal values in that object are the canonical strings shown above. Revision ID, timestamp, upload ID, and source hash are provenance and are not part of the content hash. The repeated-digit values in this example are shape-valid placeholders, not hashes of the displayed content. `sourceHash` is SHA-256 of the uploaded rubric bytes.

Existing exams are initialized additively when they contain a complete, previously validated question/criterion structure. The migration writes a snapshot and updates the exam's rubric pointer; it does not rewrite OCR source, approved document snapshots, or submission artifacts. An incomplete legacy rubric remains readable as legacy data but does not become a grading-ready revision until a valid rubric is uploaded.

## Approved text and answer mapping

An `AnswerSetRevision` binds every rubric question to either one or more canonical-text spans or an explicitly confirmed no-answer. Save with `PUT /api/v1/submissions/{submissionId}/answer-sets` and an `Idempotency-Key`; read the current pointer and history with `GET /api/v1/submissions/{submissionId}/answer-sets`. The document snapshot/hash and current rubric revision must match the submission and exam. Offsets are Unicode code-point offsets into the exact canonical Markdown text, with half-open `[start, end)` spans; browser UTF-16 offsets must be converted before submission. Do not calculate offsets against rendered HTML.

Example for a three-page approved document:

```json
{
  "schemaVersion": 1,
  "id": "answers_901",
  "examId": "exam_123",
  "submissionId": "submission_789",
  "revisionNumber": 2,
  "basedOnSubmissionRevision": 8,
  "documentSnapshotId": "document_abc",
  "documentContentHash": "2222222222222222222222222222222222222222222222222222222222222222",
  "rubricRevisionId": "rr_7f9a",
  "rubricRevisionHash": "0000000000000000000000000000000000000000000000000000000000000000",
  "hash": "7777777777777777777777777777777777777777777777777777777777777777",
  "questions": [
    {
      "questionId": "integral",
      "selectorKind": "spans",
      "spans": [
        {"start": 210, "end": 348, "text": "...", "textHash": "8888888888888888888888888888888888888888888888888888888888888888"},
        {"start": 521, "end": 604, "text": "...", "textHash": "9999999999999999999999999999999999999999999999999999999999999999"}
      ],
      "noAnswer": false,
      "overlapConfirmed": false,
      "noAnswerConfirmedBy": null,
      "noAnswerConfirmedAt": null
    },
    {
      "questionId": "continuity",
      "selectorKind": "no_answer",
      "spans": [],
      "noAnswer": true,
      "overlapConfirmed": false,
      "noAnswerConfirmedBy": "local-user",
      "noAnswerConfirmedAt": "2026-12-15T08:03:00+00:00"
    }
  ],
  "createdAt": "2026-12-15T08:03:00+00:00"
}
```

The document metadata may record three pages, but page boundaries do not change the canonical-text offset unit. The server stores each selected excerpt and its SHA-256 so the selected text is reviewable against the pinned snapshot. Empty spans are only valid when `noAnswer` has been deliberately confirmed; an unmapped question is incomplete input, not a zero score. Cross-question overlaps require explicit confirmation on both affected questions; overlapping spans within the same question are rejected. A `whole_document` selection is accepted only when the rubric has one question, then stored as the full-document span. Old whole-document mappings are exposed as legacy only for a one-question exam and are never copied to every question in a multi-question exam. The repeated-digit hashes in this AnswerSet example are placeholders, not hashes of the displayed text.

Answer-set revisions are immutable. `hash` uses canonical JSON over the pinned IDs/hashes, based-on submission revision, and normalized question mappings including span offsets/text hashes and overlap-confirmation state. It excludes server ID, revision number, timestamp, and no-answer actor/time metadata. `GET .../answer-sets` returns newest-first paginated history and `currentRevisionId`; that pointer is null when its document or rubric pin no longer matches the current submission/exam. A newly approved document clears the pointer but leaves prior revisions readable. Stale writes return HTTP 409; an idempotency replay returns the original revision, while reusing its key with a different body returns HTTP 422.

## Knowledge snapshots

Build an index explicitly with `POST /api/v1/exams/{examId}/knowledge-snapshots` and an `Idempotency-Key`. The request pins every currently stored `reference` material in that exam by `materialId`, SHA-256, and role. Rubric files and student submissions are excluded. Read build state with the returned `pollUrl`, or list paginated history with `GET /api/v1/exams/{examId}/knowledge-snapshots`. Reads and polling never load the embedding model or start work.

The manifest also pins the embedding model, chunking mode and sizes, parser/chunker versions, and build limits. Its `manifestHash` is the store's canonical JSON fingerprint (UTF-8, sorted keys, Unicode preserved, NaN rejected). Each build writes to a new Chroma collection/generation. A generation is `ready` only after every source parsed and embedded, the indexed document hashes and settings match the manifest, and the current exam source set still matches. Publication then updates `currentKnowledgeSnapshotId` and `currentKnowledgeManifestHash`. Failed and interrupted generations never replace the prior pointer; a newly uploaded reference material marks readiness false while preserving older snapshots for history.

Supported web reference formats are text, Markdown, and text-based PDF. Empty, scanned, and corrupt sources fail the whole generation with a per-material `sourceErrors` entry; source-integrity and configuration failures use the job-level `errorCode`. Limits are 50 materials, 30 MiB per material, 100 MiB total, 500 parsed pages per material, and 10,000 chunks per generation. The 300-second deadline is checked at processing boundaries; an active parser or local embedding call cannot be forcibly interrupted, but a generation that exceeds the deadline is not published. One shared single-worker executor bounds OCR, correction, and index jobs. A process restart changes a running generation to `interrupted` and does not restart embedding automatically.

Retry is an explicit `POST /api/v1/exams/{examId}/knowledge-snapshots/{snapshotId}/retries` with a new idempotency key. It is allowed only for failed/interrupted builds whose pinned source/config manifest is still current, and creates a fresh generation rather than reusing partial collection state. If the source set changed, start a new snapshot instead. Public DTOs omit the internal Chroma collection name and filesystem paths.

## Retrieval attempts and evidence

Start an explicit retrieval with `POST /api/v1/submissions/{submissionId}/retrievals` and an `Idempotency-Key`:

```json
{
  "revision": 8,
  "answerSetRevisionId": "answers_901",
  "knowledgeSnapshotId": "knowledge_123",
  "questionId": "integral"
}
```

The legacy one-question whole-document mapping may omit `answerSetRevisionId`; multi-question retrieval requires a current `AnswerSetRevision`. The server checks the current approved document, rubric revision, mapping, exam, and knowledge snapshot, then forms the query from the official question prompt and its mapped answer spans. A confirmed `noAnswer` creates a durable `noAnswer` result without loading the embedding model. Other requests persist a `retrieval-run` before submitting work to the same bounded executor as OCR and indexing. Poll the returned `pollUrl`; history is available from `GET /api/v1/submissions/{submissionId}/retrievals` and one attempt from `GET /api/v1/submissions/{submissionId}/retrievals/{retrievalId}`. Polling never starts retrieval.

V1 uses top-k 5, minimum cosine similarity 0.35, at least one non-stopword content-token overlap, and a 12,000-character total context budget. The policy is named `lexical-support-v1`; it treats nearest-neighbor rank as candidate evidence only. A candidate is persisted only after resolving its exact chunk ID in the snapshot collection and checking source hash and text. Every attempt pins `inputFingerprint`, answer-set/document/rubric/knowledge IDs and hashes, query hash, retrieval policy, context hash/size, accepted evidence IDs, and stale status. Raw query and context remain internal so public history does not disclose the student's answer.

The development set has 20 positive section-labeled queries and five negative queries. With the deterministic HashEmbedding test double, the policy retained all 20 positive cases and rejected all five negatives; their nearest-neighbor similarity scores were still above the threshold, so lexical support caused the rejection. This is a small development gate, not proof that BGE-M3 or grading quality is calibrated; local embedding and holdout evaluation remain pending for G01/G20/G21.

Each accepted item is stored as an immutable `Evidence` resource with `sourceId`, `sourceHash`, `chunkId`, exact `quoteHash`, score, and page/section locator. Read it with `GET /api/v1/evidence/{evidenceId}`. The handler resolves the exact material ID and knowledge generation, verifies the material bytes and chunk text/locator, and returns `available`, `quote`, and a `sourceUrl` for that pinned material. If the old material or generation is missing or changed, the response sets `available=false` and omits the quote/source URL; it never substitutes a newer upload with the same filename. File names and source text are treated as data and are excluded from retrieval instructions and internal file paths.

## Evidence and grading proposal

Evidence belongs to the pinned knowledge snapshot and has a locator that can open that exact source version. A citation includes the source ID/hash, page or section, exact quote, and quote hash. The server verifies ownership and quote bytes before it can be attached to a grading proposal.

```json
{
  "schemaVersion": 1,
  "runId": "grade_456",
  "status": "needsReview",
  "executionStatus": "completed",
  "isStale": false,
  "inputFingerprint": "4444444444444444444444444444444444444444444444444444444444444444",
  "questions": [
    {
      "questionId": "integral",
      "status": "needsReview",
      "proposedScore": "3.5",
      "maxScore": "4",
      "criteria": [
        {
          "criterionId": "I1",
          "proposedScore": "1.25",
          "maxScore": "1.25",
          "comment": "Nguyên hàm đúng.",
          "evidence": [
            {
              "sourceId": "source_55",
              "sourceHash": "5555555555555555555555555555555555555555555555555555555555555555",
              "page": 2,
              "quote": "F(x) = ...",
              "quoteHash": "6666666666666666666666666666666666666666666666666666666666666666",
              "locator": {"kind": "pdfPage", "page": 2}
            }
          ]
        }
      ],
      "reviewIssues": ["INSUFFICIENT_EVIDENCE"]
    },
    {
      "questionId": "continuity",
      "status": "noAnswer",
      "proposedScore": "0",
      "maxScore": "6",
      "criteria": [],
      "reviewIssues": []
    }
  ]
}
```

No-answer produces a zero proposal without a model call. A provider failure or ambiguous dispatched request is an execution error and remains distinguishable from a zero score or a review issue. The HTTP error envelope is:

```json
{"error": {"code": "GRADING_PROVIDER_UNKNOWN_OUTCOME", "message": "Grading provider unknown outcome", "requestId": "req_123"}}
```

The input fingerprint is SHA-256 over canonical UTF-8 JSON and pins the approved document ID/hash, answer-set ID/hash/revision, exam revision, rubric revision ID/hash, knowledge snapshot/manifest hash, retrieval policy, and model/prompt/config hashes. Any change to a pinned input creates a new fingerprint. Old runs remain readable as history and become stale; they cannot replace the current result or be finalized as current.

## API behavior

- `GET` and polling routes are read-only and never start indexing or grading.
- Mutating routes use optimistic `revision` checks. A stale write returns the standard error envelope with HTTP 409; replaying an idempotency key with a different request body returns HTTP 422.
- Resource lookups verify exam, submission, and source ownership. Cross-exam revision lookup returns the same not-found response as an unknown ID.
- DTOs use camelCase and server-assigned IDs. Public responses exclude filesystem paths, secrets, and raw provider diagnostics.
- Grading results are proposals. A separate human review/finalization action is required before a score is treated as approved.

## Shared grading adapter

The per-question `GradingAdapter` accepts a typed `QuestionGradingInput` containing the selected answer and span pins, exact criterion IDs and decimal maxima, rubric revision ID/hash, retrieval/evidence pins, and the input fingerprint. It converts that input to the existing `Grader` call. The web path supplies the official rubric snapshot directly and must not call `RubricGenerator` or alter criteria to fit a model response. The CLI uses the same adapter after converting its parsed question and generated rubric.

Each criterion response includes `answer_quotes`, which must be a literal substring of the pinned answer. `evidence` must contain only retrieved chunk IDs; the immutable input snapshot associates those IDs with the exact source version, hash, quote, and locator. Scores and totals use the four-decimal policy and the total is recomputed with `Decimal`. Out-of-range values and fractional precision violations remain visible in a `needs_review` result with their original value and an issue; they are not clipped into a valid-looking score. The CLI run stores the grading input, rubric/evidence snapshots, safe model configuration, and structured raw response in its immutable local output for audit.

## Durable grading runs

Start one proposal with `POST /api/v1/submissions/{submissionId}/grading-runs`, an `Idempotency-Key`, the current submission revision, the current AnswerSet revision (omitted only for the legacy one-question whole-document map), the current ready knowledge snapshot, and one retrieval ID per official question. Preflight verifies the approved document, exact answer spans and hashes, rubric pointer/hash, retrieval fingerprints, evidence IDs/chunk quotes/source hashes, and current source manifest. It stores all typed inputs plus the rubric, evidence, prompt/schema, and safe model configuration fingerprints before submitting work to the same single-worker executor.

Each question commits its own attempt and proposal. Explicit `noAnswer` writes zero by criterion without a provider call; `noEvidence` becomes a review item with `NO_EVIDENCE`, also without a provider call. A dispatched provider request interrupted by restart becomes `unknown_outcome` and is never replayed automatically. Retry only failed, unknown, or not-yet-attempted question IDs with `POST .../grading-runs/{runId}/retries`; the server rebuilds and compares the complete input fingerprint and model configuration before dispatch. A changed submission, AnswerSet, rubric, source set, knowledge snapshot, prompt, or configuration rejects retry and requires a new run. Results arriving after a pinned input changes are retained in history with `isStale: true`; they do not mutate the submission.

## Teacher review and finalization

- `GET /api/v1/submissions/{submissionId}/grading-runs/{runId}/reviews` reads immutable review revisions, newest first. `GET /api/v1/submissions/{submissionId}/grade-finalizations` reads committed score history, with `isStale` and `isCurrent`; a stale finalization is never current even when its ID remains the last stored pointer.
- `PUT .../grading-runs/{runId}/reviews` takes `Idempotency-Key`, `submissionRevision`, `reviewRevision` (0 for the first review), `runOutputFingerprint`, the exact official question/criterion set, and issue resolutions keyed by question ID and issue index. A changed score needs a rationale; a criterion without a usable model proposal needs explicit manual score/provenance. Missing model criteria or duplicate response IDs remain missing, never synthetic zero. The original model output remains in the run for audit; invalid model scores may be replaced manually with rationale.
- Scores are decimal strings with at most four significant fractional digits. Zero is valid. Omitted/null review score accepts a usable AI proposal if present; otherwise the final score remains null. Totals are computed with `Decimal`. A review is `draft` while any score is missing or issue unresolved; resolved issues require rationale.
- `POST .../grading-runs/{runId}/finalizations` is the only action that writes the submission's approved grade. It takes `Idempotency-Key`, `submissionRevision`, the latest ready `reviewId`/`reviewRevision`, and `runOutputFingerprint`. The same SQLite transaction checks active submission, approved document/no draft, mapping, current rubric, knowledge generation/config/source bytes, model/prompt config and output hash. A failed guard returns 409 without writing a finalization.
- Finalizations preserve AI/final scores separately, the review, rubric, document and knowledge pins, question details, actor/time and content hash. `gradeRevision` changes independently from OCR `revision`. An idempotent replay, including the same reviewed result under another intent key, does not create duplicate history. Late provider results never write the submission's final score.

The single-user demo assigns actor `local-reviewer` on the server; it does not claim multi-user authentication. Browser drafts survive a rejected navigation or a stale-write error. Changing grading run/retrying explicitly prompts before discarding an unsaved review. GET/poll never saves reviews or finalizes scores.


## Exam-level rubric-only grading and LLM rubric drafts

`PUT /api/v1/exams/{examId}/grading-mode` accepts `revisionNumber` and
`gradingMode: rag | rubric_only`. A stale revision returns 409. Exams default to
`rag` when the fields are absent. Actual changes increment both the exam revision
and `gradingModeRevision`; no-op changes do not increment either.

`GradingRunInput.knowledgeSnapshotId` is nullable and `retrievals` defaults to an
empty list. They remain required together in RAG mode (`RAG_INPUT_REQUIRED`).
Rubric-only rejects supplied RAG pins (`RAG_INPUT_NOT_ALLOWED`). The run and typed
question inputs retain the mode and mode revision. Existing runs/inputs default
to `rag`/0, preserving the old RAG prompt and input fingerprints. Rubric-only uses
a separate prompt hash and validates grades without requiring retrieval evidence;
unknown citations and nonliteral answer quotes remain validation failures.

Freshness in rubric-only pins mode/revision, official rubric, approved document,
mapping and grading configuration; it never opens KnowledgeBase or checks sources.
An unrelated source upload cannot stale this mode. RAG guards remain unchanged.
Finalization records also retain the mode/revision and nullable knowledge pins.

`POST /api/v1/exams/{examId}/rubric-generation-runs` accepts `questions`, each with
`id`, `number`, `prompt`, numeric `maxScore`, optional `answer`, optional
`useReferences` (default `false`), plus an `Idempotency-Key`. The standard
decimal/total/identity limits apply. When `useReferences` is `true`, the exam
must have a current `ready` knowledge snapshot (otherwise HTTP 409
`KNOWLEDGE_SNAPSHOT_STALE`); each question retrieves up to 4 verified reference
chunks (max 3,000 chars/question, 24,000 chars total) under `lexical-support-v1`
as reference-only context. One bounded provider call proposes an answer,
criteria, and optional per-criterion `evidence` chunk IDs (filtered to the
question's retrieved chunks) plus `conflictNote`. Model changes to question IDs
are rejected (`GENERATED_QUESTIONS_CHANGED`); criterion score/precision/sum
issues keep the draft with `validationIssues` while publication still requires
`validate_rubric` to pass. Nothing is published automatically.

GET the collection for newest-first local history or GET `/{generationRunId}`
for status/result/stage/referenceEvidence/criterionEvidence/referenceNotes.
Public states are `running`, `complete`, `failed`, `unknown_outcome`,
`interrupted`. The result is `{questions: [...]}` in the existing upload format
(without `evidence`/`conflictNote`). Failed/unknown/interrupted jobs may be
retried explicitly with POST `/{generationRunId}/retries` and a fresh intent key.
A retry uses the same model/prompt/schema/output configuration and, when
`useReferences` is `true`, verifies the pinned knowledge snapshot is still
current; network unknown outcomes are never replayed on GET or restart. The
bounded executor is shared with OCR/index/grading.

Teacher publication uses the existing multipart materials endpoint with
`kind=rubric`, `file`, and optional `generationRunId`. The revision/material keep
that run ID, `generationEdited`, and (when grounded) `generationKnowledgeSnapshotId`
and `generationReferencesHash`. Publication validates the final edited rubric,
exam maximum and unchanged base rubric pointer in one transaction. A newer rubric
returns `RUBRIC_DRAFT_STALE` (409); a pending/failed generation returns
`RUBRIC_DRAFT_NOT_READY` (409). The content hash still excludes provenance.
Input/output remain local artifacts; no student answer is sent to rubric generation.
