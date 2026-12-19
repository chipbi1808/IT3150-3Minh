"""Paired, bounded prompt evaluation over already captured OCR artifacts."""

import json
import re
import time
import unicodedata
from pathlib import Path

from src.contracts.io import fingerprint, read_json, write_bytes_exclusive, write_json_exclusive
from .client import CorrectionError, DeepSeekClient
from .full_document import build_sources
from .prompts import full_document_messages
from .restoration import restoration_checks, validate_response

MAX_REQUESTS = 12
MAX_INPUT_CHARS = 120_000
MAX_REPETITIONS = MAX_REQUESTS
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}\Z")
_MODEL = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")
_WORDS = re.compile(r"[^\W_]+", re.UNICODE)


def _tokens(text):
    return [unicodedata.normalize("NFC", value).casefold() for value in _WORDS.findall(text)]


def _distance(left, right):
    previous = list(range(len(right) + 1))
    for row, a in enumerate(left, 1):
        current = [row]
        for column, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (a != b)))
        previous = current
    return previous[-1]


def _reference_metrics(markdown, references):
    output = _tokens(markdown)
    metrics = []
    for reference in references:
        expected = _tokens(reference["expected"])
        anchor = _tokens(reference["anchor"])
        starts = [index for index in range(len(output) - len(anchor) + 1)
                  if output[index:index + len(anchor)] == anchor]
        candidates = [output[index:index + size]
                      for index in starts
                      for size in range(max(len(anchor), len(expected) - 2), len(expected) + 3)]
        actual = min(candidates, key=lambda words: _distance(expected, words)) if candidates else []
        word_errors = _distance(expected, actual)
        expected_chars, actual_chars = " ".join(expected), " ".join(actual)
        metrics.append({
            "reference_id": reference["id"],
            "expected_words": len(expected),
            "actual_words": len(actual),
            "wer": word_errors / max(1, len(expected)),
            "cer": _distance(expected_chars, actual_chars) / max(1, len(expected_chars)),
            "missing_anchor": not bool(candidates),
        })
    return metrics


def _resolve_input(root, relative):
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise ValueError("Input paths must be repository-relative strings")
    path = (root / relative).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("Input path escapes the project root")
    if not path.is_file():
        raise ValueError("Experiment input is not a file")
    return path


def _load_config(config_path, project_root):
    config = read_json(config_path)
    required = {"schema_version", "experiment_id", "model", "repetitions",
                "candidate_prompt", "manifests", "references"}
    if (not isinstance(config, dict) or set(config) != required
            or config["schema_version"] != 1
            or not isinstance(config["experiment_id"], str)
            or not _ID.fullmatch(config["experiment_id"])
            or not isinstance(config["model"], str) or not _MODEL.fullmatch(config["model"])
            or type(config["repetitions"]) is not int
            or not 1 <= config["repetitions"] <= MAX_REPETITIONS
            or not isinstance(config["manifests"], list) or not 1 <= len(config["manifests"]) <= 2
            or not isinstance(config["references"], list)):
        raise ValueError("Invalid prompt evaluation configuration")
    planned = len(config["manifests"]) * 2 * config["repetitions"]
    if planned > MAX_REQUESTS:
        raise ValueError("Experiment exceeds the 12-request limit")

    ids, manifests = set(), []
    for item in config["manifests"]:
        if (not isinstance(item, dict) or set(item) != {"id", "path"}
                or not isinstance(item["id"], str) or not _ID.fullmatch(item["id"])
                or item["id"] in ids):
            raise ValueError("Invalid manifest entry")
        ids.add(item["id"])
        manifests.append({"id": item["id"], "path": _resolve_input(project_root, item["path"])})

    candidate_path = _resolve_input(project_root, config["candidate_prompt"])
    candidate = candidate_path.read_text(encoding="utf-8", errors="strict")
    if not candidate.strip() or len(candidate) > 20_000:
        raise ValueError("Candidate prompt must contain 1–20000 characters")

    references_by_manifest = {item["id"]: [] for item in manifests}
    for item in config["references"]:
        if (not isinstance(item, dict) or set(item) != {"id", "manifest", "anchor", "expected"}
                or not isinstance(item["id"], str) or not _ID.fullmatch(item["id"])
                or item["manifest"] not in references_by_manifest
                or not isinstance(item["anchor"], str) or not item["anchor"].strip()
                or not isinstance(item["expected"], str) or not item["expected"].strip()):
            raise ValueError("Invalid clear-text reference")
        expected, anchor = _tokens(item["expected"]), _tokens(item["anchor"])
        if not expected or not anchor or expected[:len(anchor)] != anchor:
            raise ValueError("Reference anchor must be the opening words of its expected text")
        references_by_manifest[item["manifest"]].append(item)

    return config, manifests, candidate, candidate_path, references_by_manifest, planned


def _source_inventory(manifests):
    items = []
    for manifest in manifests:
        context, original = build_sources(manifest["path"])
        request_messages = full_document_messages(context)
        serialized = json.dumps({"messages": request_messages}, ensure_ascii=False)
        if len(serialized) > MAX_INPUT_CHARS:
            raise ValueError("OCR input exceeds 120000 characters; no input was truncated")
        items.append({
            "id": manifest["id"],
            "document_id": context["document_id"],
            "manifest_sha256": _file_hash(manifest["path"]),
            "context_sha256": fingerprint(context),
            "context": context,
            "original": original,
        })
    return items


def _file_hash(path):
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_output_dir(root, experiment_id):
    output = root / "runtime-web" / "experiments" / "ocr-prompt" / experiment_id
    current = root
    for part in output.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Experiment output path must not contain symlinks")
    return output


def run_evaluation(config_path, *, project_root, client=None, dry_run=False):
    """Run paired baseline/candidate trials without changing OCR or production prompts."""
    root = Path(project_root).resolve(strict=True)
    config_path = Path(config_path)
    if not config_path.is_absolute():
        config_path = root / config_path
    config, manifests, candidate, candidate_path, references, planned = _load_config(config_path, root)
    source_items = _source_inventory(manifests)
    baseline_prompt = full_document_messages(source_items[0]["context"])[0]["content"]
    output = _safe_output_dir(root, config["experiment_id"])
    prompt_hashes = {"baseline": fingerprint(baseline_prompt), "candidate": fingerprint(candidate)}
    for source in source_items:
        user_message = json.dumps(source["context"], ensure_ascii=False)
        for system_prompt in (baseline_prompt, candidate):
            if len(json.dumps({"messages": [{"role": "system", "content": system_prompt},
                                             {"role": "user", "content": user_message}]},
                              ensure_ascii=False)) > MAX_INPUT_CHARS:
                raise ValueError("OCR input exceeds 120000 characters; no input was truncated")
    plan = {
        "experiment_id": config["experiment_id"],
        "model": config["model"],
        "repetitions": config["repetitions"],
        "planned_requests": planned,
        "max_requests": MAX_REQUESTS,
        "timeout": [10, 180],
        "temperature": 0,
        "max_tokens": 8192,
        "max_input_chars": MAX_INPUT_CHARS,
        "prompt_sha256": prompt_hashes,
        "sources": [{key: value for key, value in item.items()
                     if key in {"id", "document_id", "manifest_sha256", "context_sha256"}}
                    for item in source_items],
    }
    if dry_run:
        return {**plan, "status": "dry_run", "output_dir": str(output)}
    if output.exists() or output.is_symlink():
        raise FileExistsError("Experiment output already exists; choose a new experiment_id")

    owned_client = client is None
    if owned_client:
        client = DeepSeekClient(model=config["model"], timeout=(10, 180), max_tokens=8192)
    if (client.model != config["model"] or tuple(client.timeout) != (10, 180)
            or client.max_tokens != 8192):
        if owned_client:
            client.close()
        raise ValueError("Provider client differs from the locked experiment configuration")

    output.mkdir(parents=True, exist_ok=False)
    write_json_exclusive(output / "experiment.json", config)
    write_bytes_exclusive(output / "baseline-prompt.txt", baseline_prompt.encode("utf-8"))
    write_bytes_exclusive(output / "candidate-prompt.txt", candidate.encode("utf-8"))
    write_json_exclusive(output / "plan.json", plan)
    write_json_exclusive(output / "references.json", config["references"])

    trials, sequence, fatal = [], 0, False
    try:
        for source in source_items:
            for repetition in range(1, config["repetitions"] + 1):
                for variant, system_prompt in (("baseline", baseline_prompt), ("candidate", candidate)):
                    sequence += 1
                    messages = [{"role": "system", "content": system_prompt},
                                {"role": "user", "content": json.dumps(source["context"], ensure_ascii=False)}]
                    if len(json.dumps({"messages": messages}, ensure_ascii=False)) > MAX_INPUT_CHARS:
                        raise ValueError("OCR input exceeds 120000 characters; no input was truncated")
                    request = client.request_payload(messages)
                    trial_dir = output / f"trial-{sequence:02d}"
                    trial_dir.mkdir()
                    request_hash = fingerprint(request)
                    write_json_exclusive(trial_dir / "request.json", request)
                    record = {"sequence": sequence, "manifest": source["id"],
                              "repetition": repetition, "variant": variant,
                              "prompt_sha256": prompt_hashes[variant],
                              "context_sha256": source["context_sha256"],
                              "request_sha256": request_hash}
                    started = time.perf_counter()
                    try:
                        response = client.complete_json(messages)
                        record["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
                        write_json_exclusive(trial_dir / "response.json", response)
                        validate_response(response, source["context"]["page_indices"])
                        checks, warnings = restoration_checks(source["original"], response["markdown"])
                        record.update({
                            "status": "complete",
                            "response_sha256": fingerprint(response),
                            "checks": checks,
                            "warnings": warnings,
                            "review_count": len(response["review"]),
                            "reference_metrics": _reference_metrics(response["markdown"], references[source["id"]]),
                        })
                    except CorrectionError as error:
                        record.update({"elapsed_ms": round((time.perf_counter() - started) * 1000),
                                       "status": "provider_error", "error_code": error.code})
                        fatal = error.fatal
                    except ValueError:
                        record.update({"status": "invalid_response", "error_code": "INVALID_RESPONSE"})
                    write_json_exclusive(trial_dir / "trial.json", record)
                    trials.append(record)
                    if fatal:
                        break
                if fatal:
                    break
            if fatal:
                break
        failed = sum(item["status"] != "complete" for item in trials)
        result = {**plan, "status": "complete" if failed == 0 and len(trials) == planned else "incomplete",
                  "completed_trials": len(trials), "failed_trials": failed, "trials": trials}
        write_json_exclusive(output / "report.json", result)
        return result
    finally:
        if owned_client:
            client.close()


def reanalyze_saved_run(config_path, *, project_root):
    """Recompute metrics from saved responses without making provider calls."""
    root = Path(project_root).resolve(strict=True)
    config_path = Path(config_path)
    if not config_path.is_absolute():
        config_path = root / config_path
    config, manifests, candidate, _, references, planned = _load_config(config_path, root)
    sources = {item["id"]: item for item in _source_inventory(manifests)}
    baseline_prompt = full_document_messages(next(iter(sources.values()))["context"])[0]["content"]
    prompt_hashes = {"baseline": fingerprint(baseline_prompt), "candidate": fingerprint(candidate)}
    output = _safe_output_dir(root, config["experiment_id"])
    report = read_json(output / "report.json")
    if (report.get("experiment_id") != config["experiment_id"]
            or report.get("planned_requests") != planned
            or report.get("prompt_sha256") != prompt_hashes):
        raise ValueError("Saved run does not match this evaluation configuration")
    if (output / "analysis-v1.json").exists() or (output / "analysis-v1.json").is_symlink():
        raise FileExistsError("Offline analysis already exists")

    analyzed = []
    for expected_sequence, original_record in enumerate(report.get("trials", []), 1):
        trial_dir = output / f"trial-{expected_sequence:02d}"
        record = read_json(trial_dir / "trial.json")
        request = read_json(trial_dir / "request.json")
        if record != original_record or record.get("sequence") != expected_sequence:
            raise ValueError("Trial inventory does not match saved report")
        source = sources.get(record.get("manifest"))
        if source is None or record.get("context_sha256") != source["context_sha256"]:
            raise ValueError("OCR context changed since the experiment")
        messages = request.get("messages") if isinstance(request, dict) else None
        system_prompt = baseline_prompt if record.get("variant") == "baseline" else candidate
        expected_messages = [{"role": "system", "content": system_prompt},
                             {"role": "user", "content": json.dumps(source["context"], ensure_ascii=False)}]
        if (record.get("variant") not in {"baseline", "candidate"}
                or messages != expected_messages or request.get("model") != config["model"]
                or fingerprint(request) != record.get("request_sha256")):
            raise ValueError("Saved provider request does not match the locked experiment")
        revised = dict(record)
        if record.get("status") == "complete":
            response = read_json(trial_dir / "response.json")
            validate_response(response, source["context"]["page_indices"])
            if fingerprint(response) != record.get("response_sha256"):
                raise ValueError("Saved response hash does not match the trial")
            checks, warnings = restoration_checks(source["original"], response["markdown"])
            if checks != record.get("checks") or warnings != record.get("warnings"):
                raise ValueError("Saved validation checks do not match the response")
            revised["reference_metrics"] = _reference_metrics(response["markdown"], references[source["id"]])
        analyzed.append(revised)

    if not analyzed or len(analyzed) > planned:
        raise ValueError("Saved run has an invalid trial count")
    analysis = {
        "schema_version": 1,
        "experiment_id": config["experiment_id"],
        "model": config["model"],
        "status": "complete" if len(analyzed) == planned and all(t["status"] == "complete" for t in analyzed) else "incomplete",
        "planned_requests": planned,
        "analyzed_trials": len(analyzed),
        "trials": analyzed,
    }
    write_json_exclusive(output / "analysis-v1.json", analysis)
    return analysis
