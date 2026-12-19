import json
from hashlib import sha256

import pytest

from src.llm_correction.client import CorrectionError
from src.contracts.io import read_json
from tests.test_llm_correction_sources import exam_with_svtr


class RecordingClient:
    model = "test-model"
    timeout = (10, 180)
    max_tokens = 8192

    def __init__(self, response=None, error=None):
        self.response = response or {"markdown": "lãnh đạo nhân dân đấu tranh", "review": []}
        self.error = error
        self.requests = []

    def request_payload(self, messages):
        return {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "stream": False,
            "thinking": {"type": "disabled"},
            "temperature": 0,
            "max_tokens": self.max_tokens,
        }

    def complete_json(self, messages):
        self.requests.append(self.request_payload(messages))
        if self.error:
            raise self.error
        return self.response


def experiment(tmp_path, *, manifests=1, repetitions=1):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "inputs").mkdir()
    paths = []
    for index in range(manifests):
        folder = tmp_path / "inputs" / str(index)
        folder.mkdir()
        paths.append(exam_with_svtr(folder, ("lãnh đạo nhân dân độc lập.",)))
    candidate = tmp_path / "candidate.txt"
    candidate.write_text("Candidate prompt, separate from production.", encoding="utf-8")
    config = {
        "schema_version": 1,
        "experiment_id": "test-prompt-run",
        "model": "test-model",
        "repetitions": repetitions,
        "candidate_prompt": "candidate.txt",
        "manifests": [{"id": f"scan-{index}", "path": path.relative_to(tmp_path).as_posix()}
                      for index, path in enumerate(paths)],
        "references": [{
            "id": "literal-phrase",
            "manifest": "scan-0",
            "anchor": "lãnh đạo nhân dân",
            "expected": "lãnh đạo nhân dân độc lập",
        }],
    }
    config_path = tmp_path / "experiment.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return config_path, paths


def test_ab_saves_the_effective_requests_and_scores_the_confirmed_phrase(tmp_path):
    from src.llm_correction.evaluation import reanalyze_saved_run, run_evaluation

    config, manifests = experiment(tmp_path)
    source_before = {path: path.read_bytes() for manifest in manifests
                     for path in [manifest, *manifest.parent.glob("image-*.json")]}
    client = RecordingClient()

    result = run_evaluation(config, project_root=tmp_path, client=client)

    output = tmp_path / "runtime-web/experiments/ocr-prompt/test-prompt-run"
    assert result["planned_requests"] == result["completed_trials"] == 2
    assert len(client.requests) == 2
    saved_requests = [read_json(output / f"trial-{index:02d}" / "request.json")
                      for index in (1, 2)]
    assert saved_requests == client.requests
    assert saved_requests[0]["messages"][1] == saved_requests[1]["messages"][1]
    assert saved_requests[0]["messages"][0] != saved_requests[1]["messages"][0]
    assert {trial["variant"] for trial in result["trials"]} == {"baseline", "candidate"}
    assert all(type(trial["elapsed_ms"]) is int for trial in result["trials"])
    assert all(path.read_bytes() == content for path, content in source_before.items())
    baseline = next(item for item in result["trials"] if item["variant"] == "baseline")
    assert baseline["reference_metrics"][0]["wer"] == pytest.approx(2 / 6)

    analyzed = reanalyze_saved_run(config, project_root=tmp_path)
    assert analyzed["trials"][0]["reference_metrics"][0]["wer"] == pytest.approx(2 / 6)
    assert (output / "analysis-v1.json").is_file()


def test_dry_run_keeps_twelve_request_cap_without_touching_output_or_network(tmp_path):
    from src.llm_correction.evaluation import run_evaluation

    config, _ = experiment(tmp_path, manifests=2, repetitions=3)
    client = RecordingClient()
    result = run_evaluation(config, project_root=tmp_path, client=client, dry_run=True)

    assert result["planned_requests"] == 12
    assert client.requests == []
    assert not (tmp_path / "runtime-web/experiments/ocr-prompt/test-prompt-run").exists()


def test_request_cap_and_existing_output_fail_before_provider_call(tmp_path):
    from src.llm_correction.evaluation import run_evaluation

    config, _ = experiment(tmp_path, manifests=2, repetitions=4)
    client = RecordingClient()
    with pytest.raises(ValueError, match="12-request limit"):
        run_evaluation(config, project_root=tmp_path, client=client)
    assert client.requests == []

    config, _ = experiment(tmp_path / "second")
    output = tmp_path / "second/runtime-web/experiments/ocr-prompt/test-prompt-run"
    output.mkdir(parents=True)
    client = RecordingClient()
    with pytest.raises(FileExistsError):
        run_evaluation(config, project_root=tmp_path / "second", client=client)
    assert client.requests == []


def test_provider_error_is_recorded_once_and_not_retried(tmp_path):
    from src.llm_correction.evaluation import run_evaluation

    config, _ = experiment(tmp_path)
    client = RecordingClient(error=CorrectionError("NETWORK_ERROR"))

    result = run_evaluation(config, project_root=tmp_path, client=client)

    assert len(client.requests) == 2
    assert result["failed_trials"] == 2
    assert all(item["status"] == "provider_error" for item in result["trials"])
    assert all(item["error_code"] == "NETWORK_ERROR" for item in result["trials"])


def test_reference_scoring_does_not_count_the_following_sentence_as_an_extra_word():
    from src.llm_correction.evaluation import _reference_metrics

    metrics = _reference_metrics(
        "Thắng lợi cách mạng tháng năm 1945. Giải quyết đúng đắn.",
        [{"id": "date", "anchor": "thắng lợi cách mạng",
          "expected": "thắng lợi cách mạng tháng 8 năm 1945"}],
    )

    assert metrics[0]["wer"] == pytest.approx(1 / 8)
    assert metrics[0]["missing_anchor"] is False


def test_invalid_review_page_is_recorded_as_failed_trial(tmp_path):
    from src.llm_correction.evaluation import run_evaluation

    config, _ = experiment(tmp_path)
    client = RecordingClient(response={
        "markdown": "Nội dung.",
        "review": [{"page": 9, "text": "đoạn", "reason": "Cần kiểm tra"}],
    })

    result = run_evaluation(config, project_root=tmp_path, client=client)

    assert result["status"] == "incomplete"
    assert result["failed_trials"] == 2
    assert all(item["status"] == "invalid_response" for item in result["trials"])
