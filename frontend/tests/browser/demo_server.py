"""Disposable browser fixture: real API/renderer/stages, no remote providers or .env."""
import os
import json
from pathlib import Path
import sys
import tempfile

backend = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(backend))
os.environ["HUNYUAN_OCR_API_URL"] = "https://example.test/ocr"
os.environ["HUNYUAN_OCR_API_TOKEN"] = "browser-test"
os.environ.pop("DEEPSEEK_API_KEY", None)

import uvicorn
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from src.llm_correction.full_document import run_full_correction
from tests.test_capture_progress import ScriptedSession
from tests.test_correction_notebooks import ocr_response
from tests.test_web_documents import Provider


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


def capture(paths, **kwargs):
    session = ScriptedSession([ocr_response(f"Trang {index}.") for index, _ in enumerate(paths, 1)])
    return capture_local(paths, **kwargs, session=session)


def restore(manifest, target, **kwargs):
    return run_full_correction(manifest, target, **kwargs, client=ReviewingProvider())


with tempfile.TemporaryDirectory(prefix="it3150-browser-") as directory:
    app = create_app(directory, capture=capture, restore=restore, frontend_dist=Path(__file__).resolve().parents[2] / "dist")
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
