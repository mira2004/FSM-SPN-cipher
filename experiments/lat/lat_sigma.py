"""Linear properties of the permutation automaton A_sigma: step-by-step computation of the LATs.

Run from the repository root:

    python -m experiments.lat.lat_sigma                              example for n = C1, alpha = 2F, beta = 28 and all summary results
    python -m experiments.lat.lat_sigma --n CC --alpha F1 --beta CC  the same computation for other n and masks (hexadecimal values)
    python -m experiments.lat.lat_sigma --all                        additionally save all 256 LATs (one sheet per n)
                                                                     to the separate file experiments/lat/results/lat_all_n.xlsx (large file)

Requires numpy (already used in the SAC, BIC and DDT experiments).

Definitions (m = 8 is the substitution width, n is the control value of the automaton):
    LAT_S(alpha, beta) = #{x in {0,1}^8 : alpha.x = beta.S(x)}              (alpha.x is the inner product modulo 2)
    p_S(alpha, beta)   = LAT_S(alpha, beta) / 256                            probability that the relation holds
    eps_S(alpha, beta) = p_S(alpha, beta) - 1/2                              bias
    c_S(alpha, beta)   = 2 * eps_S(alpha, beta)                              correlation
    LP_S(alpha, beta)  = c_S(alpha, beta)^2 = (2 p_S - 1)^2                  linear probability (Keliher, Meijer, Tavares, EUROCRYPT 2001)
    NL(S)              = 128 - max_{alpha!=0, beta!=0} |LAT_S(alpha, beta) - 128|      nonlinearity
    LP_max(S)          = max_{alpha!=0, beta!=0} LP_S(alpha, beta)

Substitution of the automaton for the control value n = (n_H, n_L):  S*_n(x) = S_{n_L}(S_{n_H}(x)).
Averaging over the 256 equiprobable values of n:
    mean signed correlation           c_bar(alpha, beta) = (1/256) sum_n c_{S*_n}(alpha, beta)
    expected linear probability       ELP(alpha, beta)   = (1/256) sum_n LP_{S*_n}(alpha, beta)
Reference: for any alpha != 0, the sum of LP over the 255 nonzero beta equals 1 (Parseval's identity), so for
a uniform distribution LP = 1/255. The program checks this identity for every table.

What the program does:
  step 1: one LAT cell, enumeration of all 256 x for the given n, alpha, beta (the first 8 rows are printed);
  step 2: the full LAT for the given n: nonlinearity, largest bias, LP_max and where they are attained;
  step 3: nonlinearity of the 16 base substitutions S_j and of all 256 substitutions S*_n;
  step 4: averaging over n: mean signed correlation and ELP, check of Parseval's identity;
  check: the LAT of the AES S-box is computed in the same way (known nonlinearity 112).

The results are saved to the Excel file experiments/lat/results/lat_sigma_n_<n>.xlsx.
"""
import argparse
import zipfile
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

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




def matrix_rows(matrix, mark_abs=None, center=0.0, scale=None, corner="a \\ b"):
    """256 x 256 table with headers. Cells with |value - center| == mark_abs are highlighted (except zero masks).
    scale is a divisor (for probabilities and correlations)."""
    head = [(corner, 1)] + [("%02X" % b, 1) for b in range(256)]
    rows = [head]
    for a in range(256):
        row = [("%02X" % a, 1)]
        for b in range(256):
            v = matrix[a][b]
            hit = mark_abs is not None and a != 0 and b != 0 and abs(abs(v - center) - mark_abs) < 1e-12
            if scale:
                row.append((float(v) / scale, 4 if hit else 3))
            else:
                row.append((int(v), 2 if hit else 0))
        rows.append(row)
    return rows


# --- Computations ----------------------------------------------------------------------------------------------
X = np.arange(256)
PARITY = np.array([bin(i).count("1") & 1 for i in range(256)], dtype=np.int64)
SIGN = 1 - 2 * PARITY[X[:, None] & X[None, :]]          # SIGN[a, x] = (-1)^{a.x}


def parity(v):
    return bin(v).count("1") & 1


def build_lat(table):
    """LAT[alpha, beta] = #{x : alpha.x = beta.S(x)} via the Walsh-Hadamard transform:
    W[alpha, beta] = sum_x (-1)^{alpha.x + beta.S(x)},  LAT = (W + 256) / 2."""
    table = np.asarray(table, dtype=np.int64)
    if sorted(table.tolist()) != list(range(256)):
        raise ValueError("A bijective byte substitution (a permutation of 0..255) was expected")
    W = SIGN @ SIGN[:, table].T                          # W[a, b] = sum_x (-1)^{a.x} (-1)^{b.S(x)}
    lat = (W + 256) // 2
    return lat.astype(np.int64)


def lat_stats(lat):
    """Nonlinearity, largest deviation, LP_max and where they are attained (over nonzero masks)."""
    dev = np.abs(lat[1:, 1:] - 128)
    m = int(dev.max())
    where = [(int(a) + 1, int(b) + 1) for a, b in np.argwhere(dev == m)]
    lp = ((2 * lat[1:, 1:] - 256) / 256.0) ** 2
    return {"NL": 128 - m, "max_dev": m, "eps_max": m / 256, "LP_max": float(lp.max()), "where": where}


def check_lat(lat):
    """Properties of the LAT of any bijection: LAT[0,0] = 256, the other cells of row and column 0 equal 128,
    all values are even, and for each alpha != 0 the sum of c^2 over beta equals 1 (Parseval's identity)."""
    assert lat[0, 0] == 256
    assert (lat[0, 1:] == 128).all() and (lat[1:, 0] == 128).all()
    assert (lat % 2 == 0).all()
    c2 = ((2 * lat - 256) / 256.0) ** 2
    assert np.allclose(c2[1:].sum(axis=1), 1.0)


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
    ap = argparse.ArgumentParser(description="Step-by-step LAT computation for the automaton A_sigma")
    ap.add_argument("--n", default="C1", help="control value n (hex), default C1")
    ap.add_argument("--alpha", default="2F", help="input mask alpha (hex, nonzero), default 2F")
    ap.add_argument("--beta", default="28", help="output mask beta (hex, nonzero), default 28")
    ap.add_argument("--all", action="store_true", help="also save all 256 LATs to experiments/lat/results/lat_all_n.xlsx")
    args = ap.parse_args()
    try:
        n, alpha, beta = int(args.n, 16), int(args.alpha, 16), int(args.beta, 16)
    except ValueError:
        ap.error("--n, --alpha and --beta must be hexadecimal bytes (00..FF)")
    if not all(0 <= v <= 255 for v in (n, alpha, beta)):
        ap.error("--n, --alpha and --beta must be in the range 00..FF")
    if alpha == 0 or beta == 0:
        ap.error("--alpha and --beta must be nonzero (zero masks give trivial approximations)")
    OUT.mkdir(parents=True, exist_ok=True)
    summary = [[("Quantity", 1), ("Value", 1)],
               ["Control value n", "%02X" % n], ["Input mask alpha", "%02X" % alpha], ["Output mask beta", "%02X" % beta]]

    # substitution table of the automaton: T[n][x] = S*_n(x)
    T = np.array([[fa.byte_delta_sigma(x, k) for x in range(256)] for k in range(256)], dtype=np.int64)
    table = T[n]

    # --- step 1 --------------------------------------------------------------------------------------------
    print("STEP 1. One LAT cell for n = %02X, alpha = %02X, beta = %02X: exhaustive search over all 256 values of x (first 8 shown)"
          % (n, alpha, beta))
    print("   x    y=S*_n(x)  alpha.x  beta.y  holds")
    step1 = [[("x", 1), ("y = S*_n(x)", 1), ("alpha.x", 1), ("beta.y", 1), ("Holds (1 = yes)", 1)]]
    holds = 0
    for x in range(256):
        y = int(table[x])
        ax, by = parity(alpha & x), parity(beta & y)
        ok = int(ax == by)
        holds += ok
        step1.append(["%02X" % x, "%02X" % y, ax, by, ok])
        if x < 8:
            print("   %02X   %02X         %d        %d       %s" % (x, y, ax, by, "yes" if ok else "no"))
    p = holds / 256
    eps = p - 0.5
    c = 2 * eps
    print("   LAT = %d; p = %d/256 = %.6f; bias eps = %.6f; correlation c = %.6f; LP = c^2 = %.6f"
          % (holds, holds, p, eps, c, c * c))
    summary += [["Step 1: LAT(alpha, beta)", holds], ["Step 1: probability p = LAT/256", (p, 3)],
                ["Step 1: bias eps = p - 1/2", (eps, 3)], ["Step 1: correlation c = 2 eps", (c, 3)],
                ["Step 1: linear probability LP = c^2", (c * c, 3)]]

    # --- step 2 --------------------------------------------------------------------------------------------
    lat = build_lat(table)
    check_lat(lat)
    assert lat[alpha, beta] == holds
    st = lat_stats(lat)
    print("\nSTEP 2. Full LAT for n = %02X (255 x 255 nonzero masks)" % n)
    print("   max |LAT - 128| = %d; nonlinearity NL = %d; max |eps| = %d/256 = %.6f; LP_max = %.6f"
          % (st["max_dev"], st["NL"], st["max_dev"], st["eps_max"], st["LP_max"]))
    print("   attained at (alpha, beta): " + ", ".join("(%02X, %02X)" % w for w in st["where"][:6]))
    summary += [["Step 2: nonlinearity NL for the given n", st["NL"]],
                ["Step 2: max |LAT - 128| for the given n", st["max_dev"]],
                ["Step 2: max |bias| for the given n", (st["eps_max"], 3)],
                ["Step 2: LP_max for the given n", (st["LP_max"], 3)],
                ["Step 2: attained at (alpha, beta)", ", ".join("(%02X, %02X)" % w for w in st["where"])]]

    # --- step 3 --------------------------------------------------------------------------------------------
    print("\nSTEP 3. All substitutions")
    base = []
    for j in range(16):
        lj = build_lat([fa.delta_sigma(x, j) for x in range(256)])
        check_lat(lj)
        base.append(lat_stats(lj))
    print("   16 base permutations S_0..S_F (one automaton transition): NL = "
          + ", ".join(str(b["NL"]) for b in base))
    per_n, W_sum, LP_sum, all_sheets = [], np.zeros((256, 256)), np.zeros((256, 256)), []
    for k in range(256):
        lk = build_lat(T[k])
        check_lat(lk)
        sk = lat_stats(lk)
        per_n.append(sk)
        ck = (2 * lk - 256) / 256.0
        W_sum += ck
        LP_sum += ck * ck
        if args.all:
            all_sheets.append(("n=%02X (NL %d)" % (k, sk["NL"]), matrix_rows(lk, mark_abs=sk["max_dev"], center=128), [6] + [5] * 256))
    nls = [s["NL"] for s in per_n]
    dist = dict(sorted(Counter(nls).items(), reverse=True))
    worst = int(np.argmin(nls))
    print("   256 values of n (two transitions): distribution of NL {value: number of n} =", dist)
    print("   worst n = %02X (NL %d, LP_max %.6f), best NL %d" % (worst, nls[worst], per_n[worst]["LP_max"], max(nls)))
    summary += [["Step 3: NL of the 16 base permutations", ", ".join(map(str, sorted(set(b["NL"] for b in base))))],
                ["Step 3: NL over the 256 values of n", "from %d to %d" % (min(nls), max(nls))],
                ["Step 3: worst n", "%02X" % worst],
                ["Step 3: LP_max over the 256 values of n", "from %.6f to %.6f" % (min(s["LP_max"] for s in per_n), max(s["LP_max"] for s in per_n))]]

    # --- step 4 --------------------------------------------------------------------------------------------
    c_bar = W_sum / 256.0
    elp = LP_sum / 256.0
    cb = np.abs(c_bar[1:, 1:])
    i = np.unravel_index(int(cb.argmax()), cb.shape)
    cb_a, cb_b = int(i[0]) + 1, int(i[1]) + 1
    e = elp[1:, 1:]
    i = np.unravel_index(int(e.argmax()), e.shape)
    el_a, el_b = int(i[0]) + 1, int(i[1]) + 1
    pars = elp[1:].sum(axis=1)
    print("\nSTEP 4. Averaging over all 256 values of n")
    print("   mean signed correlation: max |c_bar| = %.6f = 2^%.2f at (alpha, beta) = (%02X, %02X); max |bias| = %.6f"
          % (cb.max(), np.log2(cb.max()), cb_a, cb_b, cb.max() / 2))
    print("   expected linear probability: max ELP = %.6f = 2^%.2f at (alpha, beta) = (%02X, %02X)"
          % (e.max(), np.log2(e.max()), el_a, el_b))
    print("   for the selected (%02X, %02X): c_bar = %.6f, ELP = %.6f" % (alpha, beta, c_bar[alpha, beta], elp[alpha, beta]))
    print("   reference 1/255 = %.6f = 2^%.2f; max ELP / (1/255) = %.3f" % (1 / 255, np.log2(1 / 255), e.max() * 255))
    print("   Parseval check: sum of ELP over beta for every alpha != 0 is in [%.12f, %.12f]" % (pars.min(), pars.max()))
    summary += [["Step 4: max |mean signed correlation c_bar|", (float(cb.max()), 3)],
                ["Step 4: attained at (alpha, beta)", "(%02X, %02X)" % (cb_a, cb_b)],
                ["Step 4: corresponding max |bias| = |c_bar|/2", (float(cb.max()) / 2, 3)],
                ["Step 4: max expected linear probability ELP", (float(e.max()), 3)],
                ["Step 4: log2 of max ELP", round(float(np.log2(e.max())), 3)],
                ["Step 4: attained at (alpha, beta)", "(%02X, %02X)" % (el_a, el_b)],
                ["Step 4: reference 1/255 (uniform spread of LP)", (1 / 255, 3)],
                ["Step 4: max ELP / (1/255)", round(float(e.max() * 255), 3)],
                ["Step 4: Parseval check, sum of ELP over beta (must be 1)", (float(pars.mean()), 3)]]

    aes = build_lat(aes_sbox())
    check_lat(aes)
    aes_nl = lat_stats(aes)["NL"]
    assert aes_nl == 112, "AES control failed"
    print("\nCHECK. AES S-box computed the same way: NL = %d (known value 112)" % aes_nl)
    summary.append(["Check: nonlinearity of the AES S-box (must be 112)", aes_nl])

    # --- Excel --------------------------------------------------------------------------------------------
    by_n = [[("n", 1), ("Nonlinearity NL", 1), ("max |LAT - 128|", 1), ("max |bias|", 1), ("LP_max", 1)]]
    for k, s in enumerate(per_n):
        hit = s["NL"] == min(nls)
        by_n.append([("%02X" % k, 1), (s["NL"], 2 if hit else 0), s["max_dev"], (s["eps_max"], 3), (s["LP_max"], 4 if hit else 3)])
    distr = [[("Nonlinearity NL", 1), ("Number of n values", 1), ("max |bias|", 1), ("LP_max", 1)]]
    for v, cnt in dist.items():
        m = 128 - v
        distr.append([v, cnt, (m / 256, 3), ((2 * m / 256) ** 2, 3)])
    base_rows = [[("j", 1), ("Nonlinearity of S_j", 1), ("max |bias|", 1), ("LP_max", 1)]]
    for j, b in enumerate(base):
        base_rows.append(["%X" % j, b["NL"], (b["eps_max"], 3), (b["LP_max"], 3)])
    w = [6] + [5] * 256
    sheets = [
        ("Summary", summary, [62, 34]),
        ("Step 1 all x", step1, [8, 14, 10, 10, 16]),
        ("Step 2 LAT n=%02X" % n, matrix_rows(lat, mark_abs=st["max_dev"], center=128), w),
        ("Step 2 correlation n=%02X" % n, matrix_rows((2 * lat - 256), mark_abs=2 * st["max_dev"], scale=256), [6] + [10] * 256),
        ("Step 3 by n", by_n, [8, 18, 16, 14, 14]),
        ("Step 3 distribution", distr, [18, 20, 14, 14]),
        ("Step 3 base S_j", base_rows, [6, 22, 14, 14]),
        ("Step 4 mean correlation", matrix_rows(c_bar, mark_abs=float(cb.max()), scale=1), [6] + [10] * 256),
        ("Step 4 ELP", matrix_rows(elp, mark_abs=float(e.max()), scale=1), [6] + [10] * 256),
    ]
    path = OUT / ("lat_sigma_n_%02X.xlsx" % n)
    save_xlsx(path, sheets)
    print("\nResults saved to the Excel file:", path)
    if args.all:
        index = [[("n", 1), ("Nonlinearity NL", 1), ("Sheet", 1)]] + [["%02X" % k, nls[k], all_sheets[k][0]] for k in range(256)]
        path_all = OUT / "lat_all_n.xlsx"
        print("Saving all 256 LATs, this takes about a minute...")
        save_xlsx(path_all, [("Contents", index, [6, 18, 18])] + all_sheets)
        print("All 256 LATs saved to the file:", path_all)


if __name__ == "__main__":
    main()
