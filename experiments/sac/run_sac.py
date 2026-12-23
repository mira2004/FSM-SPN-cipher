"""SAC (strict avalanche criterion) matrices for the FSM cipher and AES-128.

Run from the repository root (the default parameters are taken from experiments/sac/protocol.json):
  python -m experiments.sac.run_sac --algo fsm --matrix pt --workers 0
  python -m experiments.sac.run_sac --algo fsm --matrix key --workers 0
  python -m experiments.sac.run_sac --algo aes --matrix pt --workers 0
  python -m experiments.sac.run_sac --algo aes --matrix key --workers 0

All rounds are checked in sequence (FSM: 1–8; AES: 1–10). For FSM, one encryption with a trace gives
the outputs of all rounds, so the per-round matrices are computed in a single pass.

The same pass gives the avalanche effect: histograms of the Hamming distance between the outputs
for each input bit and each round.

Results: <results>/<algo>_<matrix>/meta.json, chunks/cNNNNN.npz (counts by chunk),
counts.npy (SAC counts [round, i, j]), hd_hist.npy (distance histograms [round, i, h])
and stats.json. An interrupted run resumes from the same place when called again
with the same parameters.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.sac import stats                        # noqa: E402
from fsm_cipher import FSMCipher                         # noqa: E402
from fsm_cipher.cipher import ADD_ROUND_KEY              # noqa: E402
from reference.aes128 import AES128                      # noqa: E402

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
MATRIX_CODE = {"pt": 1, "key": 2}
FULL_ROUNDS = {"fsm": 8, "aes": 10}
BLOCK_BITS = 128

_CFG: dict = {}


def flip_bit(block: bytes, i: int, bit_order: str = "msb") -> bytes:
    """Inversion of bit i of the block (msb: bit 0 is the most significant bit of byte 0, as in experiments.nist.datasets)."""
    pos = BLOCK_BITS - 1 - i if bit_order == "msb" else i
    return (int.from_bytes(block, "big") ^ (1 << pos)).to_bytes(16, "big")


def check_aes_rounds(rounds: list[int]) -> None:
    if any(r != 10 for r in rounds) and not hasattr(AES128, "encrypt_rounds"):
        sys.exit("reference/aes128.py has no encrypt_rounds method: specify --rounds 10")


# --------------------------------------------------------------------------
# Ciphers: outputs of several rounds from one encryption
def make_cipher(algo: str, key: bytes):
    if algo == "fsm":
        return FSMCipher(key)
    return AES128(key)


def round_outputs(algo: str, cipher, pt: bytes, rounds: list[int]) -> list[bytes]:
    """Output after each round in rounds (the last round of the full cipher gives the ciphertext)."""
    if algo == "fsm":
        if rounds == [cipher.rounds]:
            return [cipher.encrypt_block(pt)]
        trace: list = []
        ct = cipher.encrypt_block(pt, trace=trace)
        after = {st.round: bytes(st.output) for st in trace if st.stage == ADD_ROUND_KEY}
        return [ct if r == cipher.rounds else after[r] for r in rounds]
    return [cipher.encrypt_block(pt) if r == 10 else cipher.encrypt_rounds(pt, r) for r in rounds]


# --------------------------------------------------------------------------
def chunk_samples(seed: int, matrix: str, chunk: int, size: int) -> tuple[list[bytes], list[bytes]]:
    """Plaintexts and keys of chunk chunk; they do not depend on the algorithm or the number of processes."""
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, MATRIX_CODE[matrix], chunk])))
    data = rng.integers(0, 256, size=(size, 2, 16), dtype=np.uint8)
    return [bytes(d[0]) for d in data], [bytes(d[1]) for d in data]


def chunk_counts(algo: str, matrix: str, rounds: list[int], pts: list[bytes], keys: list[bytes],
                 bit_order: str = "msb", flush: int = 50) -> tuple[np.ndarray, np.ndarray]:
    """Counts of one chunk:
    counts[round, input bit i, output bit j]: how many times output bit j changed (SAC);
    hd[round, input bit i, h]: how many times the Hamming distance between the outputs equals h, h = 0..128."""
    nr = len(rounds)
    counts = np.zeros((nr, BLOCK_BITS, BLOCK_BITS), dtype=np.int64)
    hd = np.zeros((nr, BLOCK_BITS, BLOCK_BITS + 1), dtype=np.int64)
    r_idx, i_idx = np.meshgrid(np.arange(nr), np.arange(BLOCK_BITS), indexing="ij")
    buf = bytearray()
    pending = 0

    def drain():
        nonlocal buf, pending
        if pending:
            arr = np.frombuffer(bytes(buf), dtype=np.uint8).reshape(pending, nr, BLOCK_BITS, 16)
            bits = np.unpackbits(arr, axis=-1)                      # [sample, round, i, j]
            counts[...] += bits.sum(axis=0, dtype=np.int64)
            dist = bits.sum(axis=-1, dtype=np.int64)                # [sample, round, i]
            for d in dist:
                np.add.at(hd, (r_idx, i_idx, d), 1)
        buf, pending = bytearray(), 0

    for pt, key in zip(pts, keys):
        c = make_cipher(algo, key)
        base = [int.from_bytes(o, "big") for o in round_outputs(algo, c, pt, rounds)]
        diffs = [bytearray() for _ in rounds]
        for i in range(BLOCK_BITS):
            if matrix == "pt":
                outs = round_outputs(algo, c, flip_bit(pt, i, bit_order), rounds)
            else:
                outs = round_outputs(algo, make_cipher(algo, flip_bit(key, i, bit_order)), pt, rounds)
            for k, o in enumerate(outs):
                diffs[k] += (int.from_bytes(o, "big") ^ base[k]).to_bytes(16, "big")
        for d in diffs:
            buf += d
        pending += 1
        if pending >= flush:
            drain()
    drain()
    return counts, hd


# --------------------------------------------------------------------------
def _init(cfg: dict) -> None:
    _CFG.update(cfg)


def chunk_path(out: Path, idx: int) -> Path:
    return out / "chunks" / f"c{idx:05d}.npz"


def _task(args: tuple) -> int:
    idx, out = args
    cfg = _CFG
    size = min(cfg["chunk"], cfg["samples"] - idx * cfg["chunk"])
    pts, keys = chunk_samples(cfg["seed"], cfg["matrix"], idx, size)
    counts, hd = chunk_counts(cfg["algo"], cfg["matrix"], cfg["rounds"], pts, keys, cfg["bit_order"])
    path = chunk_path(Path(out), idx)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:                      # at most 500 samples per chunk: uint16 is sufficient
        np.savez_compressed(f, counts=counts.astype(np.uint16), hd=hd.astype(np.uint16))
    os.replace(tmp, path)
    return idx


def finalize(out: Path, cfg: dict) -> dict:
    n_chunks = -(-cfg["samples"] // cfg["chunk"])
    nr = len(cfg["rounds"])
    total = np.zeros((nr, BLOCK_BITS, BLOCK_BITS), dtype=np.int64)
    hd = np.zeros((nr, BLOCK_BITS, BLOCK_BITS + 1), dtype=np.int64)
    for idx in range(n_chunks):
        with np.load(chunk_path(out, idx)) as z:
            total += z["counts"].astype(np.int64)
            hd += z["hd"].astype(np.int64)
    # self-check: both tables are obtained from the same differences
    if not (hd.sum(axis=-1) == cfg["samples"]).all():
        sys.exit(f"{out}: distance histograms do not match the number of samples")
    if not ((hd * np.arange(BLOCK_BITS + 1)).sum(axis=-1) == total.sum(axis=-1)).all():
        sys.exit(f"{out}: sums of Hamming distances do not match the SAC counts")
    np.save(out / "counts.npy", total)
    np.save(out / "hd_hist.npy", hd)
    # family = "matrix": alpha for each matrix (round) separately;
    # family = "run": alpha for all rounds of a run together (Bonferroni correction also for the number of rounds)
    family = cfg.get("family", "matrix")
    if family not in ("matrix", "run"):
        sys.exit(f"family in protocol.json must be 'matrix' or 'run', not {family!r}")
    alpha = cfg["alpha"] / (nr if family == "run" else 1)
    per_round = {r: stats.analyze(total[k], cfg["samples"], alpha)
                 for k, r in enumerate(cfg["rounds"])}
    avalanche = {r: stats.analyze_avalanche(hd[k], cfg["samples"], alpha)
                 for k, r in enumerate(cfg["rounds"])}
    result = {
        "algo": cfg["algo"], "matrix": cfg["matrix"], "samples": cfg["samples"],
        "family": family, "alpha_family": cfg["alpha"], "alpha_per_round": alpha,
        "rounds": {str(r): v for r, v in per_round.items()},
        "saturation_round": stats.saturation_round(per_round),
        "avalanche": {str(r): v for r, v in avalanche.items()},
        "avalanche_saturation_round": stats.saturation_round(avalanche),
        "full_rounds": FULL_ROUNDS[cfg["algo"]],
    }
    (out / "stats.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


META_KEYS = ("algo", "matrix", "samples", "seed", "chunk", "rounds", "bit_order", "format")
FORMAT = 2          # 2: .npz chunks with SAC counts and Hamming distance histograms


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--algo", choices=("fsm", "aes"), required=True)
    ap.add_argument("--matrix", choices=("pt", "key"), required=True)
    ap.add_argument("--samples", type=int, default=PROTOCOL["samples"])
    ap.add_argument("--seed", type=int, default=PROTOCOL["seed"])
    ap.add_argument("--rounds", type=int, nargs="+", default=None,
                    help="rounds (default from protocol.json)")
    ap.add_argument("--results", type=Path, default=HERE / PROTOCOL["results"])
    ap.add_argument("--workers", type=int, default=1, help="0 = all cores")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass

    rounds = sorted(set(args.rounds or PROTOCOL["rounds"][args.algo]))
    if not all(1 <= r <= FULL_ROUNDS[args.algo] for r in rounds):
        sys.exit(f"rounds for {args.algo}: from 1 to {FULL_ROUNDS[args.algo]}")
    if args.algo == "aes":
        check_aes_rounds(rounds)
    cfg = {
        "algo": args.algo, "matrix": args.matrix, "samples": args.samples, "seed": args.seed,
        "chunk": PROTOCOL["chunk"], "rounds": rounds, "bit_order": PROTOCOL["bit_order"],
        "alpha": PROTOCOL["alpha"], "format": FORMAT,
        "family": PROTOCOL.get("family", "matrix"),
    }
    if cfg["chunk"] > np.iinfo(np.uint16).max:
        sys.exit("chunk in protocol.json is larger than 65535: the chunk counts do not fit into uint16")
    _init(cfg)

    out = args.results / f"{args.algo}_{args.matrix}"
    (out / "chunks").mkdir(parents=True, exist_ok=True)
    meta_path = out / "meta.json"
    if meta_path.exists():
        old = json.loads(meta_path.read_text(encoding="utf-8"))
        diff = [k for k in META_KEYS if old.get(k) != cfg[k]]
        if diff:
            sys.exit(f"{out}: the parameters do not match the saved ones ({', '.join(diff)}). "
                     f"Specify another --results folder or delete the old results.")
    else:
        meta = {k: cfg[k] for k in META_KEYS}
        meta.update({"started": datetime.now().isoformat(timespec="seconds"),
                     "python": platform.python_version(), "numpy": np.__version__})
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    n_chunks = -(-cfg["samples"] // cfg["chunk"])
    todo = [i for i in range(n_chunks) if not chunk_path(out, i).exists()]
    print(f"SAC {args.algo.upper()} {args.matrix.upper()}: N={cfg['samples']}, rounds {rounds}, "
          f"chunks {n_chunks}, remaining {len(todo)}")
    if todo:
        workers = os.cpu_count() if args.workers == 0 else max(1, args.workers)
        t0 = time.time()
        done = 0
        tasks = [(i, str(out)) for i in todo]
        if workers == 1:
            it = map(_task, tasks)
        else:
            pool = mp.Pool(workers, initializer=_init, initargs=(cfg,))
            it = pool.imap_unordered(_task, tasks)
        for _ in it:
            done += 1
            el = time.time() - t0
            eta = el / done * (len(todo) - done)
            print(f"\r  {done}/{len(todo)}  elapsed {el / 60:.1f} min, remaining ~{eta / 60:.1f} min",
                  end="", flush=True)
        print()
        if workers != 1:
            pool.close()
            pool.join()

    res = finalize(out, cfg)
    print(f"significance level: alpha = {res['alpha_family']} for "
          f"{'all rounds of the run' if res['family'] == 'run' else 'each round separately'} "
          f"(family = {res['family']})")
    print(f"{'round':>6} {'max|n-N/2|':>11} {'d*':>6} {'max|p-1/2|':>11} {'threshold':>9} {'rejected':>10} "
          f"{'|z|>3':>12}  result")
    for r, s in res["rounds"].items():
        testable = s["pass"] is not None
        d_crit = f"{s['critical_count_dev']:6.0f}" if testable else f"{'—':>6}"
        thr = f"{s['dev_threshold']:8.5f}" if testable else f"{'—':>8}"
        rej = s["cells_rejected"] if testable else "—"
        verdict = ("PASS" if s["pass"] else "FAIL") if testable else "—"
        print(f"{r:>6} {s['max_abs_dev'] * s['samples']:11.0f} {d_crit} "
              f"{s['max_abs_dev']:11.5f} {thr} {rej:>10} "
              f"{s['cells_over_3sigma']:>5}/{s['cells_over_3sigma_expected']:<6.1f}  {verdict}")
    if all(s["pass"] is None for s in res["rounds"].values()):
        print("SAC: too few samples, no deviation can be significant (descriptive values only)")
    else:
        print(f"SAC, saturation round: {res['saturation_round']}")
    print(f"\nAvalanche effect (ideal: mean {BLOCK_BITS / 2:.0f}, std {BLOCK_BITS ** 0.5 / 2:.3f})")
    print(f"{'round':>6} {'mean':>9} {'std':>9} {'min. p':>10} {'rejected bits':>14}  result")
    for r, a in res["avalanche"].items():
        verdict = "—" if a["pass"] is None else ("PASS" if a["pass"] else "FAIL")
        min_p = "—" if a["min_p"] is None else f"{a['min_p']:.2e}"
        rej = "—" if a["bits_rejected"] is None else a["bits_rejected"]
        print(f"{r:>6} {a['mean']:9.4f} {a['std']:9.4f} {min_p:>10} {rej:>14}  {verdict}")
    if all(a["pass"] is None for a in res["avalanche"].values()):
        print("avalanche effect: too few samples for the chi-square test (descriptive values only)")
    else:
        print(f"avalanche effect, saturation round: {res['avalanche_saturation_round']}")
    print(f"→ {out / 'stats.json'}")


if __name__ == "__main__":
    mp.freeze_support()
    main()
