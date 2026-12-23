"""Partial-round testing following NISTIR 6483, Section 4.

  python -m experiments.nist.prt --workers 0           # all rounds + summary
  python -m experiments.nist.prt --summary-only        # summary only
  python -m experiments.nist.prt --seed 2027 --workers 0   # an additional run with another seed
  python -m experiments.nist.prt --seed 11 --sequences 300 --mode full --criterion soto2000 \
         --results experiments/nist/results_prt_soto300_r1-4 --workers 0   # as in NISTIR 6483

Evaluation criteria of a check:
  sp800-22: the proportion of passing sequences is at least p̂ − 3·sqrt(p̂α/m) (SP 800-22 Section 4.2.1, NISTIR 6390) and P_T ≥ 0.0001;
  soto2000: NISTIR 6483: a check is "suspicious" if P{X ≥ x} < 0.0001 for the number of rejected
             sequences X ~ Bin(m, α) or P_T < 0.0001; the round at which randomness is reached is
             the first round from which no check is suspicious.

The parameters are declared in protocol.json (section "prt") before the run: category, seed, mode, number of rounds.
For each round r, the output after round r of the FULL cipher is fed to the NIST SP 800-22 tests
(an intermediate round includes A_rho for FSM and MixColumns for AES-128; the last round gives the ciphertext):
FSM: rounds 1..8, AES-128: rounds 1..10, the same input data.

For each round and cipher, the checks that fail the proportion rule (SP 800-22, 3σ) and the uniformity
criterion P_T ≥ 0.0001 are counted, together with the expected number of proportion failures for an ideal generator E = Σ q(m).
"Round at which randomness is reached": the first round r from which, in ALL subsequent rounds,
the number of proportion failures does not exceed the upper 99% Poisson bound for E and there are no P_T failures.

Results: <results>/r<round>/<category>_seed<seed>/ (as for run_category) and
<results>/prt_summary/: prt_summary.csv, prt_summary.md, figures/prt_rounds.png and
figures/per_round/<algorithm>_round<r>.png: pass proportion for each check
(check index 1..N) with the SP 800-22 threshold for the output after round r.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scipy.stats import binom, poisson   # noqa: E402

from experiments.nist import battery, datasets                         # noqa: E402
from experiments.nist.summarize import analyse, load, min_passes       # noqa: E402

HERE = Path(__file__).resolve().parent


def q_fail(m: int, alpha: float) -> float:
    """Probability that an ideal generator fails the proportion rule with m sequences."""
    if m <= 0:
        return 0.0
    return float(binom.cdf(min_passes(m, alpha) - 1, m, 1 - alpha))
ALGOS = [("fsm", "FSM"), ("aes", "AES-128")]
LIMITS = {"fsm": 8, "aes": 10}


SOTO_LEVEL = 1e-4


def soto_max_rejected(m: int, alpha: float) -> int:
    """Largest number of rejected sequences for which P{X >= k} >= 0.0001 (NISTIR 6483)."""
    k = 0
    while k < m and binom.sf(k, m, alpha) >= SOTO_LEVEL:   # sf(k) = P{X >= k+1}
        k += 1
    return k


def apply_criterion(rows: list[dict], criterion: str, alpha: float) -> list[dict]:
    """Recomputes proportion_ok and min_required for the selected criterion (the P_T criterion does not change)."""
    if criterion == "sp800-22":
        return rows
    out = []
    for x in rows:
        x = dict(x)
        if x["m"]:
            kmax = soto_max_rejected(x["m"], alpha)
            x["min_required"] = x["m"] - kmax
            x["proportion_ok"] = (x["m"] - x["passed"]) <= kmax
            x["status"] = "PASS" if x["proportion_ok"] and x["uniformity_ok"] else "FAIL"
        out.append(x)
    return out


def q_fail_criterion(m: int, alpha: float, criterion: str) -> float:
    if criterion == "sp800-22":
        return q_fail(m, alpha)
    return float(binom.sf(soto_max_rejected(m, alpha), m, alpha)) if m else 0.0


def folder_for(results: Path, cfg: dict, r: int) -> Path:
    return results / f"r{r}" / f"{cfg['category']}_seed{cfg['seed']}"


def run_all(cfg: dict, proto: dict, results: Path, workers: int) -> None:
    max_r = max(LIMITS[a] for a, _ in ALGOS)
    for r in range(1, max_r + 1):
        algos = [a for a, _ in ALGOS if r <= LIMITS[a]]
        cmd = [sys.executable, "-m", "experiments.nist.run_category", "--category", cfg["category"],
               "--seed", str(cfg["seed"]), "--sequences", str(cfg["sequences"]),
               "--mode", cfg["mode"], "--bit-order", proto["bit_order"],
               "--algorithms", ",".join(algos), "--rounds", str(r), "--workers", str(workers),
               "--out", str(folder_for(results, cfg, r))]
        print("\n>>> round", r, ":", " ".join(cmd), flush=True)
        if subprocess.run(cmd, cwd=ROOT).returncode != 0:
            sys.exit(f"Round {r}: error.")


def summarize(cfg: dict, results: Path, alpha: float, pt_min: float) -> list[dict]:
    rows = []
    for r in range(1, max(LIMITS.values()) + 1):
        folder = folder_for(results, cfg, r)
        if not (folder / "records.jsonl").exists():
            continue
        meta, per_algo = load(folder)
        if (meta.get("rounds") != r or meta.get("category") != cfg["category"] or meta.get("seed") != cfg["seed"]
                or meta.get("sequences") != cfg["sequences"] or meta.get("mode") != cfg["mode"]):
            sys.exit(f"{folder}: meta.json does not match round {r} / category / seed.")
        for a, lbl in ALGOS:
            recs = per_algo.get(a, [])
            if r > LIMITS[a] or not recs:
                continue
            if len(recs) != meta["sequences"]:
                print(f"  round {r}, {lbl}: run not finished ({len(recs)}/{meta['sequences']}), skipped")
                continue
            res = apply_criterion(analyse(meta, recs, alpha, pt_min), cfg["criterion"], alpha)
            e = sum(q_fail_criterion(x["m"], alpha, cfg["criterion"]) for x in res)
            fp = sum(1 for x in res if not x["proportion_ok"])
            fu = sum(1 for x in res if not x["uniformity_ok"])
            fa = sum(1 for x in res if not (x["proportion_ok"] and x["uniformity_ok"]))
            ratios = [x["pass_ratio"] for x in res if x["pass_ratio"] is not None]
            pts = [x["P_T"] for x in res if x["P_T"] is not None]
            rows.append({"round": r, "algorithm": lbl, "sequences": meta["sequences"], "checks": len(res),
                         "proportion_failed": fp, "expected_proportion_failed": e,
                         "upper_99": int(poisson.ppf(0.99, e)), "uniformity_failed": fu, "failed_any": fa,
                         "min_pass_ratio": min(ratios) if ratios else None,
                         "min_P_T": min(pts) if pts else None,
                         "within_random_range": (fp == 0 if cfg["criterion"] == "soto2000"
                                                 else fp <= int(poisson.ppf(0.99, e))) and fu == 0,
                         "sts_version": battery.record_version(recs[0])})
    return rows


def randomness_round(rows: list[dict], lbl: str) -> int | None:
    own = sorted((x for x in rows if x["algorithm"] == lbl), key=lambda x: x["round"])
    for i, x in enumerate(own):
        if all(y["within_random_range"] for y in own[i:]):
            return x["round"]
    return None


def write_outputs(rows: list[dict], cfg: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "prt_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6g}" if isinstance(v, float) else v) for k, v in r.items()})
    title = datasets.CATEGORIES[cfg["category"]].title
    crit = ("criterion of NISTIR 6483 (Soto, Bassham 2000): a check is suspicious if P{X ≥ x} < 0.0001 or "
            "P_T < 0.0001; a round is random if there are no suspicious checks"
            if cfg["criterion"] == "soto2000" else
            "proportion failure: 3σ rule (SP 800-22 Section 4.2.1); randomness bound: upper 99% Poisson bound "
            "for the expected number of failures E")
    lines = [f"# NIST SP 800-22 partial-round testing: {title}, seed {cfg['seed']}, "
             f"{cfg['sequences']} sequences, mode {cfg['mode']}", "",
             f"Output after round r of the full cipher; α = 0.01; {crit}.", "",
             "| Round | Algorithm | Checks | Proportion failures | Expected E | 99% bound | P_T failures | "
             "Min. proportion | Min. P_T | Within random range |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        mr = "—" if r["min_pass_ratio"] is None else f"{r['min_pass_ratio']:.4f}"
        mp = "—" if r["min_P_T"] is None else f"{r['min_P_T']:.2e}"
        lines.append(f"| {r['round']} | {r['algorithm']} | {r['checks']} | {r['proportion_failed']} | "
                     f"{r['expected_proportion_failed']:.2f} | {r['upper_99']} | {r['uniformity_failed']} | "
                     f"{mr} | {mp} | {'yes' if r['within_random_range'] else 'NO'} |")
    lines.append("")
    for _a, lbl in ALGOS:
        rr = randomness_round(rows, lbl)
        lines.append(f"- {lbl}: results within the random range from round "
                     f"{rr if rr is not None else '— (not reached)'}.")
    (out / "prt_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def figure(rows: list[dict], cfg: dict, out: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed: figure not built")
        return
    from experiments.nist.summarize import _style
    _style()
    (out / "figures").mkdir(parents=True, exist_ok=True)
    colors = {"FSM": "#c0504d", "AES-128": "#2f5597"}
    markers = {"FSM": "s", "AES-128": "o"}
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    for _a, lbl in ALGOS:
        own = sorted((x for x in rows if x["algorithm"] == lbl), key=lambda x: x["round"])
        if not own:
            continue
        xs = [x["round"] for x in own]
        frac = [100 * x["failed_any"] / x["checks"] for x in own]
        ax.plot(xs, frac, "-" + markers[lbl], color=colors[lbl], ms=6, lw=1.4, label=lbl)
    ref = sorted((x for x in rows if x["algorithm"] == "AES-128"), key=lambda x: x["round"]) or rows
    ax.fill_between([x["round"] for x in ref], 0, [100 * x["upper_99"] / x["checks"] for x in ref],
                    color="0.88", label="range expected for a random generator (99%)")
    ax.set_yscale("symlog", linthresh=5)
    ax.set_xticks(range(1, max(x["round"] for x in rows) + 1))
    ax.set_xlabel("Number of rounds")
    ax.set_ylabel("Checks failed, %")
    ax.set_ylim(0, 100)
    ax.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    fig.savefig(out / "figures" / "prt_rounds.png", dpi=300)
    plt.close(fig)


def per_round_figures(cfg: dict, results: Path, out: Path, alpha: float, pt_min: float) -> None:
    """For each round and cipher: pass proportion for each check and the 3σ threshold."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    from experiments.nist.summarize import _style
    _style()
    figdir = out / "figures" / "per_round"
    figdir.mkdir(parents=True, exist_ok=True)
    colors = {"FSM": "#c0504d", "AES-128": "#2f5597"}
    names = {fam: name.replace(" Test", "") for fam, name in battery.FAMILIES}
    for r in range(1, max(LIMITS.values()) + 1):
        folder = folder_for(results, cfg, r)
        if not (folder / "records.jsonl").exists():
            continue
        meta, per_algo = load(folder)
        for a, lbl in ALGOS:
            recs = per_algo.get(a, [])
            if r > LIMITS[a] or len(recs) != meta["sequences"]:
                continue
            rows = apply_criterion(analyse(meta, recs, alpha, pt_min), cfg["criterion"], alpha)
            xs = list(range(1, len(rows) + 1))
            fig, ax = plt.subplots(figsize=(9, 4.2))
            # threshold for each check: Random Excursions have their own number of applicable sequences
            thr = [x["min_required"] / x["m"] if x["m"] else None for x in rows]
            tx, ty = [], []
            for i, t in zip(xs, thr):
                if t is not None:
                    tx += [i - 0.5, i + 0.5]
                    ty += [t, t]
            ax.plot(tx, ty, color="k", ls="--", lw=0.9,
                    label=("minimum pass proportion (NISTIR 6483, P ≥ 0.0001)" if cfg["criterion"] == "soto2000"
                           else "minimum pass proportion (NIST SP 800-22)"))
            ok = [(i, x["pass_ratio"]) for i, x in zip(xs, rows) if x["pass_ratio"] is not None and x["proportion_ok"]]
            bad = [(i, x["pass_ratio"]) for i, x in zip(xs, rows)
                   if x["pass_ratio"] is not None and not x["proportion_ok"]]
            ax.plot([i for i, _ in ok], [v for _, v in ok], "o", ms=3.5, color=colors[lbl], label=lbl)
            if bad:
                ax.plot([i for i, _ in bad], [v for _, v in bad], "x", ms=6, mew=1.6, color="crimson",
                        label="below the minimum")
            # boundaries of the test families: NIST test numbers labelled at the top
            fam_pos: dict[str, list[int]] = {}
            for i, x in zip(xs, rows):
                fam_pos.setdefault(x["family"], []).append(i)
            for fam, pos in fam_pos.items():
                if pos[0] > 1:
                    ax.axvline(pos[0] - 0.5, color="0.85", lw=0.6, zorder=0)
                ax.text((pos[0] + pos[-1]) / 2, 1.005, str(battery.TEST_NO[fam]), ha="center", va="bottom",
                        fontsize=7, color="0.35", transform=ax.get_xaxis_transform())
            ax.set_ylim(0, 1.02)
            ax.set_xlim(0.5, len(rows) + 0.5)
            ax.set_xlabel("Statistical test index")
            ax.set_ylabel("Pass proportion")
            ax.set_title(f"{lbl}: round {r} pass proportion by statistical test", pad=14)
            ax.legend(fontsize=8, loc="lower right")
            fig.text(0.5, 0.005, "Numbers above the plot: NIST SP 800-22 test number (" +
                     "; ".join(f"{battery.TEST_NO[f]} — {names[f]}" for f in fam_pos) + ")",
                     ha="center", fontsize=6, wrap=True)
            fig.tight_layout(rect=(0, 0.06, 1, 1))
            fig.savefig(figdir / f"{a}_round{r}.png", dpi=300)
            plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--summary-only", action="store_true")
    ap.add_argument("--results", default=None)
    ap.add_argument("--seed", type=int, default=None,
                    help="seed instead of the one declared in protocol.json (additional run)")
    ap.add_argument("--sequences", type=int, default=None, help="sample size (default: according to the protocol)")
    ap.add_argument("--mode", choices=["full", "60"], default=None, help="188 or 60 checks")
    ap.add_argument("--criterion", choices=["sp800-22", "soto2000"], default="sp800-22")
    a = ap.parse_args()
    proto = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
    cfg = proto.get("prt")
    if not cfg or not cfg.get("declared_on"):
        sys.exit('protocol.json has no "prt" section with declared_on.')
    results = Path(a.results) if a.results else HERE / cfg.get("results", "results_prt")
    cfg = {**cfg, "sequences": proto["sequences"][cfg["category"]], "criterion": a.criterion}
    over = {k: v for k, v in (("seed", a.seed), ("sequences", a.sequences), ("mode", a.mode)) if v is not None}
    extra = any(cfg[k] != v for k, v in over.items()) or a.criterion != "sp800-22"
    cfg.update(over)
    if extra:
        print(f"Additional PRT run: seed {cfg['seed']}, {cfg['sequences']} sequences, mode "
              f"{cfg['mode']}, criterion {cfg['criterion']}; check that it is recorded in protocol.json.", flush=True)
    print(f"PRT: {cfg['category']}, seed {cfg['seed']}, {cfg['sequences']} seq., mode {cfg['mode']}, "
          f"criterion {cfg['criterion']}, FSM 1–8, AES-128 1–10; "
          f"results: {results}", flush=True)
    if not a.summary_only:
        run_all(cfg, proto, results, a.workers)
    rows = summarize(cfg, results, proto["alpha"], proto["uniformity_threshold"])
    if not rows:
        sys.exit("No finished rounds.")
    out = results / (f"prt_summary_seed{cfg['seed']}_m{cfg['sequences']}_{cfg['mode']}_{cfg['criterion']}"
                     if extra else "prt_summary")
    write_outputs(rows, cfg, out)
    figure(rows, cfg, out)
    per_round_figures(cfg, results, out, proto["alpha"], proto["uniformity_threshold"])
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    print((out / "prt_summary.md").read_text(encoding="utf-8"))
    print(f"Summary: {out}")


if __name__ == "__main__":
    main()
