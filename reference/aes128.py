"""Reference AES-128 (FIPS 197) for comparison with the FSM cipher in the statistical experiments.

Used only as the baseline algorithm: 10 rounds, the standard S-box table,
the standard key expansion (fsm_cipher.key_schedule.expand_key with the AES table).
Correctness is checked against the FIPS 197 vector, Appendix C.1 (tests/test_experiments.py).
"""

from __future__ import annotations

from fsm_cipher.key_schedule import AES_SBOX, expand_key

ROUNDS = 10


def _xtime(a: int) -> int:
    a <<= 1
    return (a ^ 0x11B) if a & 0x100 else a


_MUL2 = [_xtime(a) for a in range(256)]
_MUL3 = [_MUL2[a] ^ a for a in range(256)]
_SBOX = list(AES_SBOX)

# ShiftRows for a state in FIPS 197 byte order (column-major: s[r + 4c])
_SHIFT = [(r + 4 * ((c + r) % 4)) for c in range(4) for r in range(4)]
_SHIFT = [_SHIFT[4 * c + r] for c in range(4) for r in range(4)]


class AES128:
    """AES-128: encrypt_block(plaintext) -> ciphertext (16 bytes)."""

    def __init__(self, key: bytes):
        self.round_keys = [list(k) for k in expand_key(bytes(key), AES_SBOX, ROUNDS)]

    def encrypt_block(self, plaintext: bytes) -> bytes:
        return self.encrypt_rounds(plaintext, ROUNDS)

    def encrypt_rounds(self, plaintext: bytes, upto: int) -> bytes:
        """State after round upto of the full 10-round AES-128 (partial-round testing, NISTIR 6483 Section 4).

        An intermediate round (upto < 10) includes MixColumns, as in the full cipher; upto = 10 gives the ciphertext.
        """
        if len(plaintext) != 16:
            raise ValueError("The block must contain 16 bytes.")
        if not 1 <= upto <= ROUNDS:
            raise ValueError(f"upto: 1..{ROUNDS}")
        rk = self.round_keys
        s = [b ^ k for b, k in zip(plaintext, rk[0])]
        for r in range(1, upto + 1):
            s = [_SBOX[s[i]] for i in _SHIFT]                       # SubBytes + ShiftRows
            if r != ROUNDS:                                          # MixColumns
                t = []
                for c in range(0, 16, 4):
                    a0, a1, a2, a3 = s[c], s[c + 1], s[c + 2], s[c + 3]
                    t += [_MUL2[a0] ^ _MUL3[a1] ^ a2 ^ a3,
                          a0 ^ _MUL2[a1] ^ _MUL3[a2] ^ a3,
                          a0 ^ a1 ^ _MUL2[a2] ^ _MUL3[a3],
                          _MUL3[a0] ^ a1 ^ a2 ^ _MUL2[a3]]
                s = t
            k = rk[r]
            s = [b ^ kk for b, kk in zip(s, k)]
        return bytes(s)
