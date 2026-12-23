"""Differential properties of the permutation automaton A_sigma: step-by-step computation.

Run from the repository root (only Python is required):

    python -m experiments.ddt.ddt_sigma                    example for n = C1, dx = 39 and all summary results
    python -m experiments.ddt.ddt_sigma --n CC --dx A8     the same computation for other n and dx (hexadecimal values)
    python -m experiments.ddt.ddt_sigma --all              additionally save all 256 DDTs (one sheet per n)
                                           to the separate file experiments/ddt/results/ddt_all_n.xlsx (about a minute, large file)

What the program does:
  step 1 shows the operation of the automaton on one byte (two transitions: nibbles n_H and n_L);
  step 2 builds one row of the difference distribution table (DDT) for the given n and dx;
  step 3 builds the full DDT for the given n and finds the differential uniformity;
  step 4 repeats step 3 for all 256 values of n and for the 16 base substitutions;
  step 5 computes the probability averaged over n;
  step 6 takes into account that n also passes through the automaton: n_{t+1} = F_{n_t}(y_t xor k_t).
          It checks that the control values always diverge after a difference appears,
          computes the exact distribution of the difference of the next n and the probability that the trajectories merge again.
          Step 6 requires numpy (already used in the SAC and BIC experiments);
          without it, steps 1-5 are performed and step 6 is skipped.
  check: the DDT of the AES S-box is computed in the same way (known answer: 4).

The results are saved to the Excel file experiments/ddt/results/ddt_sigma_n_<n>.xlsx (several sheets).
The Excel file is written with the standard Python library; numpy is needed only for step 6.
"""
import argparse
import zipfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from fsm_cipher import automata as fa

OUT = Path(__file__).resolve().parent / "results"


# --- Writing an Excel file (.xlsx) without third-party libraries ----------------------------------------------
# Cell styles: 0 normal, 1 header (bold, grey fill), 2 highlighted maximum (yellow fill),
# 3 number with 6 decimal places, 4 the same with highlighting.
_STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="0.000000"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFD9D9D9"/><bgColor indexed="64"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFFF00"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="164" fontId="1" fillId="3" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _col(i):
    name = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        name = chr(65 + r) + name
    return name


def _sheet_xml(rows, widths):
    """rows: list of rows; a cell is a value or a pair (value, style number)."""
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<sheetViews><sheetView workbookViewId="0"><pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/>'
           '</sheetView></sheetViews>']
    if widths:
        out.append("<cols>" + "".join('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, w)
                                       for i, w in enumerate(widths)) + "</cols>")
    out.append("<sheetData>")
    for r, row in enumerate(rows, start=1):
        out.append('<row r="%d">' % r)
        for c, cell in enumerate(row):
            val, st = cell if isinstance(cell, tuple) else (cell, 0)
            ref = "%s%d" % (_col(c), r)
            if val is None or val == "":
                if st:
                    out.append('<c r="%s" s="%d"/>' % (ref, st))
            elif isinstance(val, (int, float)) or hasattr(val, "dtype"):
                v = float(val) if isinstance(val, float) or getattr(val, "dtype", None) is not None and "float" in str(val.dtype) else int(val)
                out.append('<c r="%s" s="%d"><v>%s</v></c>' % (ref, st, repr(v)))
            else:
                out.append('<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, st, escape(str(val))))
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out)


def save_xlsx(path, sheets):
    """sheets: list of (sheet name, rows, column widths)."""
    n = len(sheets)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(n))
                   + "</Types>")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   "</Relationships>")
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(name[:31]), i + 1, i + 1) for i, (name, _, _) in enumerate(sheets))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(n))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 1)
                   + "</Relationships>")
        z.writestr("xl/styles.xml", _STYLES)
        for i, (_, rows, widths) in enumerate(sheets):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(rows, widths))


def matrix_rows(matrix, mark=None, scale=None):
    """256 x 256 table with headers; cells equal to mark are highlighted, scale is a divisor (for probabilities)."""
    head = [("dx \\ dy", 1)] + [("%02X" % b, 1) for b in range(256)]
    rows = [head]
    for a in range(256):
        row = [("%02X" % a, 1)]
        for b in range(256):
            v = matrix[a][b]
            hit = mark is not None and a != 0 and v == mark
            if scale:
                row.append((v / scale, 4 if hit else 3))
            else:
                row.append((v, 2 if hit else 0))
        rows.append(row)
    return rows


def build_ddt(table):
    """DDT[dx][dy] = number of x such that table[x] xor table[x xor dx] = dy."""
    ddt = [[0] * 256 for _ in range(256)]
    for dx in range(256):
        row = ddt[dx]
        for x in range(256):
            row[table[x] ^ table[x ^ dx]] += 1
    return ddt


def uniformity(ddt):
    """Differential uniformity: the largest DDT entry for dx != 0."""
    return max(max(row) for row in ddt[1:])


def step_6(np, dx_user):
    """Transition of the control value: n_{t+1} = F_{n_t}(y_t xor k_t), where y_t = F_{n_t}(x_t).

    (a) Position where the difference first appears: n_t is the same for both blocks, x_t' = x_t xor dx.
        For a fixed n and a uniformly distributed k, the exact equality holds
            P_n(dx -> dn) = sum_c  DDT_n(dx, c) / 256 * DDT_n(c, dn) / 256,
        i.e., the transition dx -> dy -> dn is given by the product of DDT_n with itself.
        Averaging over the 256 values of n: the sum over n of the matrices DDT_n @ DDT_n divided by 2^24.
    (b) Subsequent positions: n_t != n_t', the input bytes are equal. The probability that
        the control values coincide again (the trajectories merge) is estimated on a random sample.
    """
    T = np.array([[fa.byte_delta_sigma(x, k) for x in range(256)] for k in range(256)], dtype=np.int64)
    X = np.arange(256)
    acc = np.zeros((256, 256), dtype=np.int64)
    for k in range(256):
        d = np.zeros((256, 256), dtype=np.int64)
        for a in range(256):
            np.add.at(d[a], T[k][X] ^ T[k][X ^ a], 1)
        acc += d @ d
    total = 256 ** 3
    zero = int(acc[1:, 0].sum())
    a, b = np.unravel_index(acc[1:].argmax(), acc[1:].shape)
    a += 1
    mx = int(acc[a, b])
    row = acc[dx_user]
    bu = int(row.argmax())

    rng = np.random.default_rng(2026)
    N = 10_000_000
    n1 = rng.integers(0, 256, N)
    n2 = (n1 + rng.integers(1, 256, N)) % 256
    x = rng.integers(0, 256, N)
    kk = rng.integers(0, 256, N)
    merge = int((T[n1, T[n1, x] ^ kk] == T[n2, T[n2, x] ^ kk]).sum())
    p = merge / N
    err = (p * (1 - p) / N) ** 0.5

    print("\nSTEP 6. The control value also passes through the automaton: n_{t+1} = F_{n_t}(y_t xor k_t)")
    print("   (a) position where the difference enters: cases with dn = 0 for dx != 0: %d (expected 0, F_n is bijective)" % zero)
    print("       largest averaged probability dx -> dn: %d/2^24 = %.6f = 2^%.2f at dx = %02X, dn = %02X"
          % (mx, mx / total, np.log2(mx / total), a, b))
    print("       for dx = %02X: largest %d/2^24 = %.6f at dn = %02X" % (dx_user, int(row[bu]), row[bu] / total, bu))
    print("   (b) trajectories merging again (n_t != n_t', equal x): %.6f +/- %.6f over %d trials (1/256 = %.6f)"
          % (p, err, N, 1 / 256))
    print("       a difference in byte x_0 affects all 16 positions with probability about 1 - 15/256 = %.3f" % (1 - 15 / 256))

    summary = [["Step 6a: cases with dn = 0 for dx != 0 (must be 0)", zero],
               ["Step 6a: maximum averaged probability dx -> dn", (mx / total, 3)],
               ["Step 6a: attained at (dx, dn)", "(%02X, %02X)" % (a, b)],
               ["Step 6b: trajectory merge probability per position", (p, 3)]]
    rows = [[("Quantity", 1), ("Value", 1)],
            ["Update rule", "n_{t+1} = F_{n_t}(y_t xor k_t), y_t = F_{n_t}(x_t)"],
            ["(a) Total number of (n, x, k) combinations", total],
            ["(a) Cases with dn = 0 for dx != 0", zero],
            ["(a) Maximum number of combinations for one (dx, dn) pair", mx],
            ["(a) Maximum averaged probability dx -> dn", (mx / total, 3)],
            ["(a) log2 of this probability", round(float(np.log2(mx / total)), 3)],
            ["(a) Attained at (dx, dn)", "(%02X, %02X)" % (a, b)],
            ["(a) For the selected dx = %02X: maximum probability" % dx_user, (row[bu] / total, 3)],
            ["(a) For the selected dx: attained at dn", "%02X" % bu],
            ["(a) Uniform distribution 1/256", (1 / 256, 3)],
            ["(b) Number of trials", N],
            ["(b) Number of trajectory merges", merge],
            ["(b) Merge probability per position", (p, 3)],
            ["(b) Standard error", (err, 3)],
            ["(b) Probability that a difference in x_0 reaches all 16 positions, approx.", (1 - 15 / 256, 3)]]
    return summary, rows, acc.tolist()


def aes_sbox():
    def gmul(a, b):
        r = 0
        for _ in range(8):
            if b & 1:
                r ^= a
            a = ((a << 1) ^ 0x11B) if a & 0x80 else a << 1
            b >>= 1
        return r & 0xFF
    inv = [0] + [next(y for y in range(1, 256) if gmul(x, y) == 1) for x in range(1, 256)]
    box = []
    for v in inv:
        r = 0
        for i in range(8):
            bit = ((v >> i) ^ (v >> ((i + 4) % 8)) ^ (v >> ((i + 5) % 8)) ^ (v >> ((i + 6) % 8)) ^ (v >> ((i + 7) % 8)) ^ (0x63 >> i)) & 1
            r |= bit << i
        box.append(r)
    assert box[0x00] == 0x63 and box[0x53] == 0xED
    return box


def main():
    ap = argparse.ArgumentParser(description="Step-by-step computation of the DDT of the automaton A_sigma")
    ap.add_argument("--n", default="C1", help="control value n (hex), default C1")
    ap.add_argument("--dx", default="39", help="input difference (hex), default 39")
    ap.add_argument("--all", action="store_true", help="save all 256 DDTs to experiments/ddt/results/ddt_all_n.xlsx")
    args = ap.parse_args()
    n, dx = int(args.n, 16), int(args.dx, 16)
    n_h, n_l = n >> 4, n & 0x0F
    OUT.mkdir(parents=True, exist_ok=True)
    summary = [[("Quantity", 1), ("Value", 1)]]

    # transition table of the automaton: delta(q, j) = S_j(q)
    automaton = [[("q \\ j", 1)] + [("%X" % j, 1) for j in range(16)]]
    for q in range(256):
        automaton.append([("%02X" % q, 1)] + ["%02X" % fa.delta_sigma(q, j) for j in range(16)])

    print("STEP 1. Operation of the automaton on one byte, n = %02X (n_H = %X, n_L = %X)" % (n, n_h, n_l))
    for x in (0x00, dx):
        mid = fa.delta_sigma(x, n_h)
        y = fa.delta_sigma(mid, n_l)
        print("   x = %02X:  transition 1: delta(%02X, %X) = %02X;  transition 2: delta(%02X, %X) = %02X;  result y = %02X" % (x, x, n_h, mid, mid, n_l, y, y))

    table = [fa.byte_delta_sigma(x, n) for x in range(256)]
    step2 = [[("x", 1), ("x' = x xor dx", 1), ("y = F_n(x)", 1), ("y' = F_n(x')", 1), ("dy = y xor y'", 1)]]
    print("\nSTEP 2. DDT row for n = %02X, dx = %02X: enumeration of all 256 values of x (first 8 shown)" % (n, dx))
    print("   x    x'   y    y'   dy")
    counts = Counter()
    for x in range(256):
        y, y2 = table[x], table[x ^ dx]
        counts[y ^ y2] += 1
        step2.append(["%02X" % x, "%02X" % (x ^ dx), "%02X" % y, "%02X" % y2, "%02X" % (y ^ y2)])
        if x < 8:
            print("   %02X   %02X   %02X   %02X   %02X" % (x, x ^ dx, y, y2, y ^ y2))
    top = counts.most_common(5)
    print("   number of distinct dy: %d; sum of counts: %d" % (len(counts), sum(counts.values())))
    print("   most frequent dy: " + ", ".join("%02X: %d times" % (b, c) for b, c in top))
    print("   probability of the most frequent one: %d/256 = %.5f" % (top[0][1], top[0][1] / 256))
    step2_count = [[("dy", 1), ("Number of x", 1), ("Probability", 1)]]
    for b, c in sorted(counts.items(), key=lambda t: (-t[1], t[0])):
        step2_count.append(["%02X" % b, c, (c / 256, 3)])
    summary += [["Control value n", "%02X" % n], ["Input difference dx", "%02X" % dx],
                ["Step 2: most frequent dy for the given n and dx", "%02X" % top[0][0]],
                ["Step 2: its number of x out of 256", top[0][1]]]

    ddt = build_ddt(table)
    du = uniformity(ddt)
    where = [(a, b) for a in range(1, 256) for b in range(256) if ddt[a][b] == du]
    print("\nSTEP 3. Full DDT for n = %02X (255 nonzero dx)" % n)
    print("   differential uniformity = %d, maximum probability = %d/256 = %.5f" % (du, du, du / 256))
    print("   attained at (dx, dy): " + ", ".join("(%02X, %02X)" % p for p in where[:6]))
    summary += [["Step 3: differential uniformity for the given n", du],
                ["Step 3: maximum differential probability for the given n", (du / 256, 3)],
                ["Step 3: attained at (dx, dy)", ", ".join("(%02X, %02X)" % p for p in where)]]

    print("\nSTEP 4. All substitutions")
    base = [uniformity(build_ddt([fa.delta_sigma(x, j) for x in range(256)])) for j in range(16)]
    print("   16 base substitutions S_0..S_F (one transition): uniformity " + ", ".join(str(v) for v in base))
    total = [[0] * 256 for _ in range(256)]
    per_n = []
    all_sheets = []
    for k in range(256):
        d = build_ddt([fa.byte_delta_sigma(x, k) for x in range(256)])
        per_n.append(uniformity(d))
        if args.all:
            all_sheets.append(("n=%02X (max %d)" % (k, per_n[-1]), matrix_rows(d, mark=per_n[-1]), [6] + [5] * 256))
        for a in range(256):
            ra, ta = d[a], total[a]
            for b in range(256):
                ta[b] += ra[b]
    dist = dict(sorted(Counter(per_n).items()))
    print("   256 values of n (two transitions): distribution of uniformity {value: number of n} =", dist)
    print("   worst n = %02X (uniformity %d), best value %d" % (per_n.index(max(per_n)), max(per_n), min(per_n)))
    by_n = [[("n", 1), ("Differential uniformity", 1), ("Maximum differential probability", 1)]]
    for k in range(256):
        st = 2 if per_n[k] == max(per_n) else 0
        by_n.append([("%02X" % k, 1), (per_n[k], st), (per_n[k] / 256, 4 if st else 3)])
    distr = [[("Differential uniformity", 1), ("Number of n values", 1), ("Maximum differential probability", 1)]]
    for v, c in sorted(Counter(per_n).items()):
        distr.append([v, c, (v / 256, 3)])
    base_rows = [[("j", 1), ("Differential uniformity of S_j", 1)]] + [["%X" % j, base[j]] for j in range(16)]
    summary += [["Step 4: differential uniformity of the 16 base permutations", ", ".join(map(str, sorted(set(base))))],
                ["Step 4: differential uniformity over the 256 values of n", "from %d to %d" % (min(per_n), max(per_n))],
                ["Step 4: worst n", "%02X" % per_n.index(max(per_n))]]

    best = max((total[a][b], a, b) for a in range(1, 256) for b in range(256))
    print("\nSTEP 5. Probability averaged over all 256 values of n")
    print("   largest: %d/65536 = %.5f at dx = %02X, dy = %02X" % (best[0], best[0] / 65536, best[1], best[2]))
    print("   for dx = %02X: largest %d/65536 = %.5f at dy = %02X" % (dx, max(total[dx]), max(total[dx]) / 65536, total[dx].index(max(total[dx]))))
    print("   for the pair (39, CC): %d/65536 = %.5f" % (total[0x39][0xCC], total[0x39][0xCC] / 65536))
    step6 = step6_rows = step6_matrix = None
    try:
        import numpy as np
    except ImportError:
        print("\nStep 6 skipped: numpy not found (install with: pip install numpy)")
    else:
        step6, step6_rows, step6_matrix = step_6(np, dx)

    aes_du = uniformity(build_ddt(aes_sbox()))
    summary += [["Step 5: maximum averaged probability (sum / 65536)", (best[0] / 65536, 3)],
                ["Step 5: attained at (dx, dy)", "(%02X, %02X)" % (best[1], best[2])],
                ["Step 5: sum over n for this pair", best[0]],
                ["Step 5: pair (39, CC), sum over n", total[0x39][0xCC]],
                ["Step 5: pair (39, CC), averaged probability", (total[0x39][0xCC] / 65536, 3)],
                ["Check: differential uniformity of the AES S-box (must be 4)", aes_du]]

    print("\nCHECK. AES S-box computed in the same way: uniformity = %d (known value 4)" % aes_du)

    if step6 is not None:
        summary[-1:-1] = step6          # step 6 goes before the check row
    w4 = [6] + [5] * 256
    sheets = [
        ("Summary", summary, [62, 30]),
        ("Automaton A_sigma", automaton, [8] + [5] * 16),
        ("Step 2 all x", step2, [8, 14, 14, 14, 14]),
        ("Step 2 dy frequencies", step2_count, [8, 10, 14]),
        ("Step 3 DDT n=%02X" % n, matrix_rows(ddt, mark=du), w4),
        ("Step 4 by n", by_n, [8, 30, 24]),
        ("Step 4 distribution", distr, [16, 18, 14]),
        ("Step 4 base S_j", base_rows, [6, 20]),
        ("Step 5 sum over n", matrix_rows(total, mark=best[0]), w4),
        ("Step 5 averaged DP", matrix_rows(total, mark=best[0], scale=65536), [6] + [10] * 256),
    ]
    if step6 is not None:
        sheets += [("Step 6 summary", step6_rows, [70, 30]),
                   ("Step 6 dx-dn counts of 2^24", matrix_rows(step6_matrix, mark=int(max(max(r) for r in step6_matrix[1:]))), [6] + [7] * 256)]
    path = OUT / ("ddt_sigma_n_%02X.xlsx" % n)
    save_xlsx(path, sheets)
    print("\nResults saved to the Excel file:", path)
    if args.all:
        index = [[("n", 1), ("Differential uniformity", 1), ("Sheet", 1)]] + \
                [["%02X" % k, per_n[k], all_sheets[k][0]] for k in range(256)]
        path_all = OUT / "ddt_all_n.xlsx"
        print("Saving all 256 DDTs, this takes about a minute...")
        save_xlsx(path_all, [("Contents", index, [6, 30, 18])] + all_sheets)
        print("All 256 tables saved to the file:", path_all)


if __name__ == "__main__":
    main()
