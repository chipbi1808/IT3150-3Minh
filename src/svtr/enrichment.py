"""Extend a verified Hunyuan OCR page with independent SVTR predictions."""

from copy import deepcopy
from hashlib import sha256

from src.contracts.io import loads_json, resolve_path


def enrich_ocr(root, classification, recognition, model):
    """Build a new document; never edit the Hunyuan/classification inputs.

    Original page fields, line geometry and Hunyuan content remain intact.
    New recognition state lives under `svtr`, including failures and skips.
    """
    try:
        origin = classification["source_ocr"]
        data = resolve_path(root, origin["sidecar_path"]).read_bytes()
        if sha256(data).hexdigest() != origin["sidecar_sha256"]:
            raise ValueError("Source OCR sidecar SHA-256 mismatch")
        source = loads_json(data.decode("utf-8"))
        if (source["artifact_format_version"] != 1
                or source["run_id"] != origin["run_id"]
                or any(source[key] != classification[key] for key in ("page_id", "page_index"))
                or any(source[key] != origin[key] for key in ("status", "content_status"))
                or "svtr" in source):
            raise ValueError("Source OCR identity/status differs from classification")
        classified = {line["line_id"]: line for line in classification["lines"]}
        predicted = {line["line_id"]: line for line in recognition["lines"]}
        original_ids = [line["line_id"] for line in source["lines"]]
        if (len(set(original_ids)) != len(original_ids)
                or len(classified) != len(classification["lines"])
                or len(predicted) != len(recognition["lines"])
                or set(original_ids) != set(classified) or set(original_ids) != set(predicted)
                or any(recognition[key] != source[key] for key in ("page_id", "page_index"))):
            raise ValueError("OCR/classification/SVTR line inventory mismatch")
        output = deepcopy(source)
        for line in output["lines"]:
            category = classified[line["line_id"]]
            prediction = predicted[line["line_id"]]
            if any(key in line for key in ("label", "classification", "svtr")):
                raise ValueError("OCR line already contains reserved enrichment fields")
            if any(category.get(key) != value for key, value in line.items()):
                raise ValueError("Classification changed a source OCR line")
            if any(prediction[key] != category[key] for key in (
                "page_id", "line_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label"
            )):
                raise ValueError("SVTR prediction does not match its classified crop")
            line["label"] = category["label"]
            line["classification"] = deepcopy(category["classification"])
            line["svtr"] = {
                key: deepcopy(prediction[key]) for key in (
                    "text", "confidence", "status", "issues", "elapsed_seconds", "preprocessing", "model_input"
                )
            }
            if "skip_reason" in prediction:
                line["svtr"]["skip_reason"] = prediction["skip_reason"]
        output["svtr"] = {
            "artifact_format_version": 1,
            **{key: deepcopy(recognition[key]) for key in (
                "module_version", "run_id", "created_at", "status", "counts", "issues", "source_classification"
            )},
            "source_ocr": deepcopy(origin), "model": deepcopy(model),
        }
        return output
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Incomplete OCR/classification/SVTR enrichment input") from error
