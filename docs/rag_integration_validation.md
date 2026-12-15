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

- Run a real local embedding smoke test after downloading model weights; record
  elapsed time and peak memory.
- Exercise the new web indexing/retrieval/grading paths with durable jobs and
  failure/restart tests.
- Evaluate retrieval and grading against frozen, independently labeled data.
  Existing branch benchmark outputs are exploratory and do not establish
  grading quality or live provider readiness.
