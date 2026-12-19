"""Affine transforms of pixel edges, with column vectors and expanded rotations."""

import math

from src.contracts.geometry import IDENTITY, multiply, validate_matrix

__all__ = [
    "IDENTITY",
    "exif_matrix",
    "invert",
    "map_bbox",
    "map_point",
    "multiply",
    "rotate_expand",
    "rotation_geometry",
    "validate_matrix",
]


def invert(matrix: list) -> list:
    validate_matrix(matrix)
    a, b, c = matrix[0]
    d, e, f = matrix[1]
    det = a * e - b * d
    result = [
        [e / det, -b / det, (b * f - e * c) / det],
        [-d / det, a / det, (d * c - a * f) / det],
        [0, 0, 1],
    ]
    validate_matrix(result)
    return result


def map_point(matrix: list, point: tuple[float, float]) -> list[float]:
    validate_matrix(matrix)
    if len(point) != 2 or any(
        type(v) not in (int, float) or not math.isfinite(v) for v in point
    ):
        raise ValueError("Expected a finite 2D point")
    x, y = point
    result = [
        matrix[0][0] * x + matrix[0][1] * y + matrix[0][2],
        matrix[1][0] * x + matrix[1][1] * y + matrix[1][2],
    ]
    if not all(math.isfinite(v) for v in result):
        raise ValueError("Point transform overflow")
    return result


def map_bbox(matrix: list, bbox: list) -> tuple[list, list]:
    if len(bbox) != 4 or any(
        type(v) not in (int, float) or not math.isfinite(v) for v in bbox
    ):
        raise ValueError("Expected a finite bbox")
    x0, y0, x1, y1 = bbox
    if x0 >= x1 or y0 >= y1:
        raise ValueError("Empty bbox")
    polygon = [map_point(matrix, p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    xs, ys = zip(*polygon)
    return polygon, [
        math.floor(min(xs)),
        math.floor(min(ys)),
        math.ceil(max(xs)),
        math.ceil(max(ys)),
    ]


def exif_matrix(orientation: int, width: int, height: int) -> list:
    matrices = {
        1: IDENTITY,
        2: [[-1, 0, width], [0, 1, 0], [0, 0, 1]],
        3: [[-1, 0, width], [0, -1, height], [0, 0, 1]],
        4: [[1, 0, 0], [0, -1, height], [0, 0, 1]],
        5: [[0, 1, 0], [1, 0, 0], [0, 0, 1]],
        6: [[0, -1, height], [1, 0, 0], [0, 0, 1]],
        7: [[0, -1, height], [-1, 0, width], [0, 0, 1]],
        8: [[0, 1, 0], [-1, 0, width], [0, 0, 1]],
    }
    if type(orientation) is not int or orientation not in matrices:
        raise ValueError("Invalid EXIF orientation")
    return [row[:] for row in matrices[orientation]]


def rotation_geometry(
    size: tuple[int, int], angle: float
) -> tuple[tuple[int, int], list]:
    if type(angle) not in (int, float) or not math.isfinite(angle):
        raise ValueError("Expected a finite rotation angle")
    radians = math.radians(angle % 360)
    c, s = round(math.cos(radians), 15), round(math.sin(radians), 15)
    rotation = [[c, s, 0], [-s, c, 0], [0, 0, 1]]
    w, h = size
    _, bounds = map_bbox(rotation, [0, 0, w, h])
    x0, y0, x1, y1 = bounds
    rotation[0][2] = -x0
    rotation[1][2] = -y0
    return (x1 - x0, y1 - y0), rotation


def rotate_expand(image, angle: float):
    # Pillow's affine sampler takes the inverse mapping; coordinates refer to pixel edges.
    # https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.Image.transform
    from PIL import Image

    if angle % 360 == 0:
        return image.copy(), [row[:] for row in IDENTITY]
    size, matrix = rotation_geometry(image.size, angle)
    inverse = invert(matrix)
    output = image.transform(
        size,
        Image.Transform.AFFINE,
        inverse[0] + inverse[1],
        resample=Image.Resampling.BICUBIC,
        fillcolor=255,
    )
    return output, matrix
