"""Encryption of files of any format with the FSM cipher (CBC/ECB + PKCS#7 + HMAC-SHA256).

Examples:
  python run_file.py encrypt photo.jpg                          # -> photo.jpg.fsm, default key, CBC
  python run_file.py encrypt photo.jpg --cipher-mode ecb        # ECB mode
  python run_file.py encrypt report.pdf --key 2B7E151628AED2A6ABF7158809CF4F3C
  python run_file.py encrypt archive.zip --password            # the password is prompted for
  python run_file.py decrypt photo.jpg.fsm                      # -> photo.jpg (the mode is read from the file)
  python run_file.py decrypt photo.jpg.fsm -o copy.jpg
"""

from __future__ import annotations

import argparse
import getpass
import sys
import time
from pathlib import Path

from fsm_cipher.file_mode import MODES, AuthenticationError, FileFormatError, decrypt_file, encrypt_file

DEFAULT_KEY = "000102030405060708090a0b0c0d0e0f"
EXT = ".fsm"


def _key(value: str) -> bytes:
    s = value.strip()
    if s.lower().startswith("0x"):
        s = s[2:]
    try:
        b = bytes.fromhex(s)
    except ValueError:
        sys.exit("--key: a hexadecimal string is expected.")
    if len(b) != 16:
        sys.exit("--key: 16 bytes (32 hexadecimal characters) are expected.")
    return b


def _default_output(mode: str, src: Path) -> Path:
    if mode == "encrypt":
        return src.with_name(src.name + EXT)
    if src.suffix == EXT:
        return src.with_suffix("")
    return src.with_name(src.name + ".dec")


def _progress(done: int, total: int) -> None:
    pct = 100 * done // total if total else 100
    print(f"\r  {pct:3d}%  {done:,} / {total:,} bytes", end="", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None, prog: str | None = None) -> None:
    p = argparse.ArgumentParser(prog=prog, description="Encryption of files of any format with the FSM cipher.")
    p.add_argument("mode", choices=["encrypt", "decrypt"])
    p.add_argument("input", help="input file")
    p.add_argument("-o", "--output", help="output file (default: <input>.fsm / without .fsm)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--key", help=f"128-bit key, 32 hex characters (default {DEFAULT_KEY})")
    g.add_argument("--password", nargs="?", const="", default=None,
                   help="use a password instead of a key; without a value, the password is prompted for")
    p.add_argument("--cipher-mode", choices=list(MODES), default="cbc",
                   help="block cipher mode for encrypt (default cbc); for decrypt, it is read from the file")
    p.add_argument("-f", "--force", action="store_true", help="overwrite an existing output file")
    a = p.parse_args(argv)

    src = Path(a.input)
    if not src.is_file():
        sys.exit(f"File not found: {src}")
    dst = Path(a.output) if a.output else _default_output(a.mode, src)
    if dst.exists() and not a.force:
        sys.exit(f"Output file already exists: {dst} (use -f to overwrite)")

    kw: dict = {}
    if a.password is not None:
        pw = a.password or getpass.getpass("Password: ")
        if not a.password and a.mode == "encrypt" and pw != getpass.getpass("Repeat password: "):
            sys.exit("The passwords do not match.")
        if not pw:
            sys.exit("An empty password is not allowed.")
        kw["password"] = pw
    else:
        kw["key"] = _key(a.key or DEFAULT_KEY)

    t0 = time.perf_counter()
    try:
        if a.mode == "encrypt":
            encrypt_file(src, dst, mode=a.cipher_mode, progress=_progress, **kw)
            cipher_mode = a.cipher_mode
        else:
            cipher_mode = decrypt_file(src, dst, progress=_progress, **kw)
    except (AuthenticationError, FileFormatError, ValueError) as e:
        print(file=sys.stderr)
        sys.exit(f"Error: {e}")
    dt = time.perf_counter() - t0
    print(file=sys.stderr)
    action = "Encrypted" if a.mode == "encrypt" else "Decrypted"
    print(f"{action} ({cipher_mode.upper()}): {src} ({src.stat().st_size:,} bytes) -> {dst} ({dst.stat().st_size:,} bytes), {dt:.2f} s")


if __name__ == "__main__":
    main()
