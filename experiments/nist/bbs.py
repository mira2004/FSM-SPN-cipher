"""Blum-Blum-Shub generator.

The moduli p, q are 512-bit Blum primes (p ≡ q ≡ 3 mod 4).
"""

import math
import secrets
from typing import Optional


# 512-bit Blum primes (p % 4 == 3, q % 4 == 3)
# Generated locally for deterministic, repeatable results.
DEFAULT_P = int(
    "123329078005593773241135143326473113668700383668910562970403116540738487421303"
    "98386729995548760080968199307938901757965024388828476660998427834883345477443"
)
DEFAULT_Q = int(
    "735497146178725404413027444680174349833188975905038342540279514877729494789885"
    "1883648709647286839344410039662072957037781178078887341445337548338398381471"
)


class BBS:
    """
    Blum-Blum-Shub PRNG.

    x_{i+1} = x_i^2 mod N, output bit = LSB(x_{i+1})
    """

    def __init__(self, seed: int, p: int = DEFAULT_P, q: int = DEFAULT_Q) -> None:
        if p == q:
            raise ValueError("p and q must be distinct.")
        if p % 4 != 3 or q % 4 != 3:
            raise ValueError("p and q must be Blum primes (p % 4 == 3, q % 4 == 3).")

        self.n = p * q
        seed = seed % self.n

        # Avoid trivial / degenerate seeds that collapse to a 1-cycle (e.g. seed==1 => state==1 forever).
        if seed in {0, 1, self.n - 1}:
            seed = 2

        while True:
            if math.gcd(seed, self.n) == 1:
                state = pow(seed, 2, self.n)
                if state not in {0, 1}:
                    self.state = state
                    break

            seed += 1
            if seed >= self.n:
                seed = 2

    @staticmethod
    def seed_from_bytes(seed_bytes: bytes) -> int:
        if not seed_bytes:
            raise ValueError("Seed bytes must be non-empty.")
        return int.from_bytes(seed_bytes, "big")

    def next_bit(self) -> int:
        self.state = pow(self.state, 2, self.n)
        return self.state & 1

    def next_bits(self, count: int) -> int:
        if count <= 0:
            raise ValueError("count must be positive.")
        value = 0
        for _ in range(count):
            value = (value << 1) | self.next_bit()
        return value

    def next_bytes(self, length: int) -> bytes:
        if length < 0:
            raise ValueError("length must be non-negative.")
        return bytes(self.next_bits(8) for _ in range(length))

    def randbelow(self, bound: int) -> int:
        if bound <= 0:
            raise ValueError("bound must be positive.")
        bits = bound.bit_length()
        while True:
            value = self.next_bits(bits)
            if value < bound:
                return value

    @staticmethod
    def generate_key(length_bytes: int = 16, seed: Optional[int] = None) -> bytes:
        """
        Generate a random key using BBS. If seed is None, uses a strong OS seed.
        """
        if seed is None:
            seed = int.from_bytes(secrets.token_bytes(32), "big")
        bbs = BBS(seed)
        return bbs.next_bytes(length_bytes)
