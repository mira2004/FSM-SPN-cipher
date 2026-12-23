"""Statistical testing of one data category for the FSM cipher and AES-128.

Run from the repository root:
  python -m experiments.nist.run_category --category plaintext-avalanche --seed 2026
  python -m experiments.nist.run_category --category cbc-zero --seed 2026 --workers 0

Results: <out>/meta.json (parameters) and <out>/records.jsonl (one line per sequence and
algorithm: p-values of all checks, J, SHA-256 of the analysed stream). An interrupted run
resumes from the same place when called again with the same parameters.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import platform
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.nist import battery, datasets          # noqa: E402
from fsm_cipher import FSMCipher                         # noqa: E402
from fsm_cipher.cipher import ADD_ROUND_KEY              # noqa: E402
from reference.aes128 import AES128                      # noqa: E402

DEFAULT_RESULTS = ROOT / "experiments" / "nist" / "results"

_CTX: datasets.Context | None = None
_CFG: dict = {}


class _FSMRounds:
    """Output after round r of the full 8-round FSM cipher (state after AddRoundKey of round r).

    An intermediate round includes A_rho, as in the full cipher; r = 8 gives the ciphertext.
    """

    def __init__(self, cipher: FSMCipher, upto: int):
        self.cipher, self.upto = cipher, upto

    def encrypt_block(self, pt: bytes) -> bytes:
        trace: list = []
        ct = self.cipher.encrypt_block(pt, trace=trace)
        if self.upto == self.cipher.rounds:
            return ct
        for st in trace:
            if st.round == self.upto and st.stage == ADD_ROUND_KEY:
                return bytes(st.output)
        raise RuntimeError(f"no state after round {self.upto}")


class _AESRounds:
    def __init__(self, cipher: AES128, upto: int):
        self.cipher, self.upto = cipher, upto

    def encrypt_block(self, pt: bytes) -> bytes:
        return self.cipher.encrypt_rounds(pt, self.upto)


def make_fsm(key: bytes):
    c = FSMCipher(key)
    return _FSMRounds(c, _CFG["rounds"]) if _CFG.get("rounds") else c


def make_aes(key: bytes):
    c = AES128(key)
    return _AESRounds(c, _CFG["rounds"]) if _CFG.get("rounds") else c


FACTORIES = {"fsm": make_fsm, "aes": make_aes}


def _init(cfg: dict) -> None:
    global _CTX, _CFG
    _CFG = cfg
    _CTX = datasets.prepare(cfg["category"], cfg["seed"], cfg["sequences"], cfg["bit_order"])


def _task(item: tuple[int, str]) -> dict:
    idx, algo = item
    t0 = time.time()
    stream = datasets.build_stream(_CTX, idx, FACTORIES[algo])
    rec = {"idx": idx, "algorithm": algo, "bytes": len(stream), "sha256": hashlib.sha256(stream).hexdigest(),
           "sts": battery.STS_VERSION}
    if _CFG.get("save_streams"):
        d = Path(_CFG["out"]) / "streams" / algo
        d.mkdir(parents=True, exist_ok=True)
        (d / f"seq_{idx:03d}.bin").write_bytes(stream)
    if _CFG["mode"] != "none":
        res = battery.run_battery(battery.bytes_to_bits(stream), _CFG["mode"])
        rec.update(n=res["n"], J=res["J"], p=res["p"])
    rec["seconds"] = round(time.time() - t0, 2)
    return rec


def _read_records(records_path: Path) -> list[dict]:
    if not records_path.exists():
        return []
    return [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _versions() -> dict:
    out = {"python": platform.python_version(), "platform": platform.platform()}
    for mod in ("numpy", "scipy"):
        try:
            out[mod] = __import__(mod).__version__
        except Exception:
            out[mod] = None
    try:
        import subprocess
        out["git_commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                                           text=True, timeout=10).stdout.strip() or None
    except Exception:
        out["git_commit"] = None
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--category", required=True, choices=list(datasets.CATEGORIES))
    ap.add_argument("--seed", type=int, required=True, help="BBS generator seed (the seeds used in the article are in protocol.json, field seeds)")
    ap.add_argument("--sequences", type=int, default=None, help="sample size (default: according to the protocol)")
    ap.add_argument("--mode", choices=["full", "60", "none"], default="full",
                    help="full: 188 checks, 60: 60 checks, none: only generate the streams")
    ap.add_argument("--algorithms", default="fsm,aes")
    ap.add_argument("--workers", type=int, default=1, help="number of processes; 0 means the number of cores minus 1")
    ap.add_argument("--limit", type=int, default=None, help="process only the first N sequences (for checking)")
    ap.add_argument("--bit-order", choices=["msb", "lsb"], default="msb")
    ap.add_argument("--save-streams", action="store_true", help="save the analysed streams (.bin)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--rounds", type=int, default=None,
                    help="partial-round testing: output after round r of the full cipher (FSM: 1..8, AES-128: 1..10)")
    a = ap.parse_args()

    cat = datasets.CATEGORIES[a.category]
    sequences = a.sequences or cat.sequences
    algos = [s.strip() for s in a.algorithms.split(",") if s.strip()]
    if a.rounds is not None:
        limits = {"fsm": 8, "aes": 10}
        bad = [x for x in algos if not 1 <= a.rounds <= limits[x]]
        if bad:
            sys.exit(f"--rounds {a.rounds} is outside the allowed range for: {', '.join(bad)} (FSM 1..8, AES 1..10)")
    out = Path(a.out) if a.out else DEFAULT_RESULTS / f"{a.category}_seed{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    cfg = {"category": a.category, "seed": a.seed, "sequences": sequences, "mode": a.mode,
           "bit_order": a.bit_order, "save_streams": a.save_streams,
           "out": str(out), "bits_per_sequence": datasets.bits_per_sequence(a.category), "rounds": a.rounds}

    meta_path = out / "meta.json"
    meta = {**cfg, "algorithms": algos, "title": cat.title,
            "description": cat.description, "alpha": battery.ALPHA,
            "checks_per_sequence": len(battery.test_ids(a.mode)) if a.mode != "none" else 0,
            "fsm_rounds": 8, "aes_rounds": 10, "started": datetime.now().isoformat(timespec="seconds"),
            "environment": _versions(), "sts_version": battery.STS_VERSION}
    records_path = out / "records.jsonl"
    existing = _read_records(records_path)
    done = {(r["idx"], r["algorithm"]) for r in existing}
    n_seq = min(sequences, a.limit) if a.limit else sequences
    tasks = [(i, alg) for i in range(n_seq) for alg in algos if (i, alg) not in done]
    # 1) the folder parameters (meta.json) are checked BEFORE any decision to resume or to report "already done"
    old = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None
    if existing and old is None:
        sys.exit(f"{out} contains records.jsonl without meta.json: the run parameters cannot be checked. Specify another --out.")
    if old is not None:
        for k in ("category", "seed", "sequences", "mode", "bit_order", "rounds"):
            if old.get(k) != cfg[k]:
                sys.exit(f"{out} already contains results with a different parameter {k}={old.get(k)} "
                         f"(requested {cfg[k]}). Specify another --out.")
        old_bits = old.get("bits_per_sequence")
        if old_bits is not None and int(old_bits) != cfg["bits_per_sequence"]:
            sys.exit(f"{out} contains sequences of length {old_bits} bits, while the protocol requires {cfg['bits_per_sequence']}. "
                     f"Move the old results to another folder or specify another --out.")
    # 2) each record: length according to the protocol; one computation version in the whole folder, consistent with meta.json
    if existing:
        problems = battery.check_records(existing, cfg["bits_per_sequence"])
        if problems:
            sys.exit(f"{out}: " + "; ".join(problems) + ". Move the folder or specify another --out.")
        old_version = battery.record_version(existing[0])
        meta_version = old.get("sts_version", battery.LEGACY_VERSION)
        if meta_version != old_version:
            sys.exit(f"{out}: computation version in meta.json (\"{meta_version}\") does not match the records (\"{old_version}\").")
        if tasks and old_version != battery.STS_VERSION:
            sys.exit(f"{out}: records of STS computation version \"{old_version}\", but the current one is \"{battery.STS_VERSION}\". "
                     f"Resuming would mix p-values of different versions. Move the folder or specify another --out.")
        if not tasks:
            print(f"{cat.title} ({a.category}), seed={a.seed}: already done "
                  f"({len(existing)} records, computation version {old_version}).")
            return
    if old is not None:
        meta["started"] = old.get("started", meta["started"])
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    workers = (os.cpu_count() or 2) - 1 if a.workers == 0 else a.workers
    workers = max(1, min(workers, len(tasks) or 1))
    print(f"{cat.title} ({a.category}), seed={a.seed}, sequences {n_seq}, mode {a.mode}; "
          f"remaining tasks {len(tasks)}, processes {workers}")
    t0 = time.time()
    with open(records_path, "a", encoding="utf-8") as f:
        if workers == 1:
            _init(cfg)
            results = map(_task, tasks)
        else:
            pool = mp.get_context("spawn").Pool(workers, initializer=_init, initargs=(cfg,))
            results = pool.imap_unordered(_task, tasks, chunksize=1)
        for k, rec in enumerate(results, 1):
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if k == 1 or k % 10 == 0 or k == len(tasks):
                print(f"  {k}/{len(tasks)}  ({time.time() - t0:.0f} s)", flush=True)
        if workers > 1:
            pool.close()
            pool.join()
    meta["finished"] = datetime.now().isoformat(timespec="seconds")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Done: {records_path}")


if __name__ == "__main__":
    main()
