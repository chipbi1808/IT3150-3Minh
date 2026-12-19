"""Canonical preprocessing record/config validation; no image/model dependencies."""

import math

from .geometry import IDENTITY, multiply, validate_matrix
from .io import fingerprint, relative_path
from .validation import MetadataValidationError, _unique, validate_structure


def _validate(value: dict, config: bool) -> None:
    validate_structure(
        "preprocessing_config" if config else "preprocessing_record", value
    )


def validate_config(config: dict) -> None:
    _validate(config, True)
    for name in ("denoise", "deskew"):
        request = config[name]
        if request["mode"] in ("median", "manual") and not all(
            isinstance(request[field], str) and request[field].strip()
            for field in ("actor", "reason")
        ):
            raise ValueError(f"{name}: applied filter requires actor and reason")
    if (
        config["target_long_edge"] is not None
        and config["target_long_edge"] > config["max_dimension"]
    ):
        raise ValueError("target_long_edge exceeds max_dimension")
    if any(config[k] > 2**31 - 1 for k in ("max_bytes", "max_pixels", "max_dimension")):
        raise ValueError(
            "Resource limits exceed supported 32-bit dimension/size budget"
        )
    skew = config["deskew"]
    if skew["step"] > skew["max_angle"] or 2 * skew["max_angle"] / skew["step"] > 120:
        raise ValueError(
            "deskew: search must contain at most 121 angles; step <= max_angle"
        )
    if skew["mode"] == "manual" and abs(skew["angle"]) > skew["max_angle"]:
        raise ValueError(
            "deskew: manual angle exceeds configured search/correction limit"
        )


def validate_manifest(value: dict) -> None:
    _validate(value, False)
    validate_config(value["config"])
    if fingerprint(value["config"]) != value["config_sha256"]:
        raise ValueError("sidecar: config hash mismatch")
    source, output = value["source"], value["output"]
    declared = value["declared_source"]
    if (
        source["page_id"] != value["page_id"]
        or source["role"] not in ("original", "edited")
        or declared["image_id"] != source["image_id"]
        or declared["page_id"] != source["page_id"]
    ):
        raise ValueError("sidecar: source page mismatch")
    if source["status"] == "ready" and any(
        source.get(key) != value for key, value in declared.items()
    ):
        raise ValueError(
            "sidecar: ready source conflicts with its immutable declaration"
        )
    for record in value["upstream"] + [source, declared] + ([output] if output else []):
        relative_path(record["path"])
        if record["status"] == "ready" and "size" not in record:
            raise ValueError("sidecar: ready image requires dimensions")
        if record["status"] == "failed" and "size" in record:
            raise ValueError("sidecar: failed image must not invent dimensions")
    for matrix in [
        value[k]
        for k in (
            "source_to_normalized",
            "normalized_to_source",
            "original_to_normalized",
        )
    ] + [op["transform"] for op in value["operations"]]:
        if matrix is not None:
            validate_matrix(matrix)
    if output is not None:
        if (
            output.get("source_image_id") != source["image_id"]
            or output["page_id"] != value["page_id"]
            or output.get("transform") != value["source_to_normalized"]
            or output["role"] != "normalized"
            or output["status"] != "ready"
            or "sha256" not in output
            or source["status"] != "ready"
            or value["observed_source_sha256"] != source.get("sha256")
        ):
            raise ValueError("sidecar: output source/page/transform mismatch")
        a, b = value["source_to_normalized"], value["normalized_to_source"]
        if a is None or b is None:
            raise ValueError("sidecar: missing coordinate mapping")
        for matrix in (a, b):
            if matrix[2] != [0, 0, 1]:
                raise ValueError("sidecar: non-affine mapping")
        for i in range(3):
            for j in range(3):
                v = sum(a[i][k] * b[k][j] for k in range(3))
                if not math.isclose(v, float(i == j), abs_tol=1e-8):
                    raise ValueError("sidecar: inconsistent inverse mapping")
        steps = [row[:] for row in IDENTITY]
        for op in value["operations"]:
            if op["transform"] is not None:
                steps = multiply(op["transform"], steps)
        if any(
            not math.isclose(a[i][j], steps[i][j], abs_tol=1e-8)
            for i in range(3)
            for j in range(3)
        ):
            raise ValueError(
                "sidecar: operation matrices do not compose to the output mapping"
            )
        chain = value["upstream"] + [source]
        upstream = [row[:] for row in IDENTITY]
        seen = set()
        for index, record in enumerate(chain):
            if record["image_id"] in seen or record["page_id"] != value["page_id"]:
                raise ValueError("sidecar: duplicate/foreign upstream identity")
            seen.add(record["image_id"])
            if index == 0:
                if record["role"] != "original":
                    raise ValueError("sidecar: upstream must start at original")
            else:
                if record.get("source_image_id") != chain[index - 1]["image_id"]:
                    raise ValueError("sidecar: broken upstream chain")
                if record.get("transform") is None:
                    upstream = None
                elif upstream is not None:
                    upstream = multiply(record["transform"], upstream)
        original = value["original_to_normalized"]
        if upstream is not None:
            expected = multiply(a, upstream)
            if original is None or any(
                not math.isclose(original[i][j], expected[i][j], abs_tol=1e-8)
                for i in range(3)
                for j in range(3)
            ):
                raise ValueError("sidecar: inconsistent original coordinate mapping")
        elif original is not None:
            raise ValueError("sidecar: cannot invent unavailable upstream mapping")
    if value["status"] == "success" and (output is None or value["issues"]):
        raise ValueError("sidecar: success requires output without unresolved issues")
    if value["status"] == "success" and value["original_to_normalized"] is None:
        raise ValueError("sidecar: success requires original coordinate traceability")
    if value["status"] != "success" and not any(
        i["severity"] == "error" for i in value["issues"]
    ):
        raise ValueError("sidecar: non-success requires an error issue")


def validate_preprocessing_records(bundle: dict, images: dict, outcomes: dict) -> None:
    """Check canonical records against active bundle images/stage observations."""
    records = bundle.get("preprocessing_records", [])
    _unique(records, lambda r: r["page_id"], "preprocessing_records")
    for record in records:
        try:
            validate_manifest(record)
        except ValueError as error:
            raise MetadataValidationError(f"preprocessing record: {error}") from error
        page = record["page_id"]
        stage = outcomes.get((page, "preprocessing"))
        if (
            stage is None
            or stage["status"] != record["status"]
            or stage.get("config_sha256") != record["config_sha256"]
        ):
            raise MetadataValidationError(
                f"preprocessing record {page}: page/status/config differs from bundle"
            )
        for image in (
            record["upstream"]
            + [record["source"]]
            + ([record["output"]] if record["output"] else [])
        ):
            if images.get(image["image_id"]) != image:
                raise MetadataValidationError(
                    f"preprocessing record {page}: image/revision snapshot differs from bundle"
                )
