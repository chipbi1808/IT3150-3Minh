# Evidence for reusing the RAG branch

## Git and preservation

- Target: `feature/frontend-ocr-api` at `78bf240a80013cdebcde67e5de35af21e40d2f91`.
- Source: `feature/rag-grading` at `a1faaf3cff1bed2a55eaf86dc3af952d31e8ffe3`.
- Integration worktree: branch `integration/rag-grading`, created from the target SHA above.
- The target checkout had local changes in `docs/frontend_ocr_runbook.md` and
  `src/llm_correction/client.py`, plus untracked `.codex/`, OCR evaluation
  docs/scripts/tests, `experiments/`, `output/`, and demo plan/checklist files.
  Those were left in place and were not staged into the integration merge.
- No push or provider request was made.

## Merge and test isolation

- RAG tests live in `rag_tests/` and use `pytest-rag.ini`; ordinary
  `pytest tests/` collects only the existing OCR/web tests. The Gemini-blocking
  autouse fixture is limited to the RAG suite.
- Python 3.12 target suite: `../IT3150-3Minh-web-api/.venv/bin/python -m
  pytest tests/ -q` — exit status 0.
- RAG suite: `.venv/bin/python -m pytest -c pytest-rag.ini -ra` — 102 passed,
  no skips.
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

## Dependency boundary

`requirements-rag.txt` installs Chroma, LlamaIndex core/integrations, document
parsers, and the Google GenAI client without pulling PyTorch. Gemini generation
is remote; no LLM is hosted by this service. Local dense vectors are a separate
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
