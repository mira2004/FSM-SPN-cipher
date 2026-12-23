"""Algebraic analysis of the automaton A_sigma (the FA-Sub layer of the FSMv2 cipher) in a single program.

Run from the repository root:
    python -m experiments.Alg.algebraic_analysis                 full computation (3 keys for step 4)
    python -m experiments.Alg.algebraic_analysis --keys 5        step 4 for 5 keys
    python -m experiments.Alg.algebraic_analysis --skip-fasub    without step 4 (a few seconds)
Requires numpy; openpyxl for Excel.

Steps
----
1. Algebraic degree (Möbius transform):
     level 1: 16 base substitutions S_j;  level 2: 256 substitutions S*_n = S_{n_L}(S_{n_H}(x));
     level 3: controlled mappings delta(q, j) = S_j(q) (12 input bits) and S*(x, n) (16 input bits);
     for comparison: the AES S-box and random permutations.
       a_u = XOR_{v <= u} f(v),   deg f = max{ wt(u) : a_u = 1 }.
2. Implicit equations of degree <= 2 and <= 3:
       r_d = t_d - rank_GF2(A),  A[m][v] = m(v, F(v)),  t_d = sum_{k<=d} C(N + 8, k);
     the trivial level max(0, t_d - 2^N) exists for any mapping; what matters is the excess over it.
3. Number of guesses of the control nibbles per pass of FA-Sub: 16^(2*16) = 2^128.
4. Degree of the FA-Sub layer (128 bits) by the restriction method for a fixed round key:
     byte 0 is a function of x_0 (8 variables); byte 1 is a function of (x_0, x_1) (16 variables);
     bytes 2..15 are functions of (x_0, x_1, x_2) with the other input bytes set to zero (24 variables).
     Fixing variables does not increase the degree, so the maximum gives a lower bound on the degree of the layer;
     the upper bound 127 follows from the bijectivity of the layer.
Correctness check: for the AES S-box, deg = 7 and r_2 = 39 must be obtained.

Results: experiments/Alg/results/algebraic_analysis.xlsx and .json.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import sys
import time
from collections import Counter
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fsm_cipher import automata as fa  # noqa: E402
from fsm_cipher.cipher import FSMCipher  # noqa: E402

OUT = Path(__file__).resolve().parent / "results"
SEED = 20260519
N_RANDOM = 20


# ============================================================
# Tables
# ============================================================

def aes_sbox() -> np.ndarray:
    def gm(a, b):
        p = 0
        for _ in range(8):
            if b & 1:
                p ^= a
            h = a & 0x80
            a = (a << 1) & 255
            if h:
                a ^= 0x1B
            b >>= 1
        return p
    inv = [0] + [next(b for b in range(1, 256) if gm(a, b) == 1) for a in range(1, 256)]
    s = []
    for a in range(256):
        b = inv[a]
        r = 0
        for i in range(8):
            r |= (((b >> i) ^ (b >> ((i + 4) % 8)) ^ (b >> ((i + 5) % 8)) ^ (b >> ((i + 6) % 8))
                   ^ (b >> ((i + 7) % 8)) ^ (0x63 >> i)) & 1) << i
        s.append(r)
    return np.array(s, dtype=np.int64)


def tables():
    S = np.array(fa.S, dtype=np.int64)                                                   # S[j][x]
    T = np.array([[fa.byte_delta_sigma(x, n) for x in range(256)] for n in range(256)])  # T[n][x] = S*_n(x)
    D = np.array([[fa.delta_sigma(q, j) for q in range(256)] for j in range(16)])         # D[j][q]
    return S, T, D


# ============================================================
# Step 1. Degree (Möbius transform)
# ============================================================

def coordinate_degrees(values: np.ndarray, nvars: int) -> list[int]:
    """values[v], v = 0..2^nvars-1 (the most significant index bit is the first variable); degrees of the 8 output coordinates."""
    out = []
    vals = np.asarray(values, dtype=np.int64).reshape(-1)
    wt = np.array([bin(i).count("1") for i in range(1 << min(nvars, 16))], dtype=np.int64)
    for b in range(8):
        f = ((vals >> b) & 1).astype(np.uint8)
        for i in range(nvars):
            f = f.reshape(-1, 2, 1 << i)
            f[:, 1, :] ^= f[:, 0, :]
            f = f.reshape(-1)
        idx = np.nonzero(f)[0]
        if idx.size == 0:
            out.append(0)
            continue
        if nvars <= 16:
            out.append(int(wt[idx].max()))
        else:
            lo, hi = idx & 0xFFFF, idx >> 16
            out.append(int((wt[lo] + wt[hi]).max()))
    return out


# ============================================================
# Step 2. Implicit equations
# ============================================================

def _pack(bits: np.ndarray) -> np.ndarray:
    pad = (-bits.size) % 64
    b = np.concatenate([bits, np.zeros(pad, np.uint8)]).reshape(-1, 64)
    return (b.astype(np.uint64) << np.arange(64, dtype=np.uint64)).sum(axis=1).astype(np.uint64)


def gf2_rank(M: np.ndarray) -> int:
    M = M.copy()
    R, W = M.shape
    rank = 0
    for w in range(W):
        for bit in range(64):
            if rank == R:
                return rank
            mask = np.uint64(1) << np.uint64(bit)
            nz = np.nonzero((M[rank:, w] & mask) != 0)[0]
            if nz.size == 0:
                continue
            p = rank + nz[0]
            if p != rank:
                M[[rank, p]] = M[[p, rank]]
            rows = rank + 1 + np.nonzero((M[rank + 1:, w] & mask) != 0)[0]
            if rows.size:
                M[rows] ^= M[rank]
            rank += 1
    return rank


def _bits(vals, nbits):
    vals = np.asarray(vals, dtype=np.int64)
    return np.array([((vals >> (nbits - 1 - i)) & 1).astype(np.uint8) for i in range(nbits)])


def relations(var_bits: np.ndarray, d: int) -> dict:
    """var_bits: (number of variables, number of points). Returns t_d, rank, r_d, trivial level, excess."""
    nv, P = var_bits.shape
    V = np.array([_pack(v) for v in var_bits])
    rows = [_pack(np.ones(P, np.uint8))]
    for k in range(1, d + 1):
        for c in itertools.combinations(range(nv), k):
            m = V[c[0]].copy()
            for i in c[1:]:
                m &= V[i]
            rows.append(m)
    A = np.array(rows)
    t = A.shape[0]
    rk = gf2_rank(A)
    trivial = max(0, t - P)
    return {"terms": t, "rank": rk, "relations": t - rk, "trivial": trivial, "excess": t - rk - trivial}


def sbox_var_bits(S):
    return np.vstack([_bits(np.arange(256), 8), _bits(S, 8)])


# ============================================================
# Step 4. Degree of FA-Sub by the restriction method
# ============================================================

def fasub_restricted_degrees(key: bytes, T: np.ndarray, r: int = 1) -> dict:
    rk = bytes(FSMCipher(key).round_keys[r])
    n0 = fa.round_seed(rk, r, 8)
    k = list(rk)
    Tx = T.T                                               # Tx[x, n] = S*_n(x)
    res = {"key": key.hex().upper(), "round_key": rk.hex().upper(), "n0": n0, "bytes": []}
    # byte 0: function of x_0
    x = np.arange(256)
    res["bytes"].append({"byte": 0, "variables": "x0", "nvars": 8,
                         "coord": coordinate_degrees(Tx[x, n0], 8)})
    # byte 1: function of (x_0, x_1)
    n1 = Tx[Tx[x, n0] ^ k[0], n0]                          # [x0]
    y1 = Tx[np.arange(256)[None, :], n1[:, None]]          # [x0, x1]
    res["bytes"].append({"byte": 1, "variables": "x0,x1", "nvars": 16,
                         "coord": coordinate_degrees(y1.reshape(-1), 16)})
    # bytes 2..15: functions of (x_0, x_1, x_2), the other input bytes are 0
    x0 = np.arange(256)[:, None, None]
    x1 = np.arange(256)[None, :, None]
    x2 = np.arange(256)[None, None, :]
    n1 = Tx[Tx[x0, n0] ^ k[0], n0]
    n2 = Tx[Tx[x1, n1] ^ k[1], n1]
    y2 = Tx[x2, n2]
    n = Tx[y2 ^ k[2], n2]                                  # n_3, shape (256, 256, 256)
    res["bytes"].append({"byte": 2, "variables": "x0,x1,x2", "nvars": 24,
                         "coord": coordinate_degrees(y2.reshape(-1), 24)})
    for t in range(3, 16):
        y = Tx[0, n]
        res["bytes"].append({"byte": t, "variables": "x0,x1,x2 (others 0)", "nvars": 24,
                             "coord": coordinate_degrees(y.reshape(-1), 24)})
        if t < 15:
            n = Tx[y ^ k[t], n]
    res["lower_bound"] = max(max(b["coord"]) for b in res["bytes"])
    res["upper_bound"] = 127
    return res


# ============================================================
# Excel
# ============================================================

def save_excel(path: Path, sheets):
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError:
        print("[WARNING] openpyxl is not installed: Excel file not created (JSON is saved).")
        return
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows, widths in sheets:
        ws = wb.create_sheet(name[:31])
        for r in rows:
            ws.append(list(r))
        for c in ws[1]:
            c.font = Font(bold=True)
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
    wb.save(path)


# ============================================================
# Main run
# ============================================================

def main():
    ap = argparse.ArgumentParser(description="Algebraic analysis of the automaton A_sigma (FA-Sub layer of FSMv2)")
    ap.add_argument("--keys", type=int, default=3, help="number of keys for step 4 (first key is 000102...0F)")
    ap.add_argument("--skip-fasub", action="store_true", help="skip step 4 (FA-Sub restriction degrees)")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    S, T, D = tables()
    AES = aes_sbox()
    rng = np.random.default_rng(SEED)
    RND = [rng.permutation(256) for _ in range(N_RANDOM)]
    result = {}

    # ---------- Step 1 ----------
    print("Step 1. Algebraic degree")
    deg = {
        "AES": coordinate_degrees(AES, 8),
        "S_j": [coordinate_degrees(S[j], 8) for j in range(16)],
        "S*_n": [coordinate_degrees(T[n], 8) for n in range(256)],
        "random": [coordinate_degrees(p, 8) for p in RND],
        "delta(q,j)": coordinate_degrees(D.reshape(-1), 12),          # index j*256 + q: variables (j, q)
        "S*(x,n)": coordinate_degrees(T.reshape(-1), 16),             # index n*256 + x: variables (n, x)
    }
    result["degree"] = deg
    sn_max = Counter(max(c) for c in deg["S*_n"])
    sn_coord = Counter(d for c in deg["S*_n"] for d in c)
    print("  AES: %d;  S_j: %s;  S*_n (max over coordinates): %s;  S*_n coordinates: %s"
          % (max(deg["AES"]), sorted(Counter(max(c) for c in deg["S_j"]).items()), sorted(sn_max.items()),
             sorted(sn_coord.items())))
    print("  delta(q,j): %d of max 11;  S*(x,n): %d of max 15" % (max(deg["delta(q,j)"]), max(deg["S*(x,n)"])))

    # ---------- Step 2 ----------
    print("Step 2. Implicit equations of degree <= 2 and <= 3")
    qv, jv = np.tile(np.arange(256), 16), np.repeat(np.arange(16), 256)
    xv, nv = np.tile(np.arange(256), 256), np.repeat(np.arange(256), 256)
    var_delta = np.vstack([_bits(qv, 8), _bits(jv, 4), _bits(D.reshape(-1), 8)])
    var_sstar = np.vstack([_bits(xv, 8), _bits(nv, 8), _bits(T.reshape(-1), 8)])
    rel = {}
    for d in (2, 3):
        rel[d] = {
            "AES": relations(sbox_var_bits(AES), d),
            "S_j": [relations(sbox_var_bits(S[j]), d) for j in range(16)],
            "S*_n": [relations(sbox_var_bits(T[n]), d) for n in range(256)],
            "random": [relations(sbox_var_bits(p), d) for p in RND],
            "delta(q,j)": relations(var_delta, d),
            "S*(x,n)": relations(var_sstar, d),
        }
        r = rel[d]
        print("  d = %d: AES r = %d (excess %d);  S_j r: %s;  S*_n excess: %s;  random excess: %s;"
              "  delta(q,j) r = %d of t = %d;  S*(x,n) r = %d of t = %d"
              % (d, r["AES"]["relations"], r["AES"]["excess"],
                 sorted(Counter(x["relations"] for x in r["S_j"]).items()),
                 sorted(Counter(x["excess"] for x in r["S*_n"]).items()),
                 sorted(Counter(x["excess"] for x in r["random"]).items()),
                 r["delta(q,j)"]["relations"], r["delta(q,j)"]["terms"],
                 r["S*(x,n)"]["relations"], r["S*(x,n)"]["terms"]))
    result["relations"] = {str(d): v for d, v in rel.items()}
    ok = max(deg["AES"]) == 7 and rel[2]["AES"]["relations"] == 39
    print("  Validation on the AES S-box (deg = 7, r_2 = 39):", "PASSED" if ok else "FAILED")

    # ---------- Step 3 ----------
    guess_log2 = 2 * 16 * 4
    print("Step 3. Guessing the control nibbles of one FA-Sub pass: 16^(2*16) = 2^%d" % guess_log2)

    # ---------- Step 4 ----------
    fasub = []
    if not args.skip_fasub:
        print("Step 4. FA-Sub degree by restrictions (round 1)")
        keys = [bytes(range(16))] + [hashlib.sha256(b"FSM-Alg-key" + i.to_bytes(4, "big")).digest()[:16]
                                     for i in range(1, args.keys)]
        for key in keys:
            tk = time.time()
            res = fasub_restricted_degrees(key, T)
            fasub.append(res)
            print("  key %s, n0 = %02X: byte degrees %s;  lower bound %d, upper bound 127  (%.0f s)"
                  % (res["key"], res["n0"], [max(b["coord"]) for b in res["bytes"]], res["lower_bound"],
                     time.time() - tk), flush=True)
    result["fa_sub"] = fasub
    json.dump(result, open(OUT / "algebraic_analysis.json", "w"), indent=1, default=int)

    # ---------- Excel ----------
    sheets = []
    summary = [["Object", "Input bits", "Degree (max possible)", "Equations deg<=2 (terms)",
                "Excess deg<=3 over trivial (terms)", "Comment"]]
    def rng_txt(vals):
        lo, hi = min(vals), max(vals)
        return str(lo) if lo == hi else "%d-%d" % (lo, hi)
    summary.append(["AES S-box", 8, "%d (7)" % max(deg["AES"]), "%d (137)" % rel[2]["AES"]["relations"],
                    "%d (697)" % rel[3]["AES"]["excess"], "reference"])
    summary.append(["Base substitutions S_j (16)", 8, "%s (7)" % rng_txt([max(c) for c in deg["S_j"]]),
                    "%s (137)" % rng_txt([x["relations"] for x in rel[2]["S_j"]]),
                    "%s (697)" % rng_txt([x["excess"] for x in rel[3]["S_j"]]), "level 1"])
    summary.append(["Two-step substitutions S*_n (256)", 8, "%s (7)" % rng_txt([max(c) for c in deg["S*_n"]]),
                    "%s (137)" % rng_txt([x["relations"] for x in rel[2]["S*_n"]]),
                    "%s (697)" % rng_txt([x["excess"] for x in rel[3]["S*_n"]]),
                    "level 2; deg<=2: " + ", ".join("%d eq. for %d n" % (k, v) for k, v in
                                                     sorted(Counter(x["relations"] for x in rel[2]["S*_n"]).items()))])
    summary.append(["Random permutations (%d)" % N_RANDOM, 8, "%s (7)" % rng_txt([max(c) for c in deg["random"]]),
                    "%s (137)" % rng_txt([x["relations"] for x in rel[2]["random"]]),
                    "%s (697)" % rng_txt([x["excess"] for x in rel[3]["random"]]), "reference"])
    summary.append(["delta(q, j), control nibble j unknown", 12, "%d (11)" % max(deg["delta(q,j)"]),
                    "%d (%d)" % (rel[2]["delta(q,j)"]["relations"], rel[2]["delta(q,j)"]["terms"]),
                    "%d (%d)" % (rel[3]["delta(q,j)"]["excess"], rel[3]["delta(q,j)"]["terms"]), "level 3"])
    summary.append(["S*(x, n), control value n unknown", 16, "%d (15)" % max(deg["S*(x,n)"]),
                    "%d (%d)" % (rel[2]["S*(x,n)"]["relations"], rel[2]["S*(x,n)"]["terms"]),
                    "%d (%d)" % (rel[3]["S*(x,n)"]["excess"], rel[3]["S*(x,n)"]["terms"]), "level 3"])
    if fasub:
        lbs = [f["lower_bound"] for f in fasub]
        summary.append(["FA-Sub layer, 128 bits (restrictions, %d keys)" % len(fasub), 128,
                        "%s <= deg <= 127" % rng_txt(lbs), "-", "-", "step 4"])
    summary.append([])
    summary.append(["Guessing control nibbles of one FA-Sub pass", "", "", "", "", "16^(2*16) = 2^%d" % guess_log2])
    summary.append(["Validation on the AES S-box (deg = 7, r_2 = 39)", "", "", "", "", "PASSED" if ok else "FAILED"])
    sheets.append(("Summary", summary, [46, 11, 22, 26, 32, 50]))

    rows = [["Object", "Index", "Coordinate degrees y0..y7", "Degree"]]
    rows.append(["AES", "", " ".join(map(str, deg["AES"])), max(deg["AES"])])
    for j in range(16):
        rows.append(["S_j", "%X" % j, " ".join(map(str, deg["S_j"][j])), max(deg["S_j"][j])])
    for n in range(256):
        rows.append(["S*_n", "%02X" % n, " ".join(map(str, deg["S*_n"][n])), max(deg["S*_n"][n])])
    rows.append(["delta(q,j)", "", " ".join(map(str, deg["delta(q,j)"])), max(deg["delta(q,j)"])])
    rows.append(["S*(x,n)", "", " ".join(map(str, deg["S*(x,n)"])), max(deg["S*(x,n)"])])
    sheets.append(("Degree", rows, [14, 8, 30, 10]))

    rows = [["Object", "Index", "d", "Terms t_d", "Rank", "Equations r_d", "Trivial level", "Excess"]]
    for d in (2, 3):
        r = rel[d]
        rows.append(["AES", "", d] + [r["AES"][k] for k in ("terms", "rank", "relations", "trivial", "excess")])
        for j in range(16):
            rows.append(["S_j", "%X" % j, d] + [r["S_j"][j][k] for k in ("terms", "rank", "relations", "trivial", "excess")])
        for n in range(256):
            rows.append(["S*_n", "%02X" % n, d] + [r["S*_n"][n][k] for k in ("terms", "rank", "relations", "trivial", "excess")])
        for i, x in enumerate(r["random"]):
            rows.append(["random", i, d] + [x[k] for k in ("terms", "rank", "relations", "trivial", "excess")])
        for name in ("delta(q,j)", "S*(x,n)"):
            rows.append([name, "", d] + [r[name][k] for k in ("terms", "rank", "relations", "trivial", "excess")])
    sheets.append(("Implicit equations", rows, [14, 8, 5, 12, 10, 14, 14, 10]))

    if fasub:
        rows = [["Key", "Round key 1", "n0", "Byte", "Free variables", "Number of variables",
                 "Coordinate degrees y0..y7", "Degree"]]
        for f in fasub:
            for b in f["bytes"]:
                rows.append([f["key"], f["round_key"], "%02X" % f["n0"], b["byte"], b["variables"], b["nvars"],
                             " ".join(map(str, b["coord"])), max(b["coord"])])
            rows.append([f["key"], "", "", "lower bound", "", "", "", f["lower_bound"]])
        sheets.append(("FA-Sub restrictions", rows, [36, 36, 6, 12, 22, 12, 30, 10]))

    method = [["Item", "Description"],
              ["Degree", "ANF via Moebius transform: a_u = XOR_{v <= u} f(v); deg f = max wt(u) with a_u = 1"],
              ["Maximum degree", "a bijection on N bits has balanced coordinates, hence deg <= N - 1"],
              ["Implicit equations", "r_d = t_d - rank_GF2(A), A[m][v] = m(v, F(v)), monomials of degree <= d in input and output bits"],
              ["Trivial level", "max(0, t_d - 2^N): equations that exist for any mapping; only the excess is meaningful"],
              ["Level 1", "16 base substitutions S_j"],
              ["Level 2", "256 two-step substitutions S*_n(x) = S_{n_L}(S_{n_H}(x)), control value known"],
              ["Level 3", "control symbol is a variable: delta(q, j) = S_j(q) and S*(x, n)"],
              ["FA-Sub restrictions", "byte 0: x0; byte 1: (x0, x1); bytes 2..15: (x0, x1, x2), other input bytes 0; round 1"],
              ["Lower bound", "fixing variables does not increase the degree, so the maximum over restrictions bounds the layer degree from below"],
              ["Upper bound", "FA-Sub is a bijection on 128 bits, hence deg <= 127"],
              ["Random permutations", "%d permutations, numpy default_rng(%d)" % (N_RANDOM, SEED)],
              ["Run time", "%.0f s" % (time.time() - t0)]]
    sheets.append(("Method", method, [22, 110]))
    save_excel(OUT / "algebraic_analysis.xlsx", sheets)
    print("\nResults saved to:", OUT)
    print("Total time: %.0f s" % (time.time() - t0))


if __name__ == "__main__":
    main()
