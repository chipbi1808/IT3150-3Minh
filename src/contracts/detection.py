"""Detection records share the bundle contract without requiring OCR predictions."""

import math

from .validation import MetadataValidationError, _check_bbox, _unique


def _fail(location: str, message: str) -> None:
    raise MetadataValidationError(f"{location}: {message}")


def _polygon(points: list, bbox: list, location: str) -> None:
    x0, y0, x1, y1 = bbox
    if any(not (x0 <= x <= x1 and y0 <= y <= y1) for x, y in points):
        _fail(location, "polygon must lie within its bounding box")
    points = points[:-1] if points[0] == points[-1] else points
    if len({tuple(p) for p in points}) != len(points) or len(points) < 3:
        _fail(location, "polygon contains duplicate vertices")
    edges = list(zip(points, points[1:] + points[:1]))
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
    if area == 0 or (isinstance(area, float) and not math.isfinite(area)):
        _fail(location, "polygon must have nonzero area")
    for i, (a, b) in enumerate(edges):
        for j, (c, d) in enumerate(edges[i + 1 :], i + 1):
            if j == i + 1 or (i == 0 and j == len(edges) - 1):
                continue
            if _intersects(a, b, c, d):
                _fail(location, "polygon has a self intersection")


def _intersects(a: list, b: list, c: list, d: list) -> bool:
    def cross(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    abc, abd, cda, cdb = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if ((abc > 0 > abd) or (abc < 0 < abd)) and ((cda > 0 > cdb) or (cda < 0 < cdb)):
        return True
    return any(
        v == 0
        and min(p[0], q[0]) <= r[0] <= max(p[0], q[0])
        and min(p[1], q[1]) <= r[1] <= max(p[1], q[1])
        for v, p, q, r in [
            (abc, a, b, c),
            (abd, a, b, d),
            (cda, c, d, a),
            (cdb, c, d, b),
        ]
    )


def _detector(
    record: dict, outcome: dict, location: str, image_id: str, revision_id: str
) -> None:
    if any(
        record["detector"][k] != outcome.get(k)
        for k in ("model_id", "model_version", "config_sha256")
    ):
        _fail(location, "detector provenance must match the page stage")
    if outcome["status"] == "not_run":
        _fail(location, "unexecuted detector cannot publish detection provenance")
    if (
        "provenance" in outcome
        and {"image_id": image_id, "revision_id": revision_id}
        not in outcome["provenance"]["input_images"]
    ):
        _fail(location, "detector input does not match stage provenance")


def _trace_to_original(source: dict, images: dict, location: str) -> None:
    seen = set()
    while True:
        if (
            source["image_id"] in seen
            or source["status"] != "ready"
            or source["role"] not in ("original", "edited", "normalized")
        ):
            _fail(
                location,
                "ready region requires an acyclic unmasked original coordinate chain",
            )
        seen.add(source["image_id"])
        if source["role"] == "original":
            return
        if "transform" not in source:
            _fail(location, "original coordinate chain is unavailable; review required")
        source = images[source["source_image_id"]]


def validate_text_regions(bundle: dict, images: dict, outcomes: dict) -> dict:
    """Return the validated detection index; never enrich or mutate input."""
    regions = bundle.get("text_regions", [])
    _unique(regions, lambda r: r["region_id"], "text_regions")
    by_id = {r["region_id"]: r for r in regions}
    for r in regions:
        location = f"text region {r['region_id']}"
        source, detected = (
            images.get(r["image_id"]),
            images.get(r["detection_image_id"]),
        )
        if (
            source is None
            or source["page_id"] != r["page_id"]
            or source["role"] not in ("normalized", "edited")
            or source["status"] != "ready"
        ):
            _fail(location, "reference image must be a ready unmasked page")
        if source["revision_id"] != r["image_revision_id"]:
            _fail(location, "source image revision is stale")
        if r["status"] == "ready" or bundle.get("inference_policy") == "automatic_raw":
            _trace_to_original(source, images, location)
        if (
            detected is None
            or detected["page_id"] != r["page_id"]
            or detected["revision_id"] != r["detection_image_revision_id"]
            or detected["status"] != "ready"
        ):
            _fail(location, "detection image/page/revision is invalid")
        if detected["image_id"] != source["image_id"] and (
            detected["role"] != "masked"
            or detected.get("source_image_id") != source["image_id"]
        ):
            _fail(
                location, "detection must use the source or its identity-masked image"
            )
        stage = outcomes[(r["page_id"], "segmentation")]
        if stage["status"] == "not_run" or not mfd_available(
            bundle, outcomes, r["page_id"]
        ):
            _fail(
                location,
                "detection records require executed segmentation and successful mfd",
            )
        formulas = [
            f
            for f in bundle["formula_regions"]
            if f["page_id"] == r["page_id"] and f["disposition"] == "include"
        ]
        if formulas and (
            detected["role"] != "masked"
            or outcomes[(r["page_id"], "masking")]["status"] != "success"
            or not any(
                m["masked_image_id"] == detected["image_id"] for m in bundle["masks"]
            )
        ):
            _fail(location, "formula page detection requires successful linked masking")
        _check_bbox(r["bbox"], source, location)
        _polygon(r["polygon"], r["bbox"], location)
        _detector(
            r,
            stage,
            location,
            r["detection_image_id"],
            r["detection_image_revision_id"],
        )
        if r["disposition"] == "excluded" and not r.get("exclusion_reason"):
            _fail(location, "excluded detection requires a reason")
        if r["status"] != "ready" and not any(
            i["severity"] == "error" for i in r["issues"]
        ):
            _fail(location, "unresolved detection requires an error issue")
        crop = images.get(r["crop_image_id"])
        if r["crop_image_id"] is not None:
            if (
                crop is None
                or crop["role"] != "text_crop"
                or crop["page_id"] != r["page_id"]
                or crop.get("source_image_id") != source["image_id"]
            ):
                _fail(location, "crop must reference the unmasked region source")
            cx0, cy0, cx1, cy1 = crop["source_bbox"]
            x0, y0, x1, y1 = r["bbox"]
            if not (cx0 <= x0 < x1 <= cx1 and cy0 <= y0 < y1 <= cy1):
                _fail(location, "crop must contain the complete detection")
            if "transform" in crop and crop["transform"] != [
                [1, 0, -cx0],
                [0, 1, -cy0],
                [0, 0, 1],
            ]:
                _fail(location, "crop transform must map its source bounding box")
        if r["status"] == "ready" and (
            crop is None
            or crop["status"] != "ready"
            or any(i["severity"] == "error" for i in r["issues"])
        ):
            _fail(location, "ready detection requires a ready crop and no error")
        if r["status"] == "ready" and r["disposition"] == "include":
            a, b, c, d = crop["source_bbox"]
            for formula in formulas:
                x0, y0, x1, y1 = formula["bbox"]
                if formula["image_id"] != source["image_id"] or (
                    max(a, x0) < min(c, x1) and max(b, y0) < min(d, y1)
                ):
                    _fail(
                        location,
                        "text crop overlaps a formula or its coordinate source is inconsistent; review required",
                    )
    for page in bundle["pages"]:
        page_id = page["page_id"]
        stage = outcomes[(page_id, "segmentation")]
        page_regions = [r for r in regions if r["page_id"] == page_id]
        uses_regions = (
            bool(page_regions)
            or stage.get("result_basis") == "text_regions"
            or any(o["page_id"] == page_id for o in bundle.get("region_orders", []))
        )
        if uses_regions and (
            "text_regions" not in bundle or stage.get("result_basis") != "text_regions"
        ):
            _fail(
                page_id,
                "region representation requires explicit text_regions result_basis and collection",
            )
        if "result_basis" in stage and stage["status"] == "not_run":
            _fail(page_id, "unexecuted segmentation cannot declare a result basis")
        if stage.get("result_basis") == "text_regions" and stage["status"] in (
            "success",
            "partial",
        ):
            included = [r for r in page_regions if r["disposition"] == "include"]
            if stage.get("result_count") != len(included):
                _fail(
                    page_id,
                    "segmentation result_count must match included text regions",
                )
            if not all(stage.get(k) for k in ("model_id", "model_version")):
                _fail(page_id, "segmentation detector model identity is required")
            if stage["status"] == "success" and any(
                r["status"] != "ready" for r in included
            ):
                _fail(
                    page_id,
                    "successful segmentation cannot contain unresolved included regions",
                )
        if page["status"] == "blank" and page_regions:
            _fail(page_id, "blank page cannot contain text regions")
    for formula in bundle["formula_regions"]:
        if "detector" in formula:
            location = f"formula {formula['formula_id']}"
            if (
                formula["image_revision_id"]
                != images[formula["image_id"]]["revision_id"]
            ):
                _fail(location, "formula detector source revision is stale")
            _polygon(formula["polygon"], formula["bbox"], location)
            _detector(
                formula,
                outcomes[(formula["page_id"], "mfd")],
                location,
                formula["image_id"],
                formula["image_revision_id"],
            )
    for stage in outcomes.values():
        if "result_basis" in stage and stage["stage"] != "segmentation":
            _fail(stage["page_id"], "result_basis is only defined for segmentation")
    return by_id


def validate_region_orders(bundle: dict, regions: dict, outcomes: dict) -> dict:
    """Validate explicit geometric order independently of recognition/layout."""
    orders = bundle.get("region_orders", [])
    _unique(orders, lambda o: o["page_id"], "region_orders")
    formulas = {f["formula_id"]: f for f in bundle["formula_regions"]}
    pages = {p["page_id"] for p in bundle["pages"]}
    block_ids, item_ids, ordered_text = set(), set(), {}
    for order in orders:
        page = order["page_id"]
        if page not in pages:
            _fail(page, "region order refers to unknown page")
        stage = outcomes[(page, "segmentation")]
        if stage["status"] == "not_run":
            _fail(page, "unexecuted segmentation cannot publish a region order")
        if order["status"] == "review_required" and (
            stage["status"] == "success"
            or not any(i["severity"] == "error" for i in order["issues"])
        ):
            _fail(page, "ambiguous region order requires an error and unresolved stage")
        if order["status"] == "ready" and any(
            i["severity"] == "error" for i in order["issues"]
        ):
            _fail(page, "ready region order cannot contain error issues")
        blocks = order["blocks"]
        if sorted(b["block_order"] for b in blocks) != list(range(1, len(blocks) + 1)):
            _fail(page, "region block_order must be unique and contiguous")
        placed = []
        for block in sorted(blocks, key=lambda b: b["block_order"]):
            if block["block_id"] in block_ids:
                _fail(page, "duplicate region block ID")
            block_ids.add(block["block_id"])
            for item in block["items"]:
                if item["item_id"] in item_ids:
                    _fail(page, "duplicate region order item ID")
                item_ids.add(item["item_id"])
                target = (regions if item["kind"] == "text_region" else formulas).get(
                    item["target_id"]
                )
                if (
                    target is None
                    or target["page_id"] != page
                    or target["disposition"] != "include"
                ):
                    _fail(
                        page, "region order references unknown/foreign/excluded region"
                    )
                if (
                    item["kind"] == "formula"
                    and target["kind"] == "display"
                    and len(block["items"]) != 1
                ):
                    _fail(page, "display formula requires its own region block")
                placed.append((item["kind"], item["target_id"]))
        expected = [
            ("text_region", r["region_id"])
            for r in regions.values()
            if r["page_id"] == page and r["disposition"] == "include"
        ]
        expected += [
            ("formula", f["formula_id"])
            for f in formulas.values()
            if f["page_id"] == page and f["disposition"] == "include"
        ]
        if sorted(placed) != sorted(expected):
            _fail(
                page,
                "region order must include each accepted text/formula region exactly once",
            )
        ordered_text[page] = [key for kind, key in placed if kind == "text_region"]
    for page in pages:
        stage = outcomes[(page, "segmentation")]
        if (
            stage.get("result_basis") == "text_regions"
            and stage["status"] in ("success", "partial")
            and page not in ordered_text
        ):
            _fail(
                page,
                "executed region segmentation requires order, including an empty page order",
            )
    return ordered_text


def preprocessing_available(bundle, outcomes, page):
    stage = outcomes[(page, "preprocessing")]
    if stage["status"] == "success":
        return True
    records = [
        r for r in bundle.get("preprocessing_records", []) if r["page_id"] == page
    ]
    return (
        bundle.get("inference_policy") == "automatic_raw"
        and stage["status"] == "review_required"
        and bool(stage["issues"])
        and all(
            i["code"] in ("BLANK_OR_LOW_INFORMATION", "DESKEW_AMBIGUOUS")
            for i in stage["issues"]
        )
        and len(records) == 1
        and records[0]["output"] is not None
        and records[0]["original_to_normalized"] is not None
        and records[0]["config"].get("orientation_policy") == "assume_upright"
        and records[0]["config"]["deskew"]["mode"] == "auto"
    )


def mfd_available(bundle, outcomes, page):
    if bundle.get("pipeline_mode", "text_formula") == "text_only":
        return True
    stage = outcomes[(page, "mfd")]
    if stage["status"] == "success":
        return True
    return (
        bundle.get("inference_policy") == "automatic_raw"
        and stage["status"] == "review_required"
        and bool(stage["issues"])
        and bool(stage.get("provenance", {}).get("input_images"))
        and stage.get("result_count")
        == sum(f["page_id"] == page for f in bundle["formula_regions"])
    )


def validate_recognition_link(
    line: dict, region: dict | None, outcomes: dict, bundle: dict | None = None
) -> None:
    bundle = bundle or {}
    location = f"line {line['line_id']}"
    if (
        region is None
        or region["page_id"] != line["page_id"]
        or region["disposition"] != "include"
        or region["status"]
        not in (
            ("ready", "review_required")
            if bundle.get("inference_policy") == "automatic_raw"
            else ("ready",)
        )
        or region["crop_image_id"] is None
    ):
        _fail(
            location,
            "recognition link must reference a ready included text region of this page",
        )
    if region["status"] != "ready" and (
        line["status"] == "ok" or not all(i in line["issues"] for i in region["issues"])
    ):
        _fail(location, "raw prediction must retain source uncertainty")
    if (line["image_id"], line["crop_image_id"]) != (
        region["image_id"],
        region["crop_image_id"],
    ):
        _fail(location, "recognition source/crop does not match linked detection")
    if outcomes[(line["page_id"], "ocr")]["status"] == "not_run":
        _fail(location, "recognition line cannot exist before OCR execution")


def validate_recognition_coverage(
    bundle: dict, ordered_text: dict, outcomes: dict
) -> None:
    for page, expected in ordered_text.items():
        lines = sorted(
            (r for r in bundle["text_lines"] if r["page_id"] == page),
            key=lambda r: r["reading_order"],
        )
        actual = [r.get("region_id") for r in lines]
        if any(key is None for key in actual) or len(actual) != len(set(actual)):
            _fail(page, "new region representation requires unique recognition links")
        if actual != [key for key in expected if key in actual]:
            _fail(page, "recognition links violate region reading order")
        if outcomes[(page, "ocr")]["status"] == "success" and actual != expected:
            _fail(page, "successful OCR must account for every included text region")


def validate_reconstruction_order(bundle: dict, outcomes: dict) -> None:
    """Content layout must preserve the previously declared geometric sequence."""
    orders = {o["page_id"]: o for o in bundle.get("region_orders", [])}
    segments = {s["segment_id"]: s for s in bundle["text_segments"]}
    lines = {line["line_id"]: line for line in bundle["text_lines"]}
    for layout in bundle["layouts"]:
        page = layout["page_id"]
        if (
            page not in orders
            or outcomes[(page, "reconstruction")]["status"] != "success"
        ):
            continue
        expected = [
            (item["kind"], item["target_id"])
            for block in sorted(orders[page]["blocks"], key=lambda b: b["block_order"])
            for item in block["items"]
        ]
        actual = []
        for block in sorted(layout["blocks"], key=lambda b: b["block_order"]):
            for item in block["items"]:
                if item["kind"] == "formula":
                    actual.append(("formula", item["formula_id"]))
                else:
                    line = lines[segments[item["segment_id"]]["line_id"]]
                    key = ("text_region", line["region_id"])
                    if not actual or actual[-1] != key:
                        actual.append(key)
        if actual != expected:
            _fail(page, "reconstruction violates the detection region order")


def validate_recognition_inputs(bundle: dict, images: dict, outcomes: dict) -> None:
    """When recorded, model provenance must cover actual recognition crop inputs."""
    used_inputs = set()
    regions = {r["region_id"]: r for r in bundle.get("text_regions", [])}
    for line in bundle["text_lines"]:
        region = regions.get(line.get("region_id"))
        if bundle.get("inference_policy") == "automatic_raw":
            crop = images.get(line["crop_image_id"])
            if (
                crop is None
                or "sha256" not in crop
                or (line["status"] != "failed" and crop["status"] != "ready")
            ):
                _fail(
                    line["line_id"], "raw recognition requires a verified source crop"
                )
        key = line.get("model_input_image_id")
        if key is None:
            if (
                region
                and line["status"] != "failed"
                and region["detection_image_id"] != region["image_id"]
                and bundle.get("inference_policy") == "automatic_raw"
            ):
                _fail(
                    line["line_id"],
                    "raw formula-page OCR requires a masked model input",
                )
            continue
        used_inputs.add(key)
        record = images.get(key)
        source = images.get(region["detection_image_id"]) if region else None
        if (
            bundle.get("inference_policy") != "automatic_raw"
            or record is None
            or source is None
            or record["role"] != "text_model_input"
            or record["page_id"] != line["page_id"]
            or record["status"] != "ready"
            or record.get("source_image_id") != source["image_id"]
            or record.get("source_image_revision_id") != source["revision_id"]
            or record.get("source_bbox") != line["bbox"]
            or "sha256" not in record
            or "padding" not in record
        ):
            _fail(line["line_id"], "invalid raw model input source/revision/crop/hash")
        _trace_to_original(
            images[source["source_image_id"]] if source["role"] == "masked" else source,
            images,
            line["line_id"],
        )
        _check_bbox(record["source_bbox"], source, line["line_id"])
        a, b, c, d = record["source_bbox"]
        top, right, bottom, left = record["padding"]
        if record.get("size") != {
            "width": c - a + left + right,
            "height": d - b + top + bottom,
        } or record.get("transform") != [[1, 0, left - a], [0, 1, top - b], [0, 0, 1]]:
            _fail(
                line["line_id"],
                "raw model input geometry does not match crop and padding",
            )
    if used_inputs != {
        i["image_id"] for i in images.values() if i["role"] == "text_model_input"
    }:
        _fail("images", "model inputs must be linked to actual recognition lines")
    formulas = {f["formula_id"]: f for f in bundle["formula_regions"]}
    for (page, name), stage in outcomes.items():
        if name not in ("ocr", "formula_recognition") or "provenance" not in stage:
            continue
        if name == "ocr":
            crops = [
                line.get("model_input_image_id", line["crop_image_id"])
                for line in bundle["text_lines"]
                if line["page_id"] == page
            ]
            role = "text_crop"
        else:
            crops = [
                formulas[p["formula_id"]]["crop_image_id"]
                for p in bundle["formula_predictions"]
                if formulas[p["formula_id"]]["page_id"] == page
            ]
            role = "formula_crop"
        expected = {(key, images[key]["revision_id"]) for key in crops}
        actual = {
            (r["image_id"], r["revision_id"])
            for r in stage["provenance"]["input_images"]
        }
        if not expected <= actual or any(
            images[key]["role"]
            not in (("text_crop", "text_model_input") if name == "ocr" else (role,))
            for key, _ in actual
        ):
            _fail(
                page,
                f"{name} recognition provenance does not cover the actual {role} inputs",
            )
        if stage["status"] == "success" and actual != expected:
            _fail(
                page,
                f"{name} successful recognition provenance has unaccounted crop inputs",
            )
