"""Conservative image quality analysis. Scores are measurements, not confidence."""

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from .geometry import rotate_expand


def estimate_skew(image: Image.Image, policy: dict) -> dict:
    """Projection concentration over a bounded thumbnail; always a review suggestion."""
    thumb = image.copy()
    thumb.thumbnail((768, 768), Image.Resampling.LANCZOS)
    if thumb.getextrema()[0] == thumb.getextrema()[1]:
        return {
            "suggested_correction_ccw": None,
            "scores": [],
            "reason": "Uniform raster has no reliable line direction",
        }
    extent, step = policy["max_angle"], policy["step"]
    angles = sorted(
        set(
            [0.0]
            + [round(-extent + i * step, 10) for i in range(int(2 * extent / step) + 1)]
        )
    )
    scores = []
    for angle in angles:
        rotated, _ = rotate_expand(thumb, angle)
        ink = (255 - np.asarray(rotated, dtype=np.float64)) / 255
        rows = ink.sum(axis=1)
        mass = float(rows.sum())
        score = float(np.square(rows).sum() / mass) if mass else 0.0
        scores.append({"angle_ccw": angle, "projection_score": score})
    ranked = sorted(
        scores,
        key=lambda item: (
            -item["projection_score"],
            abs(item["angle_ccw"]),
            item["angle_ccw"],
        ),
    )
    best = ranked[0]
    baseline = next(
        item["projection_score"] for item in scores if item["angle_ccw"] == 0
    )
    return {
        "suggested_correction_ccw": best["angle_ccw"],
        "scores": scores,
        "score_gain": best["projection_score"] - baseline,
        "score_margin": best["projection_score"] - ranked[1]["projection_score"],
        "reason": "Uncalibrated projection heuristic; requires human review",
    }


def denoise_preserving_dark(
    image: Image.Image, kernel: int = 3
) -> tuple[Image.Image, dict]:
    """Median restricted to darkening: original dark marks can never be erased.

    This fills bright impulses in ink; it deliberately does not remove dark pepper
    noise, which cannot safely be distinguished from punctuation or diacritics.
    See https://pillow.readthedocs.io/en/stable/reference/ImageFilter.html
    """
    median = image.filter(ImageFilter.MedianFilter(kernel))
    output = ImageChops.darker(image, median)
    histogram = ImageChops.difference(image, output).histogram()
    count = image.width * image.height
    return output, {
        "changed_pixels": count - histogram[0],
        "mean_absolute_change": sum(i * n for i, n in enumerate(histogram)) / count,
    }
