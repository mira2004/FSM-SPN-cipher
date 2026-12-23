"""Encryption of files of any format with the FSM block cipher.

A file is treated as a sequence of bytes, so its format
(text, image, archive, PDF, etc.) does not matter.

Scheme:
  * block cipher mode:
      CBC: cipher block chaining with a random initialization vector IV (default);
      ECB: independent encryption of each block, without an IV (identical plaintext blocks
            give identical ciphertext blocks; a mode for demonstration);
  * PKCS#7 padding of the last block;
  * HMAC-SHA256 integrity check in the encrypt-then-MAC scheme
    (detects a wrong key, corruption or substitution of the file);
  * the key is given either as a 128-bit value or as a password (PBKDF2-HMAC-SHA256).

Format of the encrypted file:
  MAGIC (4) | VERSION (1) | MODE (1) | KDF (1) | [SALT (16), ITER (4) — only for KDF = 1]
  | [IV (16) — only for MODE = CBC] | C_1 ... C_n | TAG (32)
TAG = HMAC-SHA256(K_mac, everything before TAG), K_mac = HMAC-SHA256(K, "FSMF-mac").
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
from pathlib import Path
from typing import BinaryIO, Callable

from .cipher import FSMCipher

MAGIC = b"FSMF"
VERSION = 5
KDF_RAW = 0
KDF_PBKDF2 = 1
MODES = {"cbc": 0, "ecb": 1}
MODE_NAMES = {v: k for k, v in MODES.items()}
BLOCK = 16
SALT_LEN = 16
TAG_LEN = 32
PBKDF2_ITERATIONS = 200_000
CHUNK = 64 * 1024  # a multiple of BLOCK

Progress = Callable[[int, int], None]  # (bytes processed, total bytes)


class FileFormatError(ValueError):
    """The file is not a valid ciphertext of the FSM cipher."""


class AuthenticationError(ValueError):
    """The authentication code does not match: wrong key/password or the file is corrupted."""


# ----------------------------------------------------------------------
def derive_key(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """128-bit key from a password (PBKDF2-HMAC-SHA256)."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=BLOCK)


def _mac_key(key: bytes) -> bytes:
    return hmac.new(key, b"FSMF-mac", hashlib.sha256).digest()


def _xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def pad(data: bytes) -> bytes:
    n = BLOCK - len(data) % BLOCK
    return data + bytes([n]) * n


def unpad(data: bytes) -> bytes:
    if not data or len(data) % BLOCK:
        raise FileFormatError("Invalid data length.")
    n = data[-1]
    if not 1 <= n <= BLOCK or data[-n:] != bytes([n]) * n:
        raise FileFormatError("Invalid PKCS#7 padding.")
    return data[:-n]


def _resolve_key(key: bytes | None, password: str | None) -> None:
    if (key is None) == (password is None):
        raise ValueError("Exactly one of key or password must be given.")
    if key is not None and len(key) != BLOCK:
        raise ValueError("The key must contain 16 bytes.")


# ----------------------------------------------------------------------
# Processing of a sequence of whole blocks; prev is the last ciphertext block (CBC)
def encrypt_blocks(cipher: FSMCipher, mode: str, data: bytes, prev: bytes) -> tuple[bytearray, bytes]:
    out = bytearray()
    for i in range(0, len(data), BLOCK):
        p = data[i:i + BLOCK]
        if mode == "cbc":
            prev = cipher.encrypt_block(_xor(p, prev))
            out += prev
        else:
            out += cipher.encrypt_block(p)
    return out, prev


def decrypt_blocks(cipher: FSMCipher, mode: str, data: bytes, prev: bytes) -> tuple[bytearray, bytes]:
    out = bytearray()
    for i in range(0, len(data), BLOCK):
        c = data[i:i + BLOCK]
        if mode == "cbc":
            out += _xor(cipher.decrypt_block(c), prev)
            prev = c
        else:
            out += cipher.decrypt_block(c)
    return out, prev


# ----------------------------------------------------------------------
def encrypt_stream(src: BinaryIO, dst: BinaryIO, *, key: bytes | None = None, password: str | None = None,
                   mode: str = "cbc", total: int = 0, progress: Progress | None = None) -> None:
    _resolve_key(key, password)
    if mode not in MODES:
        raise ValueError(f"Unknown mode: {mode}. Allowed: {', '.join(MODES)}.")
    header = MAGIC + bytes([VERSION, MODES[mode]])
    if password is not None:
        salt = os.urandom(SALT_LEN)
        key = derive_key(password, salt)
        header += bytes([KDF_PBKDF2]) + salt + struct.pack(">I", PBKDF2_ITERATIONS)
    else:
        header += bytes([KDF_RAW])

    cipher = FSMCipher(key)
    mac = hmac.new(_mac_key(key), digestmod=hashlib.sha256)
    iv = os.urandom(BLOCK) if mode == "cbc" else b""
    for part in (header, iv):
        dst.write(part)
        mac.update(part)

    prev, done, buf = iv, 0, b""
    while True:
        chunk = src.read(CHUNK)
        last = not chunk
        buf += chunk
        if last:
            buf = pad(buf)
        n = len(buf) if last else len(buf) - len(buf) % BLOCK
        out, prev = encrypt_blocks(cipher, mode, buf[:n], prev)
        buf = buf[n:]
        dst.write(out)
        mac.update(out)
        done += len(chunk)
        if progress and (chunk or not done):
            progress(done, total)
        if last:
            break
    dst.write(mac.digest())


def _read_header(src: BinaryIO, key: bytes | None, password: str | None) -> tuple[bytes, str, bytes]:
    """Parsing of the header: (header bytes for the MAC, mode, key)."""
    header = src.read(len(MAGIC) + 1)
    if len(header) < len(MAGIC) + 1 or header[:4] != MAGIC:
        raise FileFormatError("The file is not a ciphertext of the FSM cipher (no FSMF signature).")
    version = header[4]
    if version != VERSION:
        raise FileFormatError(f"Unsupported format version: {version}.")
    b = src.read(1)
    header += b
    if not b or b[0] not in MODE_NAMES:
        raise FileFormatError("Unknown cipher mode in the header.")
    mode = MODE_NAMES[b[0]]

    b = src.read(1)
    header += b
    kdf = b[0] if b else -1
    if kdf == KDF_PBKDF2:
        extra = src.read(SALT_LEN + 4)
        if len(extra) < SALT_LEN + 4:
            raise FileFormatError("The file header is truncated.")
        header += extra
        if password is None:
            raise ValueError("The file is encrypted with a password: specify the password.")
        salt, (iters,) = extra[:SALT_LEN], struct.unpack(">I", extra[SALT_LEN:])
        key = derive_key(password, salt, iters)
    elif kdf == KDF_RAW:
        if key is None:
            raise ValueError("The file is encrypted with a key: specify the key.")
    else:
        raise FileFormatError(f"Unknown key derivation method: {kdf}.")
    return header, mode, key


def decrypt_stream(src: BinaryIO, dst: BinaryIO, *, key: bytes | None = None, password: str | None = None,
                   total: int = 0, progress: Progress | None = None) -> str:
    """Decryption; the mode (CBC/ECB) is read from the header and returned.

    The stream src must support seek: the MAC is verified before decryption.
    """
    del total  # progress is computed from the ciphertext length
    _resolve_key(key, password)
    header, mode, key = _read_header(src, key, password)

    iv = src.read(BLOCK) if mode == "cbc" else b""
    body_start = src.tell()
    src.seek(0, os.SEEK_END)
    body_len = src.tell() - body_start - TAG_LEN
    if (mode == "cbc" and len(iv) < BLOCK) or body_len <= 0 or body_len % BLOCK:
        raise FileFormatError("Invalid ciphertext length.")

    # 1) verification of the authentication code
    mac = hmac.new(_mac_key(key), header + iv, hashlib.sha256)
    src.seek(body_start)
    left = body_len
    while left:
        chunk = src.read(min(CHUNK, left))
        mac.update(chunk)
        left -= len(chunk)
    if not hmac.compare_digest(mac.digest(), src.read(TAG_LEN)):
        raise AuthenticationError("Wrong key/password or the file is corrupted.")

    # 2) decryption
    cipher = FSMCipher(key)
    src.seek(body_start)
    prev, left, done = iv, body_len, 0
    while left:
        chunk = src.read(min(CHUNK, left))
        left -= len(chunk)
        out, prev = decrypt_blocks(cipher, mode, chunk, prev)
        if not left:
            out = out[:-BLOCK] + unpad(bytes(out[-BLOCK:]))
        dst.write(out)
        done += len(chunk)
        if progress:
            progress(done, body_len)
    return mode


# ----------------------------------------------------------------------
def _process(func, src_path: str | Path, dst_path: str | Path, **kw):
    src_path, dst_path = Path(src_path), Path(dst_path)
    if src_path.resolve() == dst_path.resolve():
        raise ValueError("The input and output files must be different.")
    tmp = dst_path.with_name(dst_path.name + ".part")
    try:
        with open(src_path, "rb") as fi, open(tmp, "wb") as fo:
            result = func(fi, fo, total=src_path.stat().st_size, **kw)
        os.replace(tmp, dst_path)
        return result
    finally:
        if tmp.exists():
            tmp.unlink()


def encrypt_file(src: str | Path, dst: str | Path, *, key: bytes | None = None, password: str | None = None,
                 mode: str = "cbc", progress: Progress | None = None) -> None:
    """Encrypt a file of any format in mode mode ("cbc" or "ecb")."""
    _process(encrypt_stream, src, dst, key=key, password=password, mode=mode, progress=progress)


def decrypt_file(src: str | Path, dst: str | Path, *, key: bytes | None = None, password: str | None = None,
                 progress: Progress | None = None) -> str:
    """Decrypt a file created by encrypt_file; returns the mode from the header.

    The output file is created only if the verification succeeds.
    """
    return _process(decrypt_stream, src, dst, key=key, password=password, progress=progress)
