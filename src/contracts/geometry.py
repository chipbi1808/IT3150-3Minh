"""Shared finite affine matrix validation and composition (pixel-edge vectors)."""

import math

IDENTITY = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def validate_matrix(matrix: list) -> None:
    if (
        not isinstance(matrix, list)
        or len(matrix) != 3
        or any(not isinstance(row, list) or len(row) != 3 for row in matrix)
        or any(
            type(v) not in (int, float) or not math.isfinite(v)
            for row in matrix
            for v in row
        )
        or matrix[2] != [0, 0, 1]
    ):
        raise ValueError("Expected a finite affine 3x3 matrix")
    determinant = matrix[0][0] * matrix[1][1] - matrix[0][1] * matrix[1][0]
    if not math.isfinite(determinant) or determinant == 0:
        raise ValueError("Singular or out-of-range affine matrix")


def multiply(a: list, b: list) -> list:
    validate_matrix(a)
    validate_matrix(b)
    result = [
        [sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)
    ]
    validate_matrix(result)
    return result
