"""Round keys (k_0, ..., k_8): AES-128 key expansion (FIPS 197, Section 5.2).

The SubWord table is passed as a parameter; FSMCipher uses S_0 of A_sigma,
the AES table is needed for the reference AES-128.
"""

from __future__ import annotations

from typing import Sequence

ROUNDS = 8
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)


def _gf_mul(a: int, b: int) -> int:
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _build_aes_sbox() -> list[int]:
    """Standard AES table: inversion in GF(2^8) followed by the affine transformation."""
    inv = [0] * 256
    for x in range(1, 256):
        for y in range(1, 256):
            if _gf_mul(x, y) == 1:
                inv[x] = y
                break
    sbox = []
    for x in range(256):
        b = inv[x]
        s = b
        for k in range(1, 5):
            s ^= ((b << k) | (b >> (8 - k))) & 0xFF
        sbox.append(s ^ 0x63)
    return sbox


AES_SBOX: list[int] = _build_aes_sbox()
assert AES_SBOX[0x00] == 0x63 and AES_SBOX[0x01] == 0x7C and AES_SBOX[0x53] == 0xED


def expand_key(master_key: bytes, sbox: Sequence[int] = AES_SBOX, rounds: int = ROUNDS) -> list[bytes]:
    """Returns the list (k_0, ..., k_rounds) of 128-bit round keys."""
    if len(master_key) != 16:
        raise ValueError("The master key must contain exactly 16 bytes (128 bits).")
    if not 1 <= rounds <= 10:
        raise ValueError("AES-128 provides at most 10 round keys after k_0.")

    w = [list(master_key[4 * i:4 * i + 4]) for i in range(4)]
    for i in range(4, 4 * (rounds + 1)):
        temp = list(w[i - 1])
        if i % 4 == 0:
            temp = temp[1:] + temp[:1]                 # RotWord
            temp = [sbox[b] for b in temp]             # SubWord
            temp[0] ^= _RCON[i // 4 - 1]               # Rcon
        w.append([w[i - 4][j] ^ temp[j] for j in range(4)])

    return [bytes(w[4 * r] + w[4 * r + 1] + w[4 * r + 2] + w[4 * r + 3]) for r in range(rounds + 1)]
