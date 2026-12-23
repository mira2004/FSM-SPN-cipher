"""Nine categories of test data for the statistical testing of a block cipher.

Methodology: J. Soto, L. Bassham. Randomness Testing of the Advanced Encryption Standard Finalist
Candidates (NISTIR 6483, 2000).

For the sequence with number idx, each category produces the analysed byte stream
of about 2^20 bits. The cipher is passed as a factory make_cipher(key) -> object with the method
encrypt_block(plaintext: bytes) -> bytes, so the same data are encrypted by FSM and AES.

Bit numbering within a 128-bit block: bit_order="msb" means that bit i corresponds to the mask 2^(127-i)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .bbs import BBS

BLOCK = 16
RANDOM_BLOCKS = 8192            # Random Plaintext / Random 128-Bit Keys: 8192 x 128 = 2^20 bits (NISTIR 6390, Table 2)
CORRELATION_BLOCKS = 8192       # Plaintext/Ciphertext Correlation
CBC_BLOCKS = 8192               # CBC Mode
AVALANCHE_BASE_VECTORS = 64     # 64 base vectors x 128 bits = 8192 derived blocks


class BlockCipher(Protocol):
    def encrypt_block(self, plaintext: bytes) -> bytes: ...


CipherFactory = Callable[[bytes], BlockCipher]


@dataclass(frozen=True)
class Category:
    key: str
    title: str          # title according to NISTIR 6483
    sequences: int      # sample size according to the protocol
    description: str


CATEGORIES: dict[str, Category] = {c.key: c for c in [
    Category("key-avalanche", "128-Bit Key Avalanche", 384,
             "P = 0^128; for 64 random keys K and each i: E_K(P) xor E_{K xor e_i}(P)."),
    Category("plaintext-avalanche", "Plaintext Avalanche", 384,
             "K = 0^128; for 64 random plaintexts P and each i: E_K(P) xor E_K(P xor e_i)."),
    Category("pt-ct-correlation", "Plaintext/Ciphertext Correlation",
             128, "A common set of 8192 random blocks P; a separate key for each sequence; stream P xor E_K(P)."),
    Category("cbc-zero", "CBC Mode", 300,
             "P = 0^128 x 8192, IV = 0^128, a separate random key for each sequence."),
    Category("random-bbs", "Random Plaintext/Random 128-Bit Keys", 128,
             "8192 random blocks P and a random key for each sequence, ECB."),
    Category("low-density", "Low Density Plaintext", 128,
             "8257 blocks of weight 0, 1, 2 (1 + 128 + 8128) under a random key, ECB."),
    Category("high-density", "High Density Plaintext", 128,
             "8257 blocks with 0, 1, 2 zeros under a random key, ECB."),
    Category("low-density-keys", "Low Density 128-Bit Keys", 128,
             "A random block P is encrypted under 8257 keys of weight 0, 1, 2."),
    Category("high-density-keys", "High Density 128-Bit Keys", 128,
             "A random block P is encrypted under 8257 keys with 0, 1, 2 zeros."),
]}


# --------------------------------------------------------------------------
# Generators
def bit_mask(pos: int, bit_order: str = "msb") -> int:
    if not 0 <= pos < 128:
        raise ValueError("bit position must be in [0,127]")
    if bit_order == "msb":
        return 1 << (127 - pos)
    if bit_order == "lsb":
        return 1 << pos
    raise ValueError("bit_order must be one of: msb, lsb")


def low_density_blocks(bit_order: str = "msb") -> list[bytes]:
    blocks = [0] + [bit_mask(i, bit_order) for i in range(128)]
    for i in range(128):
        mi = bit_mask(i, bit_order)
        for j in range(i + 1, 128):
            blocks.append(mi | bit_mask(j, bit_order))
    assert len(blocks) == 8257
    return [v.to_bytes(16, "big") for v in blocks]


def high_density_blocks(bit_order: str = "msb") -> list[bytes]:
    full = (1 << 128) - 1
    blocks = [full] + [full ^ bit_mask(i, bit_order) for i in range(128)]
    for i in range(128):
        mi = bit_mask(i, bit_order)
        for j in range(i + 1, 128):
            blocks.append(full ^ mi ^ bit_mask(j, bit_order))
    assert len(blocks) == 8257
    return [v.to_bytes(16, "big") for v in blocks]


def derive_sequence_seed(base_seed: int, seq_index: int) -> int:
    mask64 = (1 << 64) - 1
    x = base_seed & mask64
    x ^= 0x9E3779B97F4A7C15
    x ^= ((seq_index + 1) * 0xBF58476D1CE4E5B9) & mask64
    return x or 1


def random_blocks_for_sequence(base_seed: int, seq_index: int, count: int) -> list[bytes]:
    bbs = BBS(derive_sequence_seed(base_seed, seq_index))
    return [bbs.next_bytes(16) for _ in range(count)]


def generate_keys(count: int, seed: int) -> list[bytes]:
    bbs = BBS(seed)
    return [bbs.next_bytes(16) for _ in range(count)]


def xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def flip_bit(block: bytes, i: int, bit_order: str = "msb") -> bytes:
    return (int.from_bytes(block, "big") ^ bit_mask(i, bit_order)).to_bytes(16, "big")


# --------------------------------------------------------------------------
@dataclass
class Context:
    """Data common to all sequences of a category (depend only on the seed)."""
    category: str
    seed: int
    sequences: int
    bit_order: str = "msb"
    keys: list[bytes] = field(default_factory=list)           # key (or block P) of sequence idx
    blocks: list[bytes] = field(default_factory=list)         # common set of blocks P or keys
    key_groups: list[list[bytes]] = field(default_factory=list)  # base keys for key-avalanche


def bits_per_sequence(category: str) -> int:
    """Length of the analysed sequence, bits (NISTIR 6390, Table 2)."""
    if category in ("key-avalanche", "plaintext-avalanche"):
        return AVALANCHE_BASE_VECTORS * 128 * 128
    if category == "pt-ct-correlation":
        return CORRELATION_BLOCKS * 128
    if category == "cbc-zero":
        return CBC_BLOCKS * 128
    if category == "random-bbs":
        return RANDOM_BLOCKS * 128
    return 8257 * 128          # low/high density plaintext/keys


def prepare(category: str, seed: int, sequences: int, bit_order: str = "msb") -> Context:
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category: {category}")
    ctx = Context(category, seed, sequences, bit_order)
    if category == "key-avalanche":
        base = generate_keys(sequences * AVALANCHE_BASE_VECTORS, seed)
        ctx.key_groups = [base[i:i + AVALANCHE_BASE_VECTORS] for i in range(0, len(base), AVALANCHE_BASE_VECTORS)]
    elif category != "plaintext-avalanche":
        ctx.keys = generate_keys(sequences, seed)
    if category in ("low-density", "low-density-keys"):
        ctx.blocks = low_density_blocks(bit_order)
    elif category in ("high-density", "high-density-keys"):
        ctx.blocks = high_density_blocks(bit_order)
    elif category == "pt-ct-correlation":
        ctx.blocks = random_blocks_for_sequence(seed, 0, CORRELATION_BLOCKS)
    return ctx


def _ecb(cipher: BlockCipher, blocks: list[bytes]) -> bytes:
    return b"".join(cipher.encrypt_block(b) for b in blocks)


class _KeyCache:
    """Cache of cipher objects for a fixed set of keys (categories *-density-keys).

    The cache key is the cipher factory itself AND the content of the key set (SHA-256), so Low Density Keys and
    High Density Keys run in one process with one factory do not replace each other's keys.
    Only the last set is stored for each factory (about 8,257 cipher objects).
    """

    def __init__(self) -> None:
        self._store: dict[CipherFactory, tuple[str, list[BlockCipher]]] = {}

    def get(self, factory: CipherFactory, keys: list[bytes]) -> list[BlockCipher]:
        digest = hashlib.sha256(b"".join(keys)).hexdigest()
        hit = self._store.get(factory)
        if hit is None or hit[0] != digest:
            hit = (digest, [factory(key) for key in keys])
            self._store[factory] = hit
        return hit[1]


_KEY_CACHE = _KeyCache()


def build_stream(ctx: Context, idx: int, make_cipher: CipherFactory) -> bytes:
    """The analysed stream of sequence idx for the given cipher."""
    c = ctx.category
    bo = ctx.bit_order
    if c == "plaintext-avalanche":
        cipher = make_cipher(bytes(16))
        out = bytearray()
        for p in random_blocks_for_sequence(ctx.seed, idx, AVALANCHE_BASE_VECTORS):
            base = cipher.encrypt_block(p)
            for i in range(128):
                out += xor(base, cipher.encrypt_block(flip_bit(p, i, bo)))
        return bytes(out)
    if c == "key-avalanche":
        p = bytes(16)
        out = bytearray()
        for k in ctx.key_groups[idx]:
            base = make_cipher(k).encrypt_block(p)
            for i in range(128):
                out += xor(base, make_cipher(flip_bit(k, i, bo)).encrypt_block(p))
        return bytes(out)
    if c in ("low-density-keys", "high-density-keys"):
        p = ctx.keys[idx]
        return b"".join(ci.encrypt_block(p) for ci in _KEY_CACHE.get(make_cipher, ctx.blocks))

    cipher = make_cipher(ctx.keys[idx])
    if c == "random-bbs":
        return _ecb(cipher, random_blocks_for_sequence(ctx.seed, idx, RANDOM_BLOCKS))
    if c in ("low-density", "high-density"):
        return _ecb(cipher, ctx.blocks)
    if c == "pt-ct-correlation":
        return xor(b"".join(ctx.blocks), _ecb(cipher, ctx.blocks))
    if c == "cbc-zero":
        out = bytearray()
        prev = bytes(16)
        zero = bytes(16)
        for _ in range(CBC_BLOCKS):
            prev = cipher.encrypt_block(xor(zero, prev))
            out += prev
        return bytes(out)
    raise ValueError(c)
