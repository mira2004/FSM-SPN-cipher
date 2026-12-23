"""SAC summary: tables (CSV, Excel, LaTeX) and figures.

  python -m experiments.sac.summarize
  python -m experiments.sac.summarize --results experiments\\sac\\results

Reads <results>/<algo>_<matrix>/stats.json and counts.npy and writes to <results>/summary/:
  sac_summary.csv, sac_summary.xlsx (if openpyxl is available), sac_table.tex,
  run_parameters.csv: the actual parameters of each series (also on the protocol sheet in Excel),
  avalanche_summary.csv, avalanche_per_bit.csv, avalanche_table.tex: the avalanche effect,
  figures/avalanche_rounds.png, figures/avalanche_hist_<algo>_<matrix>_r<r>.png,
  matrices/sac_<algo>_<matrix>_r<r>.csv: full matrices p_ij (row: input bit i, column: output bit j),
  figures/sac_<algo>_<matrix>_r<r>.png: heat maps of the deviations p - 1/2,
  figures/sac_rounds.png: max|z| by round with the threshold z*.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.sac import stats                        # noqa: E402

HERE = Path(__file__).resolve().parent
PROTOCOL = json.loads((HERE / "protocol.json").read_text(encoding="utf-8"))
ALGO_NAME = {"fsm": "FSM cipher", "aes": "AES-128"}
MATRIX_NAME = {"pt": "Plaintext", "key": "Key"}
COLUMNS = ["algorithm", "matrix", "round", "samples", "mean", "std", "std_expected", "min", "max",
           "max_abs_dev", "dev_threshold", "critical_count_dev", "cells_rejected", "result", "worst_cell",
           "worst_cell_p", "max_abs_z", "cells_over_3sigma", "cells_over_3sigma_expected", "ev_reference"]
RUN_COLUMNS = ["series", "seed", "samples", "rounds", "bit_order", "chunk", "started",
               "family", "alpha_family", "alpha_per_round", "sac_critical_count_dev", "sac_dev_threshold",
               "avalanche_p_threshold", "power_at_target_deviation", "target_deviation"]
AV_COLUMNS = ["algorithm", "perturbation", "round", "samples", "mean", "std", "ideal_mean", "ideal_std",
              "bit_mean_min", "bit_mean_max", "bit_std_min", "bit_std_max", "min_p", "p_threshold",
              "bits_rejected", "result"]


def _style() -> None:
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "axes.linewidth": 0.8,
        "legend.frameon": True,
        "legend.framealpha": 0.92,
        "legend.edgecolor": "0.8",
    })


def load(results: Path) -> list[dict]:
    runs = []
    for algo in ("fsm", "aes"):
        for matrix in ("pt", "key"):
            d = results / f"{algo}_{matrix}"
            if not (d / "stats.json").exists():
                continue
            st = json.loads((d / "stats.json").read_text(encoding="utf-8"))
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            st["counts"] = np.load(d / "counts.npy")
            st["meta"] = meta
            st["round_list"] = meta["rounds"]
            if (d / "hd_hist.npy").exists() and st.get("avalanche"):
                st["hd"] = np.load(d / "hd_hist.npy")
            else:                                     # run by a version without Hamming distance histograms
                st["hd"], st["avalanche"] = None, {}
                print(f"{d.name}: no Hamming distance histograms; "
                      f"only SAC goes into the summary")
            runs.append(st)
    if not runs:
        sys.exit(f"no finished SAC runs (stats.json) in {results}")
    return runs


def rows(runs: list[dict]) -> list[dict]:
    out = []
    for st in runs:
        for r, s in st["rounds"].items():
            row = {"algorithm": ALGO_NAME[st["algo"]], "matrix": MATRIX_NAME[st["matrix"]], "round": int(r),
                   "result": "n/a" if s["pass"] is None else ("PASS" if s["pass"] else "FAIL")}
            row.update({k: s[k] for k in COLUMNS if k in s})
            row["worst_cell"] = f"({s['worst_cell'][0]}, {s['worst_cell'][1]})"
            out.append(row)
    return out


def run_parameters(runs: list[dict]) -> list[dict]:
    """Actual parameters of each series: seed, N, rounds and FSM variant from meta.json;
    family, significance level and thresholds from stats.json."""
    target = PROTOCOL["power"]["target_deviation"]
    out = []
    for st in runs:
        meta = st["meta"]
        first = next(iter(st["rounds"].values()))
        av_first = next(iter(st["avalanche"].values()), {})
        alpha_round = st.get("alpha_per_round", first["alpha"])
        out.append({
            "series": f"{st['algo'].upper()} {st['matrix'].upper()}",
            "seed": meta["seed"],
            "samples": meta["samples"],
            "rounds": ", ".join(str(r) for r in meta["rounds"]),
            "bit_order": meta.get("bit_order", ""),
            "chunk": meta.get("chunk", ""),
            "started": meta.get("started", ""),
            "family": st.get("family", "matrix"),
            "alpha_family": st.get("alpha_family", first["alpha"]),
            "alpha_per_round": alpha_round,
            "sac_critical_count_dev": first["critical_count_dev"],
            "sac_dev_threshold": first["dev_threshold"],
            "avalanche_p_threshold": av_first.get("p_threshold", ""),
            "power_at_target_deviation": stats.power_exact(meta["samples"], target, alpha_round, first["cells"]),
            "target_deviation": target,
        })
    return out


def avalanche_rows(runs: list[dict]) -> list[dict]:
    out = []
    for st in runs:
        for r, a in st["avalanche"].items():
            row = {"algorithm": ALGO_NAME[st["algo"]], "perturbation": MATRIX_NAME[st["matrix"]], "round": int(r),
                   "result": "n/a" if a["pass"] is None else ("PASS" if a["pass"] else "FAIL")}
            row.update({k: a.get(k) for k in AV_COLUMNS if k not in row})
            out.append(row)
    return out


def write_avalanche(runs: list[dict], av_table: list[dict], out: Path) -> None:
    with open(out / "avalanche_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=AV_COLUMNS)
        w.writeheader()
        w.writerows(av_table)
    with open(out / "avalanche_per_bit.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["algorithm", "perturbation", "round", "input_bit", "mean", "std", "chi2_p"])
        for st in runs:
            for r, a in st["avalanche"].items():
                for i, (m, sd, pv) in enumerate(zip(a["bit_mean"], a["bit_std"], a["bit_chi2_p"])):
                    w.writerow([ALGO_NAME[st["algo"]], MATRIX_NAME[st["matrix"]], r, i, repr(m), repr(sd),
                                "" if pv is None else repr(pv)])
    lines = [r"\begin{tabular}{llrrrrrl}", r"\hline",
             r"Cipher & Perturbation & $r$ & Mean & Std. dev. & $\min p$ & Rejected bits & Result \\", r"\hline"]
    for row in av_table:
        min_p = "--" if row["min_p"] is None else f"{row['min_p']:.2e}"
        rej = "--" if row["bits_rejected"] is None else row["bits_rejected"]
        lines.append(f"{row['algorithm']} & {row['perturbation']} & {row['round']} & {row['mean']:.3f} & "
                     f"{row['std']:.3f} & {min_p} & {rej} & {row['result']} \\\\")
    lines += [r"\hline", r"\end{tabular}"]
    (out / "avalanche_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tables(table: list[dict], av_table: list[dict], params: list[dict], out: Path) -> None:
    with open(out / "sac_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(table)
    with open(out / "run_parameters.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=RUN_COLUMNS)
        w.writeheader()
        w.writerows(params)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = "SAC"
        ws.append(COLUMNS)
        for c in ws[1]:
            c.font = Font(bold=True)
        bad = PatternFill("solid", fgColor="F4CCCC")
        for row in table:
            ws.append([row[k] for k in COLUMNS])
            if row["result"] == "FAIL":
                for c in ws[ws.max_row]:
                    c.fill = bad
        wa = wb.create_sheet("avalanche")
        wa.append(AV_COLUMNS)
        for c in wa[1]:
            c.font = Font(bold=True)
        for row in av_table:
            wa.append([row[k] for k in AV_COLUMNS])
            if row["result"] == "FAIL":
                for c in wa[wa.max_row]:
                    c.fill = bad
        p = wb.create_sheet("protocol")
        p.append(["Actual parameters of the series (meta.json, stats.json)"])
        p["A1"].font = Font(bold=True)
        p.append(RUN_COLUMNS)
        for c in p[2]:
            c.font = Font(bold=True)
        for row in params:
            p.append([row[k] for k in RUN_COLUMNS])
        p.append([])
        p.append(["Methodology (protocol.json; seed and N of the series are in the table above)"])
        p.cell(row=p.max_row, column=1).font = Font(bold=True)
        for k in ("declared_on", "method", "family_note", "power", "criterion", "avalanche", "comparison", "note",
                  "amendments"):
            p.append([k, json.dumps(PROTOCOL[k], ensure_ascii=False) if not isinstance(PROTOCOL[k], str) else PROTOCOL[k]])
        try:
            wb.save(out / "sac_summary.xlsx")
        except PermissionError:
            print(f"file {out / 'sac_summary.xlsx'} is open in Excel: close it and try again")
    except ImportError:
        print("openpyxl is not installed: Excel file not created")

    lines = [r"\begin{tabular}{llrrrrrrl}", r"\hline",
             r"Cipher & Matrix & $r$ & Mean & Std. dev. & $\max|\hat p-\frac12|$ & Threshold & "
             r"Rejected cells & Result \\", r"\hline"]
    for row in table:
        thr = "--" if row["dev_threshold"] is None else f"{row['dev_threshold']:.5f}"
        rej = "--" if row["cells_rejected"] is None else row["cells_rejected"]
        lines.append(f"{row['algorithm']} & {row['matrix']} & {row['round']} & {row['mean']:.5f} & "
                     f"{row['std']:.5f} & {row['max_abs_dev']:.5f} & {thr} & "
                     f"{rej} & {row['result']} \\\\")
    lines += [r"\hline", r"\end{tabular}"]
    (out / "sac_table.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_matrices(runs: list[dict], out: Path) -> None:
    """Full matrices p_ij = n_ij / N in CSV: the first row and the first column are bit numbers."""
    out.mkdir(parents=True, exist_ok=True)
    for st in runs:
        n = st["samples"]
        for k, r in enumerate(st["round_list"]):
            counts = st["counts"][k]
            with open(out / f"sac_{st['algo']}_{st['matrix']}_r{r}.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow([f"i\\j (N={n})"] + list(range(counts.shape[1])))
                for i, row in enumerate(counts):
                    w.writerow([i] + [repr(int(c) / n) for c in row])


def heatmaps(runs: list[dict], fig_dir: Path) -> None:
    import matplotlib.pyplot as plt
    for st in runs:
        for k, r in enumerate(st["round_list"]):
            s = st["rounds"][str(r)]
            dev = st["counts"][k] / st["samples"] - 0.5
            lim = s["dev_threshold"] or 0.5              # criterion not applicable: full scale
            fig, ax = plt.subplots(figsize=(4.6, 4.0))
            im = ax.imshow(dev, cmap="RdBu_r", vmin=-lim, vmax=lim, interpolation="nearest", origin="upper")
            cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, extend="both")
            cb.set_label(r"$\hat p_{ij} - 1/2$")
            ax.set_xlabel("Output bit $j$")
            ax.set_ylabel("Input bit $i$" if st["matrix"] == "pt" else "Key bit $i$")
            ticks = [0, 32, 64, 96, 127]
            ax.set_xticks(ticks)
            ax.set_yticks(ticks)
            fig.savefig(fig_dir / f"sac_{st['algo']}_{st['matrix']}_r{r}.png", dpi=300, bbox_inches="tight")
            plt.close(fig)


def rounds_figure(runs: list[dict], fig_dir: Path) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.ticker import NullFormatter, ScalarFormatter
    algos = [a for a in ("fsm", "aes") if any(st["algo"] == a for st in runs)]
    fig, axes = plt.subplots(1, len(algos), figsize=(3.4 * len(algos), 3.0), squeeze=False, sharey=True)
    ymax = max(s["max_abs_dev"] for st in runs for s in st["rounds"].values())
    ymin = min(min(s["max_abs_dev"], s["dev_threshold"] or s["max_abs_dev"])
               for st in runs for s in st["rounds"].values())
    styles = {"pt": dict(marker="o", color="#2a6fb0", label="Plaintext SAC"),
              "key": dict(marker="s", color="#c2571a", label="Key SAC")}
    for ax, algo in zip(axes[0], algos):
        zs = None
        for st in runs:
            if st["algo"] != algo:
                continue
            rs = [int(r) for r in st["rounds"]]
            vals = [st["rounds"][str(r)]["max_abs_dev"] for r in rs]
            zs = st["rounds"][str(rs[0])]["dev_threshold"]
            ax.plot(range(len(rs)), vals, lw=1.6, ms=6, **styles[st["matrix"]])
            ax.set_xticks(range(len(rs)))
            ax.set_xticklabels([str(r) for r in rs])
        if zs is not None:
            ax.axhline(zs, color="0.35", lw=1.0, ls="--", label=f"Threshold ({zs:.5f})")
        ax.set_yscale("log")
        ax.set_yticks([t for t in (0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5) if ymin / 1.5 <= t <= 1.5 * ymax])
        ax.yaxis.set_major_formatter(ScalarFormatter())
        ax.yaxis.set_minor_formatter(NullFormatter())
        ax.set_xlabel("Round $r$")
        ax.set_title(ALGO_NAME[algo], fontsize=10)
        ax.grid(axis="y", color="0.9", lw=0.6)
    axes[0][0].set_ylabel(r"$\max_{i,j} |\hat p_{ij} - 1/2|$")
    handles, labels = {}, []
    for ax in axes[0]:
        for h, l in zip(*ax.get_legend_handles_labels()):
            if l not in handles:
                handles[l] = h
                labels.append(l)
    order = ["Plaintext SAC", "Key SAC"]
    labels = [l for l in order if l in labels] + [l for l in labels if l not in order]
    fig.legend([handles[l] for l in labels], labels, fontsize=8, loc="lower center",
               ncol=len(labels), bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(fig_dir / "sac_rounds.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


def avalanche_figures(runs: list[dict], fig_dir: Path) -> None:
    """avalanche_rounds.pdf/.png: mean and standard deviation of the Hamming distance by round
    (built from avalanche_summary.csv, see plot_avalanche.py);
    avalanche_hist_<algo>_<matrix>.png: histogram for the full cipher and Bin(B, 1/2)."""
    import matplotlib.pyplot as plt
    from scipy.stats import binom
    from experiments.sac import plot_avalanche
    runs = [st for st in runs if st["hd"] is not None]
    if not runs:
        return
    plot_avalanche.plot(fig_dir.parent / "avalanche_summary.csv", fig_dir)

    for st in runs:
        hist = st["hd"][-1].sum(axis=0)                 # the last round in the list is the full cipher
        r = st["round_list"][-1]
        bits = hist.size - 1
        h = np.arange(hist.size)
        freq = hist / hist.sum()
        pmf = binom.pmf(h, bits, 0.5)
        half = int(round(5 * bits ** 0.5 / 2))          # 5 standard deviations of Bin(bits, 1/2)
        lo, hi = bits // 2 - half, bits // 2 + half
        nz = np.nonzero(hist)[0]
        lo, hi = max(0, min(lo, nz.min())), min(bits, max(hi, nz.max()))
        fig, ax = plt.subplots(figsize=(4.6, 3.0))
        ax.bar(h[lo:hi + 1], freq[lo:hi + 1], width=0.8, color="#9bbfe0", edgecolor="none", label="Observed")
        ax.plot(h[lo:hi + 1], pmf[lo:hi + 1], color="0.15", lw=1.2, label=rf"$\mathrm{{Bin}}({bits}, 1/2)$")
        ax.set_xlabel("Hamming distance")
        ax.set_ylabel("Relative frequency")
        ax.legend(fontsize=8)
        fig.savefig(fig_dir / f"avalanche_hist_{st['algo']}_{st['matrix']}_r{r}.png", dpi=300, bbox_inches="tight")
        plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, default=HERE / PROTOCOL["results"])
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    runs = load(args.results)
    out = args.results / "summary"
    fig_dir = out / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    table = rows(runs)
    av_table = avalanche_rows(runs)
    params = run_parameters(runs)
    write_tables(table, av_table, params, out)
    write_avalanche(runs, av_table, out)
    write_matrices(runs, out / "matrices")
    try:
        _style()
        heatmaps(runs, fig_dir)
        rounds_figure(runs, fig_dir)
        avalanche_figures(runs, fig_dir)
    except ImportError:
        print("matplotlib is not installed: figures not created")
    for st in runs:
        print(f"{ALGO_NAME[st['algo']]:>10} {MATRIX_NAME[st['matrix']]:>9}: saturation round "
              f"SAC {'n/a' if st['saturation_round'] is None else st['saturation_round']}, avalanche effect "
              f"{'n/a' if st.get('avalanche_saturation_round') is None else st['avalanche_saturation_round']} "
              f"(of {st['full_rounds']})")
    print(f"→ {out}")


if __name__ == "__main__":
    main()
