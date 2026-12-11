"""Sidecar and config contracts do not require the image/model runtime."""

from copy import deepcopy
from pathlib import Path

import pytest

from src.contracts.io import read_json
from src.preprocessing.contract import validate_config, validate_manifest

ROOT = Path(__file__).resolve().parents[1]


def test_example_sidecar_and_profile_are_valid():
    validate_manifest(read_json(ROOT / "examples/preprocessing_manifest.json"))
    validate_config(read_json(ROOT / "examples/preprocessing_config.json"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_pixels", True),
        ("max_bytes", 0),
        ("max_dimension", 100.0),
        ("target_long_edge", -1),
        ("allow_upscale", 1),
        ("unknown", "x"),
    ],
)
def test_invalid_profile_is_rejected(field, value):
    config = read_json(ROOT / "examples/preprocessing_config.json")
    config[field] = value
    with pytest.raises(ValueError):
        validate_config(config)


def test_filter_requires_auditable_request():
    config = read_json(ROOT / "examples/preprocessing_config.json")
    config["denoise"]["mode"] = "median"
    with pytest.raises(ValueError, match="actor|reason"):
        validate_config(config)


@pytest.mark.parametrize(
    "change", ["missing", "nonfinite", "inverse", "hash", "identity"]
)
def test_sidecar_rejects_inconsistent_metadata(change):
    data = deepcopy(read_json(ROOT / "examples/preprocessing_manifest.json"))
    if change == "missing":
        del data["operations"]
    elif change == "nonfinite":
        data["source_to_normalized"][0][0] = float("nan")
    elif change == "inverse":
        data["normalized_to_source"][0][0] = 2
    elif change == "hash":
        data["config_sha256"] = "0" * 64
    else:
        data["output"]["source_image_id"] = "another-image"
    with pytest.raises(ValueError):
        validate_manifest(data)


@pytest.mark.parametrize(
    "change",
    [
        "original_mapping",
        "operation_matrix",
        "unavailable",
        "ready_size",
        "source_role",
    ],
)
def test_sidecar_rejects_invalid_geometry_and_source_contract(change):
    data = read_json(ROOT / "examples/preprocessing_manifest.json")
    if change == "original_mapping":
        data["original_to_normalized"][0][0] = 0
    elif change == "operation_matrix":
        data["operations"][0]["transform"][2] = [1, 0, 1]
    elif change == "unavailable":
        data["status"] = "success"
        data["issues"] = []
        data["original_to_normalized"] = None
    elif change == "ready_size":
        del data["output"]["size"]
    else:
        data["source"]["role"] = "masked"
    with pytest.raises(ValueError):
        validate_manifest(data)


def test_target_size_cannot_exceed_resource_profile():
    data = read_json(ROOT / "examples/preprocessing_config.json")
    data["target_long_edge"] = 10**300
    with pytest.raises(ValueError):
        validate_config(data)


def canonical_preprocessing_bundle():
    record = read_json(ROOT / "examples/preprocessing_manifest.json")
    bundle = read_json(ROOT / "examples/pipeline_scenarios.json")
    page = record["page_id"]
    bundle.update(
        run_id=record["run_id"],
        stage="preprocessing",
        pages=[
            {
                "page_id": page,
                "page_index": 1,
                "status": "review_required",
                "issues": record["issues"],
            }
        ],
        images=deepcopy(record["upstream"] + [record["source"], record["output"]]),
        formula_regions=[],
        formula_predictions=[],
        masks=[],
        text_lines=[],
        text_segments=[],
        layouts=[],
        revisions=[],
        preprocessing_records=[record],
    )
    from src.contracts.validators import STAGES

    bundle["stage_outcomes"] = [
        {"page_id": page, "stage": stage, "status": "not_run", "issues": []}
        for stage in STAGES
    ]
    bundle["stage_outcomes"][0].update(
        status=record["status"],
        issues=record["issues"],
        config_sha256=record["config_sha256"],
    )
    return bundle


def test_preprocessing_definitions_are_shared_with_canonical_bundle():
    from src.contracts.validators import validate_bundle

    wrapper = read_json(ROOT / "schemas/preprocessing_manifest.schema.json")
    assert "$ref" in wrapper
    assert all(set(value) == {"$ref"} for value in wrapper.get("$defs", {}).values())
    bundle = canonical_preprocessing_bundle()
    validate_bundle(bundle)


@pytest.mark.parametrize(
    "change", ["source", "output", "status", "inverse", "config", "duplicate", "page"]
)
def test_canonical_preprocessing_rejects_inconsistent_record(change):
    from src.contracts.validators import MetadataValidationError, validate_bundle

    b = deepcopy(canonical_preprocessing_bundle())
    r = b["preprocessing_records"][0]
    if change == "source":
        r["source"]["revision_id"] = "foreign-revision"
    elif change == "output":
        r["output"]["sha256"] = "0" * 64
    elif change == "status":
        b["stage_outcomes"][0]["status"] = "not_run"
    elif change == "inverse":
        r["normalized_to_source"][0][0] = 2
    elif change == "config":
        b["stage_outcomes"][0]["config_sha256"] = "0" * 64
    elif change == "duplicate":
        b["preprocessing_records"].append(deepcopy(r))
    else:
        r["page_id"] = "unknown-page"
    with pytest.raises(MetadataValidationError):
        validate_bundle(b)


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision_id", "invented-revision"),
        ("sha256", "0" * 64),
        ("role", "edited"),
        ("path", "other-image.png"),
    ],
)
def test_ready_observation_cannot_conflict_with_original_source_declaration(
    field, value
):
    record = read_json(ROOT / "examples/preprocessing_manifest.json")
    record["declared_source"][field] = value
    with pytest.raises(ValueError, match="declar|source"):
        validate_manifest(record)


def test_observed_hash_may_be_added_when_original_declaration_had_no_hash():
    record = read_json(ROOT / "examples/preprocessing_manifest.json")
    del record["declared_source"]["sha256"]
    validate_manifest(record)


def test_legacy_schema_fragment_aliases_resolve_offline_to_shared_definitions():
    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    base = "https://it3150.invalid/schemas/"
    resources = [
        (base + name, Resource.from_contents(read_json(ROOT / "schemas" / name)))
        for name in ("definitions.schema.json", "preprocessing_manifest.schema.json")
    ]
    registry = Registry().with_resources(resources)
    for suffix, fixture in [
        ("", "preprocessing_manifest.json"),
        ("#/$defs/config", "preprocessing_config.json"),
    ]:
        schema = {"$ref": base + "preprocessing_manifest.schema.json" + suffix}
        Draft202012Validator(schema, registry=registry).validate(
            read_json(ROOT / "examples" / fixture)
        )
