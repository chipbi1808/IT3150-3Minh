"""Image-in/image-out preprocessing; source objects and files remain unchanged."""

from dataclasses import dataclass

from PIL import Image, ImageOps

from .analysis import denoise_preserving_dark, estimate_skew
from .contract import check_dimensions, validate_config
from .geometry import IDENTITY, exif_matrix, multiply, rotate_expand, rotation_geometry


@dataclass
class NormalizedPage:
    image: Image.Image
    transform: list[list[float]]
    operations: list[dict]
    issues: list[tuple[str, str]]


def operation(
    name: str,
    status: str,
    reason: str,
    *,
    parameters=None,
    measurements=None,
    transform=None,
) -> dict:
    return {
        "name": name,
        "status": status,
        "reason": reason,
        "parameters": parameters or {},
        "measurements": measurements or {},
        "transform": transform,
    }


def normalize_image(
    image: Image.Image, config: dict, orientation_hint: dict | None = None
) -> NormalizedPage:
    validate_config(config)
    check_dimensions(image.size, config)
    current = image.copy()
    issues = []
    operations = []
    try:
        orientation = image.getexif().get(274, 1)
        matrix = exif_matrix(orientation, image.width, image.height)
        # Verified against Pillow 11.3.0 ImageOps.exif_transpose, including mirror tags.
        current = ImageOps.exif_transpose(image)
        operations.append(
            operation(
                "exif",
                "applied" if orientation != 1 else "skipped",
                "EXIF correction does not establish upright text",
                parameters={"orientation": orientation},
                transform=matrix,
            )
        )
    except (ValueError, TypeError, SyntaxError, OSError):
        matrix = [row[:] for row in IDENTITY]
        issues.append(("EXIF_INVALID", "EXIF orientation cannot be interpreted safely"))
        operations.append(
            operation("exif", "review_required", "Invalid EXIF", transform=matrix)
        )
    if (
        orientation_hint is None
        and config.get("orientation_policy") == "assume_upright"
    ):
        operations.append(
            operation(
                "orientation",
                "skipped",
                "Pipeline assumes upright text after EXIF; no human confirmation",
                parameters={"policy": "assume_upright"},
                transform=IDENTITY,
            )
        )
    elif orientation_hint is None:
        issues.append(
            ("ORIENTATION_UNCONFIRMED", "Page orientation has not been confirmed")
        )
        operations.append(
            operation(
                "orientation",
                "review_required",
                "No confirmed orientation hint",
                transform=IDENTITY,
            )
        )
    else:
        validate_hint(orientation_hint)
        current, rotation = rotate_expand(current, orientation_hint["rotation_ccw"])
        matrix = multiply(rotation, matrix)
        operations.append(
            operation(
                "orientation",
                "applied" if orientation_hint["rotation_ccw"] else "skipped",
                "Human supplied orientation after EXIF",
                parameters=orientation_hint.copy(),
                transform=rotation,
            )
        )
    if "A" in current.getbands() or "transparency" in current.info:
        rgba = current.convert("RGBA")
        current = Image.alpha_composite(
            Image.new("RGBA", rgba.size, "white"), rgba
        ).convert("RGB")
    current = current.convert("L")
    operations.append(
        operation(
            "grayscale",
            "applied",
            "8-bit grayscale; alpha composited on white",
            parameters={"input_mode": image.mode, "output_mode": "L"},
            transform=IDENTITY,
        )
    )
    if current.getextrema()[0] == current.getextrema()[1]:
        issues.append(
            (
                "BLANK_OR_LOW_INFORMATION",
                "Uniform raster requires review; no content classification was performed",
            )
        )
    noise = config["denoise"]
    if noise["mode"] == "median":
        current, measurements = denoise_preserving_dark(current, noise["kernel"])
        operations.append(
            operation(
                "denoise",
                "applied",
                "Explicit request; dark-preserving median fills bright impulses only",
                parameters={**noise, "policy": "min(original, median)"},
                measurements=measurements,
                transform=IDENTITY,
            )
        )
    else:
        operations.append(
            operation("denoise", "skipped", "Disabled by profile", transform=IDENTITY)
        )
    skew = config["deskew"]
    if skew["mode"] == "manual":
        size, _ = rotation_geometry(current.size, skew["angle"])
        check_dimensions(size, config)
        current, rotation = rotate_expand(current, skew["angle"])
        matrix = multiply(rotation, matrix)
        operations.append(
            operation(
                "deskew",
                "applied" if skew["angle"] else "skipped",
                "Explicit human supplied correction; expanded white canvas",
                parameters=skew.copy(),
                transform=rotation,
            )
        )
    elif skew["mode"] == "auto":
        estimate = estimate_skew(current, skew)
        angle = estimate["suggested_correction_ccw"]
        if angle is None or (angle != 0 and estimate.get("score_gain", 0) <= 1e-9):
            angle = 0
            issues.append(
                (
                    "DESKEW_AMBIGUOUS",
                    "No reliable projection gain; retained zero correction",
                )
            )
        size, _ = rotation_geometry(current.size, angle)
        check_dimensions(size, config)
        current, rotation = rotate_expand(current, angle)
        matrix = multiply(rotation, matrix)
        operations.append(
            operation(
                "deskew",
                "applied" if angle else "skipped",
                "Automatic bounded projection correction; expanded white canvas",
                parameters={**skew, "angle": angle},
                measurements=estimate,
                transform=rotation,
            )
        )
    elif skew["mode"] == "analyze":
        estimate = estimate_skew(current, skew)
        issues.append(
            (
                "DESKEW_REVIEW_REQUIRED",
                "Projection estimate requires human review before applying",
            )
        )
        operations.append(
            operation(
                "deskew",
                "review_required",
                "Analysis only; pixels retained",
                parameters=skew.copy(),
                measurements=estimate,
                transform=IDENTITY,
            )
        )
    else:
        operations.append(
            operation("deskew", "skipped", "Disabled by profile", transform=IDENTITY)
        )
    target = config["target_long_edge"]
    scale = target / max(current.size) if target else 1
    if not config["allow_upscale"]:
        scale = min(1, scale)
    before = current.size
    size = tuple(max(1, round(n * scale)) for n in before)
    check_dimensions(size, config)
    resize = [[size[0] / before[0], 0, 0], [0, size[1] / before[1], 0], [0, 0, 1]]
    if size != before:
        current = current.resize(size, Image.Resampling.LANCZOS)
        matrix = multiply(resize, matrix)
    operations.append(
        operation(
            "resize",
            "applied" if size != before else "skipped",
            "Aspect ratio retained up to integer dimension rounding",
            parameters={
                "from": list(before),
                "to": list(size),
                "interpolation": "LANCZOS",
                "rounding": "nearest integer, ties to even",
            },
            transform=resize,
        )
    )
    return NormalizedPage(current, matrix, operations, issues)


def validate_hint(hint: dict) -> None:
    if (
        not isinstance(hint, dict)
        or set(hint) != {"rotation_ccw", "actor", "reason"}
        or type(hint["rotation_ccw"]) is not int
        or hint["rotation_ccw"] not in (0, 90, 180, 270)
        or not all(
            isinstance(hint[k], str) and hint[k].strip() for k in ("actor", "reason")
        )
    ):
        raise ValueError(
            "Orientation hint requires rotation_ccw 0/90/180/270, actor and reason"
        )
