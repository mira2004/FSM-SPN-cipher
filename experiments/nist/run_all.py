"""Full run of the 9 categories according to protocol.json and construction of the summary.

  python -m experiments.nist.run_all --workers 0

The BBS seed of each category is taken from the "seeds" field of protocol.json
(the seeds of the runs reported in the article); --seed sets one seed for all categories.
Each category is run as a separate process and resumes from where it stopped after an interruption.
The NIST mode of a category is taken from the "modes" field (full: 188 checks, 60: 60 checks), otherwise from "mode".
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--only", default=None, help="comma-separated: run only these categories")
    ap.add_argument("--results", default=str(HERE / "results"))
    ap.add_argument("--seed", type=int, default=None, help="one seed for all categories instead of the seeds field")
    a = ap.parse_args()

    proto = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
    seeds = {c: (a.seed if a.seed is not None else int(proto["seeds"][c])) for c in proto["categories"]}
    cats = proto["categories"]
    if a.only:
        wanted = [c.strip() for c in a.only.split(",")]
        cats = [c for c in cats if c in wanted]
    results = Path(a.results)
    for c in cats:
        seed = seeds[c]
        out = results / f"{c}_seed{seed}"
        cmd = [sys.executable, "-m", "experiments.nist.run_category", "--category", c, "--seed", str(seed),
               "--sequences", str(proto["sequences"][c]), "--mode", proto.get("modes", {}).get(c, proto["mode"]),
               "--bit-order", proto["bit_order"],
               "--workers", str(a.workers), "--out", str(out)]
        print("\n>>>", " ".join(cmd), flush=True)
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode != 0:
            sys.exit(f"Category {c} finished with an error (code {r.returncode}).")
    for seed in sorted({seeds[c] for c in cats}):
        subprocess.run([sys.executable, "-m", "experiments.nist.summarize", "--results", str(results),
                        "--seed", str(seed)], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
