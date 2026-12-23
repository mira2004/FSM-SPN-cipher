"""Representation of a 128-bit block as a 4x4 matrix.

Column-major order is used: position (i, j) corresponds to the linear
index t = i + 4j, i.e., m_{i,j} = x_{i+4j}.
"""

from __future__ import annotations

Matrix = list[list[int]]


def to_matrix(block: bytes) -> Matrix:
    if len(block) != 16:
        raise ValueError("The block must contain exactly 16 bytes.")
    return [[block[i + 4 * j] for j in range(4)] for i in range(4)]


def to_bytes(m: Matrix) -> bytes:
    return bytes(m[t % 4][t // 4] & 0xFF for t in range(16))


def rotate_cw(m: Matrix) -> Matrix:
    """Rotation of the data matrix by 90° clockwise."""
    out = [[0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[j][3 - i] = m[i][j]
    return out


def rotate_ccw(m: Matrix) -> Matrix:
    """Rotation of the data matrix by 90° counterclockwise (inverse of rotate_cw)."""
    out = [[0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[3 - j][i] = m[i][j]
    return out


def xor_block(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def format_matrix(m: Matrix, indent: str = "    ") -> str:
    return "\n".join(indent + " ".join(f"{v:02X}" for v in row) for row in m)
