# Evidence for reusing the RAG branch

## Git and preservation

- Target: `feature/frontend-ocr-api` at `78bf240a80013cdebcde67e5de35af21e40d2f91`.
- Source: `feature/rag-grading` at `a1faaf3cff1bed2a55eaf86dc3af952d31e8ffe3`.
- Integration worktree: branch `integration/rag-grading`, created from the target SHA above.
- The target checkout had local changes in `docs/frontend_ocr_runbook.md` and
  `src/llm_correction/client.py`, plus untracked `.codex/`, OCR evaluation
  docs/scripts/tests, `experiments/`, `output/`, and demo plan/checklist files.
  Those were left in place and were not staged into the integration merge.
- No push or live provider request was made.

## Merge and test isolation

- RAG tests live in `rag_tests/` and use `pytest-rag.ini`; ordinary
  `pytest tests/` collects only the existing OCR/web tests. The DeepSeek-blocking
  autouse fixture is limited to the RAG suite.
- Python 3.12 target suite: `../IT3150-3Minh-web-api/.venv/bin/python -m
  pytest tests/ -q` — exit status 0.
- At merge baseline, RAG suite had 102 passed and no skips. After switching the
  grading provider and fixing G04 validation, it has 108 passed.
- `pip check` in the isolated RAG environment — no broken requirements.
- A fresh Python 3.12 environment installed `requirements-rag.txt`; `pip check`
  passed and `importlib.util.find_spec("torch")` returned `None`.
- The web app health endpoint returned `ready` in that no-Torch environment;
  the existing `src.contracts` scenario command passed.
- Frontend `npm ci` — lockfile install completed, audit reported 0 vulnerabilities.
  `npm test -- --run` — 10 tests passed; `npm run build` succeeded; `npm run
  lint` had 0 errors and one pre-existing Fast Refresh warning in
  `src/context/ExamContext.tsx:66`.
- Tests use fake LLM and deterministic hash embeddings. The BGE model weights
  were not downloaded and no live grading/evaluation request was made.

## DeepSeek grading adapter and validation pass

- Grading now calls `https://api.deepseek.com/chat/completions` through the
  existing `requests` client; its default model is `deepseek-flash` and it uses
  JSON Output with `response_format: {"type": "json_object"}`. The prompt carries
  an example shape and the Pydantic JSON Schema, then validates the returned
  object locally. See the [official JSON Output guide](https://api-docs.deepseek.com/guides/json_mode/)
  and [Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/).
- The RAG grading requirements no longer include `google-genai` or a Gemini
  adapter. `requests` is already pinned by the web/OCR base. `pip install --dry-run
  -r requirements-rag.txt`, `pip check`, and `git diff --check` passed.
- `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — 111 passed after provider
  and validator changes; no live API calls. The focused OCR DeepSeek client
  regression suite passed 34 tests with the client constructor's default
  temperature unchanged.
- After G05 cache fingerprinting and stale-evidence checks,
  `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — **120 passed**. The full
  existing OCR/web suite `../IT3150-3Minh-web-api/.venv/bin/python -m pytest
  tests/ -q` exited 0. The focused `tests/test_metadata_io.py` regression suite
  also passed. No live API calls were made.
- Rubric cache keys now include the current collection generation, complete
  source/config manifest, retrieved context, model, temperature, output-token
  limit, schema and prompts. Old cache entries without a fingerprint are
  regenerated; retrieved chunks removed since retrieval are discarded and
  reported for review. Concurrent cache writes use unique same-directory temp
  files and atomic replacement.
- Validation now preserves bad rubric points/IDs/evidence without rewriting
  them, rejects duplicate model criteria, prevents non-finite numbers, marks
  missing evidence and generator issues `needs_review`, and distinguishes an
  explicitly empty `Bài làm:` field from a missing answer field.

## Dependency boundary

`requirements-rag.txt` installs Chroma, LlamaIndex core/integrations, and document
parsers without Google GenAI or PyTorch. DeepSeek generation is remote; no LLM is
hosted by this service. Local dense vectors are a separate
choice: install `requirements-rag-local-embedding-cpu.txt` for the pinned CPU
PyTorch and Hugging Face embedding stack (verified without CUDA packages). For GPU, install the wheel selected by the
[official PyTorch installer](https://docs.pytorch.org/get-started/locally/).
LlamaIndex's Hugging Face embedding integration wraps local Sentence
Transformers models ([official integration docs](https://developers.llamaindex.ai/python/framework/integrations/embeddings/huggingface/)).

The resolved RAG stack is pinned for reproducible integration. Chroma is
Apache-2.0 ([license](https://github.com/chroma-core/chroma/blob/main/LICENSE)).
PyMuPDF and PyMuPDF4LLM are dual-licensed under AGPL-3.0 or an Artifex
commercial license ([official FAQ](https://pymupdf.readthedocs.io/en/2.0/faq/index.html));
review this before distributing a service or binary beyond the local academic
demo. This dependency audit is not a legal opinion.

## Still pending

- Real local embedding smoke/holdout and live grading remain unrun. The configured
  model is `BAAI/bge-m3` on CPU, its weights are not cached, and no DeepSeek key is
  configured in this checkout. No model was silently substituted.
- On 15/12/2026 the user confirmed no teacher-scored benchmark is available and
  selected completion of the technical demo first. G20's independent dataset and
  official-rubric evaluation runner, G21's R/Q/live measurements remain deferred.
  See [rag_grading_evaluation.md](rag_grading_evaluation.md).
- G22 was merged into `feature/frontend-ocr-api` at `b2a6a93` on 15/12/2026,
  from implementation commit `252f9a6`. The post-merge validation and preservation
  record is appended below. No push/deploy occurred.

## Technical demo implementation — 15/12/2026

The working tree now implements PDF → OCR/correction → approved document →
multi-question AnswerSet → knowledge snapshot → verified retrieval → official
rubric grading → teacher review → explicit finalization. The UI uses the same
submission and pinned document throughout, and displays exact source versions,
hashes, quotes and locators. Historical runs read their original rubric revision.

Review revisions keep actor/time, scores, reasons and issue resolutions. Overrides
require rationale; missing model criteria or duplicate response IDs remain missing
instead of becoming zero. A missing/invalid proposal can be graded manually with
provenance. Finalization checks current document/no OCR draft, mapping, rubric,
source bytes, knowledge generation/embedding configuration, model/prompt and run
output hash inside the write transaction. AI and approved scores remain separate.
Late run output does not update approved scores. Stale finalizations remain in
history with `isStale: true, isCurrent: false`.

The editor saves unchanged AI proposals, previews totals using exact 0.0001 units,
blocks precision/range mistakes, retains drafts after rejected navigation and
stale-write errors, and handles concurrent review versions without overwriting.
Unknown outcomes require explicit per-question retry. Readiness/GET/poll never
starts a provider call or finalizes scores.

The integrated PDF test caught an old guard requiring the OCR snapshot's original
exam revision to match after reference uploads. That prevented grading a valid
approved document after adding sources. The guard now checks document ownership,
current approved pointer/bytes and the AnswerSet/rubric pins independently; the
new grading run pins the current exam/source revision.

### Final validation on the implementation working tree

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest tests/ -ra` | **1400 passed, 66 subtests passed**, 129.01 s |
| `.venv/bin/python -m pytest -c pytest-rag.ini -ra` | **146 passed**, 14.33 s |
| `npm --prefix frontend test` | **26 passed** |
| `npm --prefix frontend run test:browser -- --reporter=line` | **15 passed**, 1.1 min; desktop/mobile/keyboard and delayed-response cases |
| Frontend production build (part of browser command) | Pass |
| `npm --prefix frontend run lint` | 0 errors; one existing Fast Refresh warning in `ExamContext.tsx:66` |
| `.venv/bin/python -m pip check` | No broken requirements |
| compileall / contracts CLI | Pass; schema v2 fixture has 6 pages, 2 formula regions and 2 text lines |
| `git diff --check` | Pass after final documentation update |

These checks run sequentially for backend → RAG → frontend build/browser. Providers
and embeddings are explicitly injected in tests; real SQLite, Poppler, pipeline
stages, Chroma generation storage and browser HTTP are exercised. This validates
technical behavior, not OCR/retrieval/model accuracy.

| Required behavior | Runtime evidence |
|---|---|
| Multi-page PDF through approval/mapping/grading/review/finalization/restart; two-exam isolation | `tests/test_web_rag_grading_e2e.py` |
| Stopped data directory restored at a new path, original citation/snapshot/finalization preserved | Same E2E file; copies entire directory and reads the copy |
| Missing/duplicate criteria, bad score/precision, false citation or answer quote, injection-shaped quote | E2E parameterized proposals plus `rag_tests/test_validator.py`, `rag_tests/test_prompts.py` and adapter tests |
| Quota/malformed response/budget/context overflow do not become scores | E2E provider failure matrix plus bounded LLM/provider tests |
| Double POST/busy/unknown/restart/per-question explicit retry; late provider result | E2E plus `tests/test_web_grading_runs.py` |
| Index partial/retry, wrong evidence/source/page/quote, negative policy, cross-exam access | Knowledge index/invalidation/retrieval tests |
| Decimal zero/override/manual provenance/issue resolution/idempotent finalize/history | `tests/test_web_grade_reviews.py` |
| Concurrent source publication/finalization; OCR draft, mapping/document/source bytes, rubric, generation, embedding/model/prompt/output changes | `tests/test_web_grading_freshness.py` |
| Browser keyboard mapping, mobile layout, exact citation, unchanged review/override/finalize/reload, two-tab conflict, source-change guard, unknown retry, delayed response/student switching | `frontend/tests/browser/exam-demo.spec.ts`, `rag-grading.spec.ts` |

Browser artifacts are local and ignored by Git: `frontend/test-results/grading-desktop.png`
and `grading-mobile.png`. Both layouts were visually inspected; the mobile page
has no horizontal overflow. No fixture uses the real runtime data directory or
browser profile. Runbook, recovery and configuration steps are in
[frontend_ocr_runbook.md](frontend_ocr_runbook.md).

### Scope of completion and rollback

The technical grading flow is implemented in the integration working tree. The
original V1-wide backlog (statistics/gradebook, replacement attempts, PDF preview
before commit) is not silently marked complete. R/Q/live remains pending. Target
merge and post-merge checks are recorded separately below; pre-merge tests are
not presented as the post-merge result.

For rollback, stop the local API, keep a complete copy of the data directory and
provider cache, and switch code only through the repository's normal reviewed
workflow. Do not delete knowledge/review/finalization history or edit old hashes.
Current sources/model/prompt/config determine freshness after restoration; old
artifacts remain audit history even when a new run is required.


## Target merge and validation — 15/12/2026

- Implementation commit: `252f9a69f39b0adfde27a833f5533b71e729f5a7`.
- Actual merge on `feature/frontend-ocr-api`: `b2a6a93676621c97ffcce59415580042fabcf947`, with parents `78bf240` and `252f9a6`. Both the RAG source `a1faaf3` and integration fixes are ancestors. The target checkout was merged; its branch reference was not moved around a dirty checkout. No push/deploy occurred.
- Before changing the target, verified copies of all 46 dirty/untracked files, a binary patch and a SHA-256 inventory were saved under the shared Git directory: `codex-backups/grading-demo-merge-20261215-cjq0myz2/`. Ignored runtime/secrets were not touched.
- The two untracked plan files were older pre-implementation copies. Their exact bytes remain in the backup (`files/tasks/` and `moved-originals/tasks/`); the worktree now uses the tracked, updated implementation checklist. All other 42 untracked files retain their original bytes, including local OCR evaluation scripts/tests, `.codex`, prompts and output artifacts. They were not added to either commit.
- The local runbook OCR-evaluation section was reconciled by a clean three-way merge and remains an unstaged local addition. The handoff commit stages only the updated merge banner from the runbook, excluding that local-only section.
- The local `DeepSeekClient.request_payload` refactor is preserved in the committed client, combined with the grading temperature/deadline/usage behavior. A regression test verifies the audited payload equals the actual dispatched JSON body and contains no bearer credential. Existing local OCR evaluation tests pass.
- Target `.venv` lacked RAG core and the declared DOCX test dependency. Installed `requirements-rag.txt` and `python-docx==1.2.0` there; `pip check` passes. The initial RAG run had 6 DOCX skips; after installing the test dependency, the full suite was rerun with **146 passed and no skips**. No embedding weights, Torch, or paid provider calls were needed for these checks.

All checks below ran after the merge, from the **target checkout using its own `.venv`**, sequentially for Python → frontend build/browser. Backend counts include 1401 tracked tests plus 6 preserved local OCR evaluation tests.

| Check | Post-merge result |
|---|---|
| Full `pytest tests/ -ra` | **1407 passed, 66 subtests passed**, 114.11 s |
| Full `pytest -c pytest-rag.ini -ra` after dependency repair | **146 passed, no skips**, 17.07 s |
| Frontend unit | **26 passed** |
| Chrome desktop/mobile/keyboard/races/restart paths | **15 passed**, 1.0 min |
| Production build | Pass |
| Lint | 0 errors; existing Fast Refresh warning at `ExamContext.tsx:66` |
| Contracts / compileall / pip check | Pass |
| Default app startup/health in a disposable data directory | Pass; Torch is absent |
| Ancestry / conflict markers / diff checks / local-file SHA inventory | Pass |

The subsequent handoff commit updates README, runbook merge banner and plan/evidence only. Its production and test source is byte-identical to the verified merge commit; documentation/index/worktree checks are rerun after that commit. Integration is fast-forwarded to the target handoff so the IDE checkout sees the same code and completion status. The preserved runbook addition and other local-only target files remain outside the commits.

G22 is complete for the technical demo. G01 real embedding smoke and G20/G21 R/Q/live remain pending under the user-selected technical-first scope. Statistics/gradebook and other V1-wide backlog are unchanged. To roll back code if needed, preserve the full runtime directory and review history first; `78bf240` is the pre-merge target reference and the backup above preserves the original local files. Do not reset over those local files or delete immutable runtime artifacts.
