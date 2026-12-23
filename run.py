"""Running the cipher: encryption / decryption of a single 128-bit block.

Examples:
  python run.py                                    # encryption + decryption with the default key and block
  python run.py --mode encrypt --plain 00112233445566778899aabbccddeeff
  python run.py --mode decrypt --cipher E28C68C291985D30368972139460DBC7
  python run.py --trace                            # step-by-step output of all stages
  python run.py --trace --matrix --out trace.txt   # with 4x4 matrices, saved to a file
"""

from __future__ import annotations

import argparse
import sys

from fsm_cipher.cipher import KEY_EXPANSION, FSMCipher, Step
from fsm_cipher.automata import MU_SHIFTS
from fsm_cipher.matrix import format_matrix, to_matrix


def _hex16(label: str, value: str) -> bytes:
    s = value.strip()
    if s.lower().startswith("0x"):
        s = s[2:]
    try:
        b = bytes.fromhex(s)
    except ValueError:
        sys.exit(f"{label}: a hexadecimal string is expected.")
    if len(b) != 16:
        sys.exit(f"{label}: 16 bytes (32 hexadecimal characters) are expected.")
    return b


def _render_steps(title: str, steps: list[Step], show_matrix: bool) -> list[str]:
    lines = [f"\n=== {title} ==="]
    current = None
    for s in steps:
        if s.round != current:
            current = s.round
            lines.append(f"\n--- Round {s.round} ---" if s.round else "\n--- Round 0 (initial key addition) ---")
        lines.append(f"[{s.stage}] {s.output.hex().upper()}")
        for k, v in s.params.items():
            lines.append(f"    {k}: {v}")
        if show_matrix:
            lines.append(format_matrix(to_matrix(s.output)))
    return lines


def main(argv: list[str] | None = None, prog: str | None = None) -> None:
    p = argparse.ArgumentParser(prog=prog, description="FSM cipher based on the automata A_sigma, A_mu, A_rho (8 rounds).")
    p.add_argument("--mode", choices=["encrypt", "decrypt", "both"], default="both")
    p.add_argument("--key", default="000102030405060708090a0b0c0d0e0f", help="master key, 32 hex characters")
    p.add_argument("--plain", default="00112233445566778899aabbccddeeff", help="plaintext, 32 hex characters")
    p.add_argument("--cipher", default=None, help="ciphertext, 32 hex characters (for --mode decrypt)")
    p.add_argument("--trace", action="store_true", help="print the output of every stage")
    p.add_argument("--matrix", action="store_true", help="with --trace, show the 4x4 data matrix")
    p.add_argument("--out", default=None, help="save the output to a file")
    a = p.parse_args(argv)

    key = _hex16("--key", a.key)
    c = FSMCipher(key)
    lines = [
        f"Key K             : {key.hex().upper()}",
        f"Number of rounds R: {c.rounds}",
        f"Key expansion     : AES-128, SubWord table: S_0 of A_sigma",
        f"A_mu group offsets: {MU_SHIFTS}",
    ]
    if a.trace:
        lines.append(f"\n=== {KEY_EXPANSION} ===")
        for r, k in enumerate(c.round_keys):
            lines.append(f"k_{r} = {k.hex().upper()}")

    if a.mode in ("encrypt", "both"):
        pt = _hex16("--plain", a.plain)
        steps: list[Step] = []
        ct = c.encrypt_block(pt, steps)
        lines.append(f"\nPlaintext X       : {pt.hex().upper()}")
        lines.append(f"Ciphertext Y      : {ct.hex().upper()}")
        if a.trace:
            lines += _render_steps("Encryption", steps, a.matrix)
    else:
        ct = None

    if a.mode in ("decrypt", "both"):
        if a.mode == "decrypt" or a.cipher:
            if not a.cipher:
                sys.exit("--cipher is required with --mode decrypt.")
            ct = _hex16("--cipher", a.cipher)
        steps = []
        rec = c.decrypt_block(ct, steps)
        lines.append(f"\nInput of D_K      : {ct.hex().upper()}")
        lines.append(f"Decrypted         : {rec.hex().upper()}")
        if a.mode == "both":
            lines.append(f"Matches X         : {'yes' if rec == _hex16('--plain', a.plain) else 'NO'}")
        if a.trace:
            lines += _render_steps("Decryption", steps, a.matrix)

    text = "\n".join(lines)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
