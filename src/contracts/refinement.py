"""Canonical one-level lineage for optional segmentation refinement; no pixel imports."""

from .detection import _polygon
from .validation import MetadataValidationError, _check_bbox, _unique


def _inside(point, polygon):
    x, y = point
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0])
        if (
            abs(cross) <= 1e-6
            and min(a[0], b[0]) - 1e-7 <= x <= max(a[0], b[0]) + 1e-7
            and min(a[1], b[1]) - 1e-7 <= y <= max(a[1], b[1]) + 1e-7
        ):
            return True
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (
            b[1] - a[1]
        ) + a[0]:
            inside = not inside
    return inside


def _contains_polygon(outer, inner):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    for a, b in zip(inner, inner[1:] + inner[:1]):
        if not _inside(a, outer) or not _inside(
            [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], outer
        ):
            return False
        for c, d in zip(outer, outer[1:] + outer[:1]):
            if (
                cross(a, b, c) * cross(a, b, d) < -1e-10
                and cross(c, d, a) * cross(c, d, b) < -1e-10
            ):
                return False
    return True


def validate_refinement_records(bundle, images, regions, outcomes):
    records = bundle.get("region_refinement_records", [])
    _unique(records, lambda r: r["record_id"], "refinement record")
    _unique(records, lambda r: r["page_id"], "refinement page")
    for record in records:

        def fail(message, record_id=record["record_id"]):
            raise MetadataValidationError(f"refinement {record_id}: {message}")

        image = images.get(record["image_id"])
        if (
            image is None
            or image["page_id"] != record["page_id"]
            or image["revision_id"] != record["image_revision_id"]
        ):
            fail("source page/revision mismatch")
        stage = outcomes.get((record["page_id"], "segmentation"))
        if (
            not stage
            or stage["status"] == "not_run"
            or stage.get("config_sha256") != record["config_sha256"]
        ):
            fail("stage/config mismatch")
        stage_artifacts = stage.get("provenance", {}).get("artifacts", [])
        if not record["artifacts"] or any(
            a not in stage_artifacts for a in record["artifacts"]
        ):
            fail("unlinked artifacts")
        hashes = {a["sha256"] for a in record["artifacts"] if a["kind"] == "raw_output"}
        boxes = {b["box_id"]: b for b in record["source_boxes"]}
        components = {c["component_id"]: c for c in record["components"]}
        _unique(record["source_boxes"], lambda b: b["box_id"], "source box")
        _unique(record["components"], lambda c: c["component_id"], "component")
        _unique(record["regions"], lambda r: r["region_id"], "refined region")
        if set(boxes) & set(components) or (set(boxes) | set(components)) & set(
            regions
        ):
            fail("source identities must be distinct from effective region identities")
        for box in boxes.values():
            _check_bbox(box["bbox"], image, "source box")
            _polygon(box["polygon"], box["bbox"], "source box")
            if box["artifact_sha256"] not in hashes:
                fail("source box raw artifact hash missing")
        expected = {
            r["region_id"]
            for r in regions.values()
            if r["page_id"] == record["page_id"] and r["disposition"] == "include"
        }
        actual = {r["region_id"] for r in record["regions"]}
        if actual != expected:
            fail("effective region coverage mismatch")
        uncertain = record["issues"] or any(
            c["disposition"] in ("suspect", "unresolved", "noise_candidate")
            or c["reason"] == "CC_ONLY_UNCONFIRMED_PROPOSAL"
            for c in components.values()
        )
        if uncertain and stage["status"] == "success":
            fail("unresolved refinement cannot report successful segmentation")
        if uncertain and not record["issues"]:
            fail("unresolved components require explicit refinement issues")
        used_boxes, used_components = [], []
        for entry in record["regions"]:
            region = regions.get(entry["region_id"])
            if (
                region["image_id"] != record["image_id"]
                or region["image_revision_id"] != record["image_revision_id"]
            ):
                fail("effective region source mismatch")
            if (
                entry["bbox_after"] != region["bbox"]
                or entry["polygon_after"] != region["polygon"]
            ):
                fail("effective geometry mismatch")
            _check_bbox(entry["bbox_before"], image, "before geometry")
            _polygon(entry["polygon_before"], entry["bbox_before"], "before geometry")
            if not entry["source_box_ids"] and not entry["component_ids"]:
                fail("effective region has no ancestors")
            if any(
                key not in boxes or boxes[key]["excluded_reason"] is not None
                for key in entry["source_box_ids"]
            ):
                fail("unknown/excluded parent source")
            if any(key not in components for key in entry["component_ids"]):
                fail("unknown component parent")
            if not entry["source_box_ids"] and region["status"] == "ready":
                fail("CC-only proposal must require review")
            if region["status"] == "ready":
                crop = images[region["crop_image_id"]]
                a, b, c, d = crop["source_bbox"]
                for mask in bundle["masks"]:
                    if mask["page_id"] != record["page_id"]:
                        continue
                    for barrier in mask["regions"]:
                        x0, y0, x1, y1 = barrier["mask_bbox"]
                        if max(a, x0) < min(c, x1) and max(b, y0) < min(d, y1):
                            fail("ready refined crop overlaps formula mask")
            for key in entry["source_box_ids"]:
                if not _contains_polygon(
                    entry["polygon_before"], boxes[key]["polygon"]
                ):
                    fail("before geometry omits source ink")
                if not _contains_polygon(region["polygon"], boxes[key]["polygon"]):
                    fail("effective geometry omits source ink")
            for key in entry["component_ids"]:
                a, b, c, d = components[key]["bbox"]
                if not _contains_polygon(
                    region["polygon"], [[a, b], [c, b], [c, d], [a, d]]
                ):
                    fail("effective geometry omits attached component")
            if entry["decisions"] == ["UNCHANGED"]:
                if len(entry["source_box_ids"]) != 1 or entry["component_ids"]:
                    fail("unchanged geometry needs one raw source")
                source = boxes[entry["source_box_ids"][0]]
                if any(
                    region[k] != source[k] for k in ("bbox", "polygon", "confidence")
                ):
                    fail("unchanged source geometry/confidence mismatch")
            if entry["decisions"] != ["UNCHANGED"] and region["confidence"] is not None:
                fail("derived geometry must not invent detector confidence")
            used_boxes.extend(entry["source_box_ids"])
            used_components.extend(entry["component_ids"])
            for key in entry["component_ids"]:
                if components[key]["owner_region_id"] != entry["region_id"]:
                    fail("component ownership mismatch")
        if len(set(used_boxes)) != len(used_boxes) or set(used_boxes) != {
            k for k, b in boxes.items() if b["excluded_reason"] is None
        }:
            fail("lost/duplicated source box")
        if len(set(used_components)) != len(used_components):
            fail("component assigned twice")
        for component in components.values():
            _check_bbox(component["bbox"], image, "component")
            owner = component["owner_region_id"]
            if owner is not None and (
                owner not in actual or component["component_id"] not in used_components
            ):
                fail("component owner missing")
            if component["disposition"] == "attach" and owner is None:
                fail("attached component needs owner")
            if component["disposition"] != "attach" and owner is not None:
                fail("only attached components may own a region")
