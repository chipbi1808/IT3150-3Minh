"""Disposable browser fixture: real API/renderer/stages, no remote providers or .env."""
import os
import json
import re
from pathlib import Path
import sys
import tempfile

backend = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(backend))
os.environ["HUNYUAN_OCR_API_URL"] = "https://example.test/ocr"
os.environ["HUNYUAN_OCR_API_TOKEN"] = "browser-test"
os.environ.setdefault("WORKFLOW_AUTOMATION_ENABLED", "1")
os.environ.pop("DEEPSEEK_API_KEY", None)

import uvicorn
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from src.llm_correction.full_document import run_full_correction
from tests.test_capture_progress import ScriptedSession
from tests.test_correction_notebooks import ocr_response
from tests.test_web_documents import Provider
from tests.test_web_knowledge_index import make_kb
from rag_tests.support import FakeLLM, default_response
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError

unknown_answers = set()
unknown_rubrics = set()


def grade_response(output_cls, args):
    answer = args.get("answer", "")
    if "BROWSER_UNKNOWN_ONCE" in answer and answer not in unknown_answers:
        unknown_answers.add(answer)
        raise CorrectionError("NETWORK_ERROR")
    return default_response(output_cls, args)


def rubric_response(output_cls, args):
    questions = json.loads(args["questions"])
    if "BROWSER_RUBRIC_UNKNOWN_ONCE" in args["questions"] and args["questions"] not in unknown_rubrics:
        unknown_rubrics.add(args["questions"])
        raise CorrectionError("NETWORK_ERROR")
    references = args.get("references", "")
    chunk_ids = re.findall(r"\[([a-zA-Z0-9_:-]+)\]\s+\(", references) if references else []
    payload = []
    for q in questions:
        item = {
            "id": q["id"],
            "answer": q.get("answer") or "Nghiệm $x=2$ hoặc $x=3$.",
            "criteria": [
                {
                    "id": f"{q['id']}-c1",
                    "description": "Phương pháp và kết quả đúng; chấp nhận cách giải tương đương.",
                    "maxScore": max(0.5, q["maxScore"] - 2) if "BROWSER_RUBRIC_MISMATCH" in q["prompt"] else q["maxScore"],
                    **({"evidence": chunk_ids[:1]} if "references" in args else {}),
                },
            ],
        }
        if "references" in args:
            item["conflictNote"] = ""
        payload.append(item)
    return output_cls.model_validate({"questions": payload})


class ReviewingProvider:
    model = "browser-test-provider"

    def complete_json(self, messages):
        result = Provider().complete_json(messages)
        context = json.loads(messages[1]["content"])
        last_page = context["page_indices"][-1]
        result["review"] = [{
            "page": last_page,
            "text": "đoạn chữ cần đối chiếu",
            "reason": "So sánh lại với nét chữ trên ảnh.",
        }]
        return result


app_holder = {}


def capture(paths, **kwargs):
    doc_id = kwargs.get("document_id")
    app_ref = app_holder.get("app")
    if doc_id and app_ref is not None:
        with app_ref.state.store.transaction() as db:
            try:
                sub = app_ref.state.store.get(db, doc_id, "submission")
                if sub.get("studentId") == "FAIL_OCR":
                    raise RuntimeError("SIMULATED_OCR_FAILURE")
            except Exception as exc:
                if isinstance(exc, RuntimeError):
                    raise
    session = ScriptedSession([ocr_response(f"Trang {index}.") for index, _ in enumerate(paths, 1)])
    return capture_local(paths, **kwargs, session=session)


def restore(manifest, target, **kwargs):
    return run_full_correction(manifest, target, **kwargs, client=ReviewingProvider())


with tempfile.TemporaryDirectory(prefix="it3150-browser-") as directory:
    root = Path(directory)
    kb = make_kb(root)
    config = GradingConfig(
        api_key=None, model="browser-injected-grader", max_retries=0,
        llm_cache_dir=root / "llm-cache", rubric_cache_dir=root / "rubric-cache",
    )
    app = create_app(
        directory, capture=capture, restore=restore,
        frontend_dist=Path(__file__).resolve().parents[2] / "dist",
        knowledge_base_factory=lambda: kb,
        rubric_llm_factory=lambda: StructuredLLM(config, llm=FakeLLM(rubric_response)),
        grading_adapter_factory=lambda: GradingAdapter(Grader(StructuredLLM(config, llm=FakeLLM(grade_response)))),
    )
    app_holder["app"] = app
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
