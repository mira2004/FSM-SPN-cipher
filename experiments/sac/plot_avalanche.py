"""Figure of the avalanche effect by round from summary/avalanche_summary.csv.

  python -m experiments.sac.plot_avalanche
  python -m experiments.sac.plot_avalanche --csv experiments\\sac\\results_seed1\\summary\\avalanche_summary.csv

2x2 panels: columns are the FSM cipher (rounds 1–8) and AES-128 (rounds 1–10), rows are the mean (field mean)
and the standard deviation (field std) of the Hamming distance. Writes avalanche_rounds.pdf and avalanche_rounds.png
(300 dpi) to the figures folder next to the CSV.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
CIPHERS = [("FSM cipher", "FSM cipher", 8), ("AES-128", "AES-128", 10)]      # (value in the CSV, title, rounds)
PERTURBATIONS = [("Plaintext", dict(color="tab:blue", marker="o", label="Plaintext bit flipped")),
                 ("Key", dict(color="tab:orange", marker="s", label="Key bit flipped"))]
ROWS = [("mean", "Mean Hamming distance (bits)", (0.0, 70.0), 10.0, 64.0),
        ("std", "Standard deviation (bits)", (3.5, 8.5), 1.0, math.sqrt(32))]


def load(csv_path: Path) -> dict:
    data: dict = {}
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            series = data.setdefault((row["algorithm"], row["perturbation"]), {})
            series[int(row["round"])] = {"mean": float(row["mean"]), "std": float(row["std"])}
    return data


def plot(csv_path: Path, out_dir: Path, stem: str = "avalanche_rounds") -> list[Path]:
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from matplotlib.ticker import MultipleLocator, ScalarFormatter

    data = load(csv_path)
    fig, axes = plt.subplots(2, 2, figsize=(7.0, 5.4), sharex=True, sharey="row")
    for col, (algo, title, max_round) in enumerate(CIPHERS):
        for row, (field, ylabel, ylim, step, ideal) in enumerate(ROWS):
            ax = axes[row][col]
            for pert, style in PERTURBATIONS:
                series = data.get((algo, pert), {})
                rs = [r for r in sorted(series) if r <= max_round]
                ax.plot(rs, [series[r][field] for r in rs], lw=1.5, ms=5, **style)
            ax.axhline(ideal, color="0.5", lw=1.0, ls="--", zorder=0)
            ax.set_xlim(0.5, 10.5)
            ax.set_xticks(range(1, 11))
            ax.set_ylim(*ylim)
            ax.yaxis.set_major_locator(MultipleLocator(step))
            fmt = ScalarFormatter(useOffset=False)
            fmt.set_scientific(False)
            ax.yaxis.set_major_formatter(fmt)
            ax.grid(color="0.92", lw=0.6)
            if row == 0:
                ax.set_title(title, fontsize=10)
            if row == 1:
                ax.set_xlabel("Round")
            if col == 0:
                ax.set_ylabel(ylabel)
    handles = [Line2D([], [], lw=1.5, ms=5, **style) for _, style in PERTURBATIONS]
    handles.append(Line2D([], [], color="0.5", lw=1.0, ls="--",
                          label=r"Ideal value (64 bits; $\sqrt{32} \approx 5.657$ bits)"))
    fig.legend(handles=handles, loc="lower center", ncol=3, fontsize=8, bbox_to_anchor=(0.5, 0.0))
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"{stem}.pdf", out_dir / f"{stem}.png"]
    for p in paths:
        fig.savefig(p, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return paths


def main() -> None:
    protocol = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
    default_csv = HERE / protocol["results"] / "summary" / "avalanche_summary.csv"
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", type=Path, default=default_csv)
    ap.add_argument("--out", type=Path, default=None, help="output folder for the figures (default <csv>/../figures)")
    args = ap.parse_args()
    try:
        from experiments.sac.summarize import _style
        _style()
    except Exception:
        pass
    for p in plot(args.csv, args.out or args.csv.parent / "figures"):
        print(p)


if __name__ == "__main__":
    main()
