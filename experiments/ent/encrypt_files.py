"""Encryption of the files from experiments/ent/files with the FSMv2 cipher for testing with the ENT program.

Run from the repository root:

    python experiments/ent/encrypt_files.py
    python experiments/ent/encrypt_files.py --key 2B7E151628AED2A6ABF7158809CF4F3C --iv 000102030405060708090A0B0C0D0E0F
    python experiments/ent/encrypt_files.py --modes ecb            ECB only
    python experiments/ent/encrypt_files.py --no-ent               encrypt only, do not run ENT

Only the ciphertext is saved (without the header, IV, HMAC and the extra padding block that
run_file.py adds), so the ENT statistics refer only to the cipher output.
Files whose length is a multiple of 16 bytes (for example 5120) are encrypted without padding; otherwise
PKCS#7 padding to a multiple of 16 is added.

For each source file <name>, the following files are created in files/encrypted:
    <name>_FSMv2_ecb.bin, <name>_FSMv2_cbc.bin          ciphertext C
    <name>_FSMv2_ecb_xor.bin, <name>_FSMv2_cbc_xor.bin  C xor P (as in Kodada et al.)
If ent.exe is found (in the experiments/ent folder), ENT is run on each file
and the report is saved to files/encrypted/ent_report.txt.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from fsm_cipher.cipher import FSMCipher  # noqa: E402

DEFAULT_KEY = "000102030405060708090A0B0C0D0E0F"      # default key
DEFAULT_IV = "0F0E0D0C0B0A09080706050403020100"       # default IV


def xor(a: bytes, b: bytes) -> bytes:
    return bytes(x ^ y for x, y in zip(a, b))


def pad(data: bytes) -> bytes:
    if len(data) % 16 == 0:
        return data
    n = 16 - len(data) % 16
    return data + bytes([n]) * n


def encrypt(data: bytes, mode: str, key: bytes, iv: bytes) -> bytes:
    c, out, prev = FSMCipher(key), bytearray(), iv
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        if mode == "cbc":
            prev = c.encrypt_block(xor(block, prev))
            out += prev
        else:
            out += c.encrypt_block(block)
    return bytes(out)


def run_ent(ent_exe: Path, path: Path) -> str:
    r = subprocess.run([str(ent_exe), str(path)], capture_output=True)
    return r.stdout.decode("cp1251", errors="replace") + r.stderr.decode("cp1251", errors="replace")


def parse_ent(text: str) -> dict:
    """Extracts the numbers from the standard ent.exe report."""
    import re

    def num(pattern):
        m = re.search(pattern, text)
        return float(m.group(1)) if m else None

    chi_pct = re.search(r"exceed this value (less than |more than )?([\d.]+) percent", text)
    pct = None
    if chi_pct:
        pct = f"{'< ' if chi_pct.group(1) and 'less' in chi_pct.group(1) else '> ' if chi_pct.group(1) else ''}{chi_pct.group(2)}"
    return {
        "entropy": num(r"Entropy = ([\d.]+)"),
        "chi2": num(r"samples is ([\d.]+)"),
        "chi2_pct": pct,
        "mean": num(r"data bytes is ([\d.]+)"),
        "pi": num(r"Pi is ([\d.]+)"),
        "pi_err": num(r"error ([\d.]+) percent"),
        "scc": num(r"coefficient is (-?[\d.]+)"),
    }


# (key, table title, value column title, format)
CRITERIA = [
    ("entropy", "Entropy Test", "Entropy, bits/byte (ideal 8)", lambda r: f"{r['entropy']:.6f}"),
    ("chi2", "Chi-Square Test", "Chi-square (percent)", lambda r: f"{r['chi2']:.2f} ({r['chi2_pct']}%)"),
    ("mean", "Arithmetic Mean", "Mean (ideal 127.5)", lambda r: f"{r['mean']:.4f}"),
    ("pi", "Monte Carlo Value for Pi", "Pi (error, %)", lambda r: f"{r['pi']:.9f} ({r['pi_err']:.2f}%)"),
    ("scc", "Serial Correlation Coefficient", "SCC (ideal 0)",
     lambda r: "undefined" if r["scc"] is None else f"{r['scc']:.6f}"),
]


def save_tables(results: dict, modes: list[str], out_dir: Path) -> None:
    """results[file][mode]['C' | 'CxP'] = dict from parse_ent."""
    files = list(results)
    order = [m for m in ("cbc", "ecb") if m in modes]

    md = []
    for _, title, col, fmt in CRITERIA:
        md.append(f"## {title}\n")
        for mode in order:
            md.append(f"**FSMv2, {mode.upper()}**\n")
            md.append(f"| File | Ptext: {col} | Ctext: {col} | C xor P: {col} |")
            md.append("|---|---|---|---|")
            for f in files:
                r = results[f][mode]
                md.append(f"| {f} | {fmt(results[f]['P'])} | {fmt(r['C'])} | {fmt(r['CxP'])} |")
            md.append("")
    (out_dir / "ent_tables.md").write_text("\n".join(md), encoding="utf-8")

    try:
        import openpyxl
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    except ImportError:
        print("openpyxl is not installed; the tables are saved only to ent_tables.md")
        return

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill("solid", fgColor="1F4E78")
    head_font = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin", color="A6A6A6")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for key, title, col, _ in CRITERIA:
        ws = wb.create_sheet(title[:31])
        ws["A1"] = title
        ws["A1"].font = Font(bold=True, size=14)
        row = 3
        for mode in order:
            ws.cell(row=row, column=1, value=f"FSMv2, {mode.upper()}").font = Font(bold=True)
            row += 1
            extra = key in ("chi2", "pi")
            headers = ["File", "Ptext", "Ctext", "C xor P"]
            if extra:
                sub = "percent" if key == "chi2" else "error, %"
                headers = ["File", "Ptext", f"Ptext, {sub}", "Ctext", f"Ctext, {sub}", "C xor P", f"C xor P, {sub}"]
            for j, h in enumerate(headers, 1):
                c = ws.cell(row=row, column=j, value=h)
                c.fill, c.font, c.alignment, c.border = head_fill, head_font, center, border
            row += 1
            for f in files:
                r = results[f][mode]
                P = results[f]["P"]
                if key == "chi2":
                    vals = [f] + [x for d in (P, r["C"], r["CxP"]) for x in (d["chi2"], d["chi2_pct"])]
                elif key == "pi":
                    vals = [f] + [x for d in (P, r["C"], r["CxP"]) for x in (d["pi"], d["pi_err"])]
                else:
                    vals = [f] + [("undefined" if d[key] is None else d[key]) for d in (P, r["C"], r["CxP"])]
                for j, v in enumerate(vals, 1):
                    c = ws.cell(row=row, column=j, value=v)
                    c.border, c.alignment = border, center
                row += 1
            row += 1
        ws.column_dimensions["A"].width = 12
        for letter in "BCDEFG":
            ws.column_dimensions[letter].width = 18
    wb.save(out_dir / "ent_tables.xlsx")


def main() -> None:
    ap = argparse.ArgumentParser(description="Encryption of files with FSMv2 for the ENT test")
    ap.add_argument("--src", type=Path, default=HERE / "files", help="folder with the source files")
    ap.add_argument("--out", type=Path, default=None, help="output folder (default <src>/encrypted)")
    ap.add_argument("--key", default=DEFAULT_KEY, help="key, 32 hex characters")
    ap.add_argument("--iv", default=DEFAULT_IV, help="IV for CBC, 32 hex characters")
    ap.add_argument("--modes", nargs="+", choices=["ecb", "cbc"], default=["ecb", "cbc"])
    ap.add_argument("--ext", nargs="+", default=[".txt"], help="file extensions to process, default .txt")
    ap.add_argument("--no-ent", action="store_true", help="do not run ent.exe")
    args = ap.parse_args()

    key, iv = bytes.fromhex(args.key), bytes.fromhex(args.iv)
    if len(key) != 16 or len(iv) != 16:
        sys.exit("The key and the IV must be 16 bytes each (32 hex characters).")
    out_dir = args.out or args.src / "encrypted"
    out_dir.mkdir(parents=True, exist_ok=True)

    sources = sorted(p for p in args.src.iterdir() if p.is_file() and p.suffix.lower() in args.ext)
    if not sources:
        sys.exit(f"No files with extension {args.ext} in folder {args.src}.")

    ent_exe = HERE / "ent.exe"
    use_ent = not args.no_ent and ent_exe.exists()
    report = [f"Key K = {key.hex().upper()}, IV = {iv.hex().upper()}", ""]
    results: dict = {}

    for src in sources:
        results[src.stem] = {"P": parse_ent(run_ent(ent_exe, src))} if use_ent else {}
        plain = src.read_bytes()
        p = pad(plain)
        note = "" if p is plain else f" (PKCS#7-padded to {len(p)})"
        print(f"{src.name}: {len(plain)} bytes{note}")
        targets = [("source file", src)]
        for mode in args.modes:
            c = encrypt(p, mode, key, iv)
            c_path = out_dir / f"{src.stem}_FSMv2_{mode}.bin"
            x_path = out_dir / f"{src.stem}_FSMv2_{mode}_xor.bin"
            c_path.write_bytes(c)
            x_path.write_bytes(xor(c, p))
            print(f"  {mode.upper()}: {c_path.name}, {x_path.name}")
            targets += [(f"FSMv2 {mode.upper()}, C", c_path), (f"FSMv2 {mode.upper()}, C xor P", x_path)]
            if use_ent:
                results[src.stem][mode] = {
                    "C": parse_ent(run_ent(ent_exe, c_path)),
                    "CxP": parse_ent(run_ent(ent_exe, x_path)),
                }
        if use_ent:
            for label, path in targets:
                report += ["=" * 70, f"{src.name} — {label}: {path.name}", "=" * 70, run_ent(ent_exe, path)]

    if use_ent:
        rp = out_dir / "ent_report.txt"
        rp.write_text("\n".join(report), encoding="utf-8")
        print(f"\nENT report: {rp}")
        save_tables(results, args.modes, out_dir)
        print(f"Tables: {out_dir / 'ent_tables.xlsx'}, {out_dir / 'ent_tables.md'}")
    elif not args.no_ent:
        print(f"\nent.exe not found in {HERE}; ENT was not run.")
    print(f"Encrypted files: {out_dir}")


if __name__ == "__main__":
    main()
