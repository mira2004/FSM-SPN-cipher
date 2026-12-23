"""Summary of the statistical testing results (second-level analysis of NIST SP 800-22, Section 4.2).

  python -m experiments.nist.summarize --seed 2026

For each category, algorithm and check, the following are computed:
  * the proportion of sequences with p-value >= alpha and the minimum acceptable number of passing sequences:
    ceil((p̂ - 3·sqrt(p̂·alpha/m))·m), p̂ = 1 - alpha;
  * P_T, the p-value of the uniformity of the p-value distribution over 10 bins:
    P_T = igamc(9/2, χ²/2); the distribution is considered uniform if P_T >= 0.0001
    (computed for m >= 55, as in NIST STS);
  * for Random Excursions (Variant), only sequences with J >= max(0.005·sqrt(n), 500) are used.

The results are written to <results>/summary_seed<seed>/:
  tests_<category>.csv   all checks (188 or 60) for FSM and AES;
  families.csv            by the 15 test families: number of checks, failures, minimum proportion and minimum P_T;
  overview.csv / overview.md  summary by category and the full list of deviations;
  summary_seed<seed>.xlsx all tables in one Excel file (if openpyxl is installed);
  figures/*.png           heat maps of the minimum P_T and pass proportion, histograms of P-values with
                          the theoretical uniform level and histograms of the number of passing sequences
                          with the theoretical binomial curve (if matplotlib is installed).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scipy.special import gammaincc            # noqa: E402

from experiments.nist import battery, datasets  # noqa: E402

ALGOS = [("fsm", "FSM"), ("aes", "AES-128")]
SHOW_SUPTITLE = False   # figure titles are omitted (captions are given in the article)


def cat_title(meta: dict) -> str:
    return meta["title"]


def _suptitle(fig, text: str, **kw) -> None:
    """Overall figure title, drawn only if SHOW_SUPTITLE is True."""
    if SHOW_SUPTITLE:
        fig.suptitle(text, **kw)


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
UNIFORMITY_MIN_SAMPLE = 55


def min_passes(m: int, alpha: float) -> int:
    p_hat = 1 - alpha
    return math.ceil((p_hat - 3 * math.sqrt(p_hat * alpha / m)) * m)


def uniformity_pt(pvals: list[float]) -> float | None:
    m = len(pvals)
    if m < UNIFORMITY_MIN_SAMPLE:
        return None
    bins = [0] * 10
    for v in pvals:
        bins[min(9, int(v * 10))] += 1
    e = m / 10
    chi2 = sum((b - e) ** 2 / e for b in bins)
    return float(gammaincc(9 / 2, chi2 / 2))


def load(folder: Path) -> tuple[dict, dict[str, list[dict]]]:
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    recs: dict[str, dict[int, dict]] = {}
    for line in (folder / "records.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if "p" in r:
                recs.setdefault(r["algorithm"], {})[r["idx"]] = r
    per_algo = {a: [v[i] for i in sorted(v)] for a, v in recs.items()}
    all_recs = [r for v in per_algo.values() for r in v]
    problems = battery.check_records(all_recs)
    if problems:
        sys.exit(f"{folder}: " + "; ".join(problems) + ". Such results cannot be summarized together.")
    if all_recs:
        want = datasets.bits_per_sequence(meta["category"])
        got = battery.record_bits(all_recs[0])
        meta = {**meta, "sts_version": battery.record_version(all_recs[0]), "bits_per_sequence": got}
        if got != want:
            print(f"  warning: {folder.name}: length {got} bits, the current protocol requires {want} bits")
    return meta, per_algo


def analyse(meta: dict, records: list[dict], alpha: float, pt_min: float) -> list[dict]:
    rows = []
    applicable = [r for r in records if battery.re_applicable(r["J"], r["n"])]
    for tid in battery.test_ids(meta["mode"]):
        fam = battery.family_of(tid)
        sample = applicable if fam in battery.RE_FAMILIES else records
        pv = [r["p"][tid] for r in sample if tid in r["p"]]
        m = len(pv)
        passed = sum(1 for v in pv if v >= alpha)
        need = min_passes(m, alpha) if m else 0
        pt = uniformity_pt(pv)
        prop_ok = m > 0 and passed >= need
        unif_ok = pt is None or pt >= pt_min
        rows.append({"test_id": tid, "family": fam, "m": m, "passed": passed, "min_required": need,
                     "pass_ratio": passed / m if m else None, "proportion_ok": prop_ok,
                     "P_T": pt, "uniformity_ok": unif_ok, "status": "PASS" if prop_ok and unif_ok else "FAIL"})
    return rows


def _fmt(v, nd=6):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "NO"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default=str(Path(__file__).resolve().parent / "results"))
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--alpha", type=float, default=0.01)
    ap.add_argument("--uniformity-threshold", type=float, default=0.0001)
    a = ap.parse_args()

    results = Path(a.results)
    out = results / f"summary_seed{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    order = list(datasets.CATEGORIES)
    # only folders named exactly "<category>_seed<seed>": copies such as "cbc-zero_seed13_copy" or
    # "old_cbc-zero_seed13" are not counted as runs; each category at most once
    folders = [results / f"{c}_seed{a.seed}" for c in order]
    folders = [p for p in folders if (p / "records.jsonl").exists()]
    for p in results.glob(f"*_seed{a.seed}*"):
        if p.is_dir() and p not in folders and not p.name.startswith("summary_"):
            print(f"  skipped folder with a nonstandard name: {p.name}")
    if not folders:
        sys.exit(f"No results *_seed{a.seed} in {results}")

    overview, fam_rows, failures, heat, cats_data = [], [], [], {}, []
    for folder in folders:
        meta, recs = load(folder)
        cat = meta["category"]
        if f"{cat}_seed{meta.get('seed')}" != folder.name:
            sys.exit(f"{folder.name}: meta.json refers to {cat}, seed={meta.get('seed')}; the folder name does not match.")
        per_algo = {alg: analyse(meta, recs.get(alg, []), a.alpha, a.uniformity_threshold) for alg, _ in ALGOS}
        cats_data.append((meta, per_algo, recs))

        with open(out / f"tests_{cat}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            head = ["Test no.", "test_id", "family"]
            for _, lbl in ALGOS:
                head += [f"{lbl} m", f"{lbl} passed", f"{lbl} min. required", f"{lbl} proportion",
                         f"{lbl} P_T", f"{lbl} result"]
            w.writerow(head)
            for i, tid in enumerate(battery.test_ids(meta["mode"])):
                row = [battery.test_no(tid), tid, battery.family_of(tid)]
                for alg, _ in ALGOS:
                    r = per_algo[alg][i]
                    row += [r["m"], r["passed"], r["min_required"], _fmt(r["pass_ratio"], 4), _fmt(r["P_T"]),
                            r["status"]]
                w.writerow(row)

        for alg, lbl in ALGOS:
            rows = per_algo[alg]
            recs_a = recs.get(alg, [])
            if not recs_a:
                continue
            n_app = sum(1 for r in recs_a if battery.re_applicable(r["J"], r["n"]))
            overview.append({
                "category": cat, "title": meta["title"], "algorithm": lbl, "sequences": len(recs_a),
                "expected_sequences": meta["sequences"], "checks": len(rows),
                "min_required_main": min_passes(len(recs_a), a.alpha),
                "proportion_failed": sum(1 for r in rows if not r["proportion_ok"]),
                "uniformity_failed": sum(1 for r in rows if not r["uniformity_ok"]),
                "re_applicable": n_app,
                "min_pass_ratio": min(r["pass_ratio"] for r in rows if r["pass_ratio"] is not None),
                "min_P_T": min((r["P_T"] for r in rows if r["P_T"] is not None), default=None),
            })
            for fam, _title in battery.FAMILIES:
                fr = [r for r in rows if r["family"] == fam]
                pts = [(r["P_T"], r["test_id"]) for r in fr if r["P_T"] is not None]
                ratios = [(r["pass_ratio"], r["test_id"]) for r in fr if r["pass_ratio"] is not None]
                min_pt = min(pts) if pts else (None, None)
                min_ratio = min(ratios) if ratios else (None, None)
                fam_rows.append({"category": cat, "algorithm": lbl, "test_no": battery.TEST_NO[fam], "family": fam,
                                 "checks": len(fr),
                                 "proportion_failed": sum(1 for r in fr if not r["proportion_ok"]),
                                 "uniformity_failed": sum(1 for r in fr if not r["uniformity_ok"]),
                                 "min_pass_ratio": min_ratio[0], "min_pass_ratio_test": min_ratio[1],
                                 "min_P_T": min_pt[0], "min_P_T_test": min_pt[1]})
                heat[(lbl, cat, fam)] = (min_pt[0], min_ratio[0])
            for r in rows:
                if r["status"] == "FAIL":
                    failures.append({"category": cat, "algorithm": lbl, "test_no": battery.test_no(r["test_id"]), **r})

    def write_csv(path: Path, rows: list[dict]) -> None:
        if not rows:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=";")
            w.writeheader()
            for r in rows:
                w.writerow({k: (_fmt(v) if isinstance(v, (float, bool)) or v is None else v) for k, v in r.items()})

    write_csv(out / "overview.csv", overview)
    write_csv(out / "families.csv", fam_rows)
    write_csv(out / "failures.csv", failures)

    md = [f"# NIST SP 800-22 statistical testing: FSM and AES-128 (seed = {a.seed})", "",
          f"α = {a.alpha}; uniformity: P_T ≥ {a.uniformity_threshold}; "
          "Random Excursions (Variant): only sequences with J ≥ max(0.005·√n, 500).", "",
          "| Category | Algorithm | m | Checks | Proportion failures | P_T failures | Min. proportion | Min. P_T | RE applicable |",
          "|---|---|---|---|---|---|---|---|---|"]
    for o in overview:
        md.append(f"| {o['title']} | {o['algorithm']} | {o['sequences']} | {o['checks']} | "
                  f"{o['proportion_failed']} | {o['uniformity_failed']} | {_fmt(o['min_pass_ratio'], 4)} | "
                  f"{_fmt(o['min_P_T'])} | {o['re_applicable']}/{o['sequences']} |")
    md += ["", "## All deviations", ""]
    if failures:
        md += ["| Category | Algorithm | Test no. | Check | Passed / m (min.) | P_T |", "|---|---|---|---|---|---|"]
        for r in failures:
            md.append(f"| {r['category']} | {r['algorithm']} | {r['test_no']} | {r['test_id']} | "
                      f"{r['passed']}/{r['m']} ({r['min_required']}) | {_fmt(r['P_T'])} |")
    else:
        md.append("No deviations.")
    incomplete = [o for o in overview if o["sequences"] != o["expected_sequences"]]
    if incomplete:
        md += ["", "**Warning:** incomplete samples: " + ", ".join(
            f"{o['category']}/{o['algorithm']} ({o['sequences']} of {o['expected_sequences']})" for o in incomplete)]
    (out / "overview.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    _excel(out, a, overview, fam_rows, failures, cats_data)
    _figures(out, heat, [f.name.rsplit("_seed", 1)[0] for f in folders])
    _histograms(out, cats_data, a.alpha)
    _overview_figure(out, cats_data, overview, a.alpha)
    _pass_ratio_figures(out, cats_data, a.alpha)
    print("\n".join(md))
    print(f"\nSummary: {out}")


def _figures(out: Path, heat: dict, cats: list[str]) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        print("matplotlib is not installed; figures were not built.")
        return
    figdir = out / "figures"
    figdir.mkdir(exist_ok=True)
    fams = [f for f, _ in battery.FAMILIES]
    _style()
    for which, idx, title, vmin in (("min_PT", 0, "minimum $P_T$", None),
                                    ("min_ratio", 1, "minimum proportion of passing sequences", 0.95)):
        fig, axes = plt.subplots(1, len(ALGOS), figsize=(7 * len(ALGOS), 6), sharey=True)
        for ax, (_, lbl) in zip(axes, ALGOS):
            data = [[(heat.get((lbl, c, f), (None, None))[idx]) for c in cats] for f in fams]
            vals = [[(v if v is not None else float("nan")) for v in row] for row in data]
            im = ax.imshow(vals, aspect="auto", cmap="viridis", vmin=vmin if vmin else 0, vmax=1)
            ax.set_xticks(range(len(cats)), [(datasets.CATEGORIES[c].title)
                                             for c in cats], rotation=60, ha="right", fontsize=8)
            ax.set_yticks(range(len(fams)), [f"{battery.TEST_NO[f]}. {f}" for f in fams], fontsize=8)
            ax.set_title(f"{lbl}: {title}")
            for i, row in enumerate(data):
                for j, v in enumerate(row):
                    if v is not None:
                        ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=6,
                                color="white" if v < (0.5 if not vmin else 0.975) else "black")
        fig.colorbar(im, ax=axes, shrink=0.7)
        fig.savefig(figdir / f"heatmap_{which}.png", dpi=200, bbox_inches="tight")
        plt.close(fig)


# --------------------------------------------------------------------------
# Excel
_RU_OVERVIEW = {
    "category": "Category (key)", "title": "Category", "algorithm": "Algorithm", "sequences": "m",
    "expected_sequences": "m (protocol)", "checks": "Checks", "min_required_main": "Min. passing (m)",
    "proportion_failed": "Proportion failures", "uniformity_failed": "P_T failures",
    "re_applicable": "RE applicable (J ≥ 500)", "min_pass_ratio": "Min. proportion", "min_P_T": "Min. P_T",
}
_RU_FAMILY = {
    "category": "Category", "algorithm": "Algorithm", "test_no": "Test no.", "family": "Test family",
    "checks": "Checks",
    "proportion_failed": "Proportion failures", "uniformity_failed": "P_T failures",
    "min_pass_ratio": "Min. proportion", "min_pass_ratio_test": "Check (min. proportion)",
    "min_P_T": "Min. P_T", "min_P_T_test": "Check (min. P_T)",
}
_RU_FAIL = {
    "category": "Category", "algorithm": "Algorithm", "test_no": "Test no.", "test_id": "Check", "family": "Family", "m": "m",
    "passed": "Passed", "min_required": "Min. required", "pass_ratio": "Proportion", "proportion_ok": "Proportion OK",
    "P_T": "P_T", "uniformity_ok": "Uniformity OK", "status": "Result",
}


def _excel(out: Path, a, overview: list[dict], fam_rows: list[dict], failures: list[dict], cats_data: list) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except Exception:
        print("openpyxl is not installed; the Excel file was not built (pip install openpyxl).")
        return
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DDE7F5")
    bad_fill = PatternFill("solid", fgColor="F8D7DA")
    ok_fill = PatternFill("solid", fgColor="E3F4E6")
    wrap = Alignment(wrap_text=True, vertical="center")

    def put_table(ws, rows: list[list], widths: list[int] | None = None, bad_col: int | None = None,
                  bad_value=None, start_row: int = 1) -> None:
        for r_i, row in enumerate(rows, start_row):
            for c_i, v in enumerate(row, 1):
                cell = ws.cell(row=r_i, column=c_i, value=v)
                if r_i == start_row:
                    cell.font, cell.fill, cell.alignment = bold, head_fill, wrap
        if bad_col is not None:
            for r_i, row in enumerate(rows[1:], start_row + 1):
                if row[bad_col] == bad_value or (callable(bad_value) and bad_value(row)):
                    for c_i in range(1, len(row) + 1):
                        ws.cell(row=r_i, column=c_i).fill = bad_fill
        ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
        for c_i in range(1, (len(rows[0]) if rows else 0) + 1):
            w = (widths[c_i - 1] if widths and c_i - 1 < len(widths) else
                 min(45, max(10, max(len(str(r[c_i - 1])) for r in rows if c_i - 1 < len(r)) + 2)))
            ws.column_dimensions[get_column_letter(c_i)].width = w

    def val(v):
        if isinstance(v, bool):
            return "yes" if v else "NO"
        if isinstance(v, float):
            return round(v, 6)
        return "—" if v is None else v

    wb = Workbook()
    ws = wb.active
    ws.title = "Protocol"
    meta0 = cats_data[0][0] if cats_data else {}
    env = meta0.get("environment", {})
    info = [["Parameter", "Value"],
            ["seed", a.seed], ["NIST mode", "; ".join(sorted({f"{m.get('mode')} ({m.get('checks_per_sequence')} checks)"
                                                              for m, _p, _r in cats_data})) + "; see the categories below"],
            ["FSM / AES rounds", f"{meta0.get('fsm_rounds')} / {meta0.get('aes_rounds')}"],
            ["α", a.alpha], ["Uniformity threshold P_T", a.uniformity_threshold],
            ["Pass proportion", "ceil((p̂ − 3·sqrt(p̂·α/m))·m), p̂ = 1 − α"],
            ["Random Excursions", "only sequences with J ≥ max(0.005·√n, 500)"],
            ["git commit", env.get("git_commit")], ["Python / NumPy / SciPy",
             f"{env.get('python')} / {env.get('numpy')} / {env.get('scipy')}"], ["Platform", env.get("platform")]]
    for meta, _pa, _r in cats_data:
        info.append([f"Category: {meta['title']}", f"m = {meta['sequences']}; mode {meta.get('mode')} "
                     f"({meta.get('checks_per_sequence')} checks); run {meta.get('started')} to "
                     f"{meta.get('finished', 'not finished')}"])
    put_table(ws, info, widths=[34, 90])

    ws = wb.create_sheet("Overview")
    keys = list(_RU_OVERVIEW)
    rows = [[_RU_OVERVIEW[k] for k in keys]] + [[val(o[k]) for k in keys] for o in overview]
    put_table(ws, rows, bad_col=0, bad_value=lambda r: (r[7] not in (0, "—")) or (r[8] not in (0, "—")))

    ws = wb.create_sheet("Families")
    keys = list(_RU_FAMILY)
    rows = [[_RU_FAMILY[k] for k in keys]] + [[val(o[k]) for k in keys] for o in fam_rows]
    put_table(ws, rows, bad_col=0, bad_value=lambda r: (r[5] not in (0, "—")) or (r[6] not in (0, "—")))

    ws = wb.create_sheet("Deviations")
    keys = list(_RU_FAIL)
    if failures:
        rows = [[_RU_FAIL[k] for k in keys]] + [[val(o[k]) for k in keys] for o in failures]
        put_table(ws, rows)
    else:
        put_table(ws, [["No deviations"]], widths=[30])

    for meta, per_algo, _recs in cats_data:
        ws = wb.create_sheet(meta["category"][:31])
        head = ["Test no.", "Check", "Family"]
        for _, lbl in ALGOS:
            head += [f"{lbl}: m", f"{lbl}: passed", f"{lbl}: min.", f"{lbl}: proportion", f"{lbl}: P_T", f"{lbl}: result"]
        rows = [head]
        for i, tid in enumerate(battery.test_ids(meta["mode"])):
            row = [battery.test_no(tid), tid, battery.family_of(tid)]
            for alg, _ in ALGOS:
                r = per_algo[alg][i]
                row += [r["m"], r["passed"], r["min_required"], val(r["pass_ratio"]), val(r["P_T"]), r["status"]]
            rows.append(row)
        put_table(ws, rows, widths=[8, 34, 24] + [9, 9, 9, 10, 11, 8] * len(ALGOS))
        for r_i, row in enumerate(rows[1:], 2):
            for k in range(len(ALGOS)):
                c = 3 + 6 * k + 6
                ws.cell(row=r_i, column=c).fill = bad_fill if row[c - 1] == "FAIL" else ok_fill
    path = out / f"summary_seed{a.seed}.xlsx"
    wb.save(path)
    print(f"Excel: {path}")


# --------------------------------------------------------------------------
# Histograms with theoretical curves
def _histograms(out: Path, cats_data: list, alpha: float) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        from scipy.stats import binom
    except Exception:
        print("matplotlib is not installed; histograms were not built.")
        return
    _style()
    figdir = out / "figures"
    figdir.mkdir(exist_ok=True)
    colors = {"FSM": "#1f6feb", "AES-128": "#e8833a"}
    edges = np.linspace(0, 1, 11)
    for meta, per_algo, recs in cats_data:
        cat, title = meta["category"], cat_title(meta)
        ids = battery.test_ids(meta["mode"])

        # 1) Distribution of P-values over 10 bins for each family and the theoretical uniform level
        fams = [f for f, _ in battery.FAMILIES]
        fig, axes = plt.subplots(3, 5, figsize=(20, 11), sharey=True)
        for ax, fam in zip(axes.flat, fams):
            fam_ids = [t for t in ids if battery.family_of(t) == fam]
            width = 0.045
            n_max = 0
            counts_n = []
            for k, (alg, lbl) in enumerate(ALGOS):
                rs = recs.get(alg, [])
                if fam in battery.RE_FAMILIES:
                    rs = [r for r in rs if battery.re_applicable(r["J"], r["n"])]
                pv = [r["p"][t] for r in rs for t in fam_ids if t in r["p"]]
                if not pv:
                    continue
                n_max = max(n_max, len(pv))
                counts_n.append((lbl, len(pv)))
                h, _ = np.histogram(np.clip(pv, 0, 1 - 1e-12), bins=edges)
                ax.bar(edges[:-1] + 0.05 + (k - 0.5) * width, h / len(pv), width=width, color=colors[lbl],
                       alpha=0.85, label=f"{lbl} (N = {len(pv)})")
            if n_max:
                band = 2.576 * np.sqrt(0.1 * 0.9 / n_max)
                ax.axhline(0.1, color="black", lw=1.2, label="theoretical (uniform): 0.1")
                ax.axhspan(0.1 - band, 0.1 + band, color="grey", alpha=0.18, label="99% confidence band")
            ax.set_title(f"{battery.TEST_NO[fam]}. {fam}", fontsize=10)
            ax.set_xticks(np.linspace(0, 1, 6))
            ax.tick_params(labelsize=8)
            ax.text(0.98, 0.95, "\n".join(f"{lbl}: N = {n}" for lbl, n in counts_n), transform=ax.transAxes,
                    ha="right", va="top", fontsize=7)
        handles, labels = axes.flat[0].get_legend_handles_labels()
        labels = [l.split(" (N")[0] for l in labels]
        fig.legend(handles, labels, loc="upper center", ncol=4, fontsize=10, bbox_to_anchor=(0.5, 0.955))
        fig.supxlabel("P-value (10 bins)")
        fig.supylabel("Relative frequency")
        _suptitle(fig, f"{title}: distribution of P-values by NIST test family", fontsize=14)
        _per_test_figures(figdir / cat, meta, per_algo, recs, ids, colors, edges)
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        fig.savefig(figdir / f"pvalue_hist_{cat}.png", dpi=200)
        plt.close(fig)

        # 2) Number of passing sequences per check and the theoretical binomial curve B(m, 1 - alpha)
        fig, ax = plt.subplots(figsize=(10, 6))
        m_main = None
        for k, (alg, lbl) in enumerate(ALGOS):
            rows = [r for r in per_algo.get(alg, []) if r["family"] not in battery.RE_FAMILIES and r["m"]]
            if not rows:
                continue
            m = rows[0]["m"]
            m_main = m
            counts = np.array([r["passed"] for r in rows])
            ks = np.arange(counts.min() - 1, m + 1)
            h = [(counts == v).sum() for v in ks]
            ax.bar(ks + (k - 0.5) * 0.4, h, width=0.4, color=colors[lbl], alpha=0.85,
                   label=f"{lbl} ({len(rows)} checks)")
        if m_main:
            n_checks = len([t for t in ids if battery.family_of(t) not in battery.RE_FAMILIES])
            ks = np.arange(int(m_main * 0.95), m_main + 1)
            ax.plot(ks, n_checks * binom.pmf(ks, m_main, 1 - alpha), "k-o", ms=3, lw=1.3,
                    label=f"theoretical: {n_checks}·Bin({m_main}, {1 - alpha:.2f})")
            thr = min_passes(m_main, alpha)
            ax.axvline(thr - 0.5, color="crimson", ls="--", lw=1.2, label=f"NIST acceptance threshold: ≥ {thr} of {m_main}")
            ax.set_xlim(int(m_main * 0.95) - 1, m_main + 1)
        ax.set_xlabel(r"Number of passing sequences ($P$-value $\geq \alpha$)")
        ax.set_ylabel("Number of checks")
        if SHOW_SUPTITLE:
            ax.set_title(f"{title}: number of passing sequences per check (without Random Excursions)")
        ax.legend(fontsize=9)
        fig.tight_layout()
        fig.savefig(figdir / f"pass_count_hist_{cat}.png", dpi=200)
        plt.close(fig)


def _per_test_figures(folder: Path, meta: dict, per_algo: dict, recs: dict, ids: list, colors: dict, edges) -> None:
    """A separate figure for each of the 15 tests: histogram of P-values (FSM and AES) with the theoretical level
    and a table of the pass proportion and P_T over all checks of this test."""
    import matplotlib.pyplot as plt
    import numpy as np
    _style()
    folder.mkdir(parents=True, exist_ok=True)
    for no, (fam, fam_title) in enumerate(battery.FAMILIES, 1):
        fam_ids = [t for t in ids if battery.family_of(t) == fam]
        fig, (ax, axt) = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.35, 1]})
        width = 0.042
        n_max = 0
        for k, (alg, lbl) in enumerate(ALGOS):
            rs = recs.get(alg, [])
            if fam in battery.RE_FAMILIES:
                rs = [r for r in rs if battery.re_applicable(r["J"], r["n"])]
            pv = [r["p"][t] for r in rs for t in fam_ids if t in r["p"]]
            if not pv:
                continue
            n_max = max(n_max, len(pv))
            h, _ = np.histogram(np.clip(pv, 0, 1 - 1e-12), bins=edges)
            ax.bar(edges[:-1] + 0.05 + (k - 0.5) * width, h / len(pv), width=width, color=colors[lbl],
                   label=f"{lbl} (N = {len(pv)})")
        if n_max:
            band = 2.576 * np.sqrt(0.1 * 0.9 / n_max)
            ax.axhline(0.1, color="black", lw=1.3, label="theoretical (uniform): 0.1")
            ax.axhspan(0.1 - band, 0.1 + band, color="grey", alpha=0.2, label="99% confidence band")
        ax.set_xticks(np.linspace(0, 1, 11))
        ax.set_xlabel("P-value (10 bins)")
        ax.set_ylabel("Relative frequency")
        ax.set_title(f"Test {no}: {fam_title}", fontsize=10)
        ax.legend(fontsize=8, loc="lower center")

        # summary over the checks of the test
        axt.axis("off")
        rows = []
        for alg, lbl in ALGOS:
            fr = [r for r in per_algo.get(alg, []) if r["family"] == fam and r["m"]]
            if not fr:
                continue
            worst = min(fr, key=lambda r: r["pass_ratio"])
            pts = [r["P_T"] for r in fr if r["P_T"] is not None]
            rows.append([lbl, str(len(fr)), f"{worst['passed']}/{worst['m']} (≥{worst['min_required']})",
                         f"{min(pts):.6f}" if pts else "—",
                         f"{sum(1 for r in fr if r['status'] == 'FAIL')}"])
        if rows:
            tb = axt.table(cellText=rows, colLabels=["Algorithm", "Checks",
                                                     "Min. passed", "Min. $P_T$",
                                                     "Rejected"],
                           loc="center", cellLoc="center")
            tb.auto_set_font_size(False)
            tb.set_fontsize(9)
            tb.auto_set_column_width(col=list(range(5)))
            tb.scale(1, 1.8)
            for (r_i, c_i), cell in tb.get_celld().items():
                if r_i > 0 and c_i == 4 and rows[r_i - 1][4] != "0":
                    cell.set_facecolor("#f8d7da")
        _suptitle(fig, f"{meta['title']} (m = {meta['sequences']}): test {no}, {fam_title}", fontsize=12)
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        fig.savefig(folder / f"test_{no:02d}_{fam}.png", dpi=200)
        plt.close(fig)


# --------------------------------------------------------------------------
# Compact overview figure (all categories at once)
def _overview_figure(out: Path, cats_data: list, overview: list[dict], alpha: float) -> None:
    """overview_all_categories.png (2 x 2):
    (a) all P-values of all checks and categories over 10 bins against the theoretical uniform level 0.1;
    (b) the number of rejections (p < α) per check against the theoretical model Σ Binomial(m, α);
    (c) by test number 1–15: the minimum over all categories of the pass proportion margin (passed − NIST minimum);
    (d) by test number 1–15: the minimum over all categories of P_T (logarithmic scale) and the threshold 0.0001.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        from scipy.stats import binom
    except Exception:
        return
    _style()
    colors = {"FSM": "#1f6feb", "AES-128": "#e8833a"}
    markers = {"FSM": "s", "AES-128": "o"}
    pooled = {lbl: [] for _, lbl in ALGOS}
    fails = {lbl: [] for _, lbl in ALGOS}
    margin = {lbl: {} for _, lbl in ALGOS}      # test no. -> minimum margin (passed − minimum)
    min_pt = {lbl: {} for _, lbl in ALGOS}      # test no. -> minimum P_T
    ms = []
    for meta, per_algo, recs in cats_data:
        ids = battery.test_ids(meta["mode"])
        for alg, lbl in ALGOS:
            rs = recs.get(alg, [])
            app = [r for r in rs if battery.re_applicable(r["J"], r["n"])]
            for tid in ids:
                sample = app if battery.family_of(tid) in battery.RE_FAMILIES else rs
                pooled[lbl].extend(r["p"][tid] for r in sample if tid in r["p"])
            for r in per_algo.get(alg, []):
                if not r["m"]:
                    continue
                no = battery.TEST_NO[r["family"]]
                fails[lbl].append(r["m"] - r["passed"])
                if lbl == ALGOS[0][1]:
                    ms.append(r["m"])
                margin[lbl][no] = min(margin[lbl].get(no, 10 ** 9), r["passed"] - r["min_required"])
                if r["P_T"] is not None:
                    min_pt[lbl][no] = min(min_pt[lbl].get(no, 1.0), r["P_T"])
    if not ms:
        return

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    ax1, ax2, ax3, ax4 = axes.flat
    nums = list(range(1, 16))

    # (a)
    edges = np.linspace(0, 1, 11)
    width = 0.042
    n_max = max(len(v) for v in pooled.values())
    for k, (_, lbl) in enumerate(ALGOS):
        if pooled[lbl]:
            h, _ = np.histogram(np.clip(pooled[lbl], 0, 1 - 1e-12), bins=edges)
            ax1.bar(edges[:-1] + 0.05 + (k - 0.5) * width, h / len(pooled[lbl]), width=width, color=colors[lbl],
                    label=f"{lbl} (N = {len(pooled[lbl]):,})".replace(",", " "))
    band = 2.576 * np.sqrt(0.1 * 0.9 / n_max)
    ax1.axhline(0.1, color="black", lw=1.4, label="theoretical (uniform): 0.1")
    ax1.axhspan(0.1 - band, 0.1 + band, color="grey", alpha=0.25, label="99% confidence band")
    ax1.set_ylim(0, 0.13)
    ax1.set_xticks(np.linspace(0, 1, 11))
    ax1.set_xlabel("P-value (10 bins)")
    ax1.set_ylabel("Relative frequency")
    ax1.set_title("(a) Distribution of all P-values (tests 1–15)")
    ax1.legend(fontsize=8, loc="lower center")

    # (b)
    kmax = max(max(v) for v in fails.values() if v) + 2
    ks = np.arange(0, max(kmax, 12) + 1)
    for k, (_, lbl) in enumerate(ALGOS):
        f = np.array(fails[lbl])
        if len(f):
            ax2.bar(ks + (k - 0.5) * 0.4, [(f == v).sum() for v in ks], width=0.4, color=colors[lbl],
                    label=f"{lbl} ({len(f)} checks)")
    ax2.plot(ks, sum(binom.pmf(ks, m, alpha) for m in ms), "k-o", ms=3.5, lw=1.4,
             label=r"theoretical: $\Sigma\,\mathrm{Bin}(m, \alpha)$")
    proto_m = sorted({meta["sequences"] for meta, _p, _r in cats_data})
    lims = [(m, m - min_passes(m, alpha)) for m in proto_m]
    for i, (m, lim) in enumerate(lims):
        ax2.axvline(lim + 0.5, color="crimson", ls=":", lw=1.1,
                    label=("max. rejections allowed: " +
                           ", ".join(f"≤{l} (m = {mm})" for mm, l in lims)) if i == 0 else None)
    ax2.set_xlabel(r"Number of rejected sequences ($P$-value $< \alpha$)")
    ax2.set_ylabel("Number of checks")
    ax2.set_title("(b) Rejections per check vs. binomial model")
    ax2.set_xticks(ks)
    ax2.legend(fontsize=8, loc="upper right")

    # (c)
    off = {ALGOS[0][1]: -0.15, ALGOS[1][1]: 0.15}
    for _, lbl in ALGOS:
        ys = [margin[lbl].get(n) for n in nums]
        xs = [n + off[lbl] for n, y in zip(nums, ys) if y is not None]
        ys = [y for y in ys if y is not None]
        ax3.plot(xs, ys, marker=markers[lbl], ls="-", lw=1, color=colors[lbl], label=lbl)
    ax3.axhline(0, color="crimson", lw=1.3, ls="--", label="NIST threshold (margin = 0)")
    ax3.axhspan(ax3.get_ylim()[0] if ax3.get_ylim()[0] < 0 else -1, 0, color="crimson", alpha=0.08)
    ax3.set_xticks(nums)
    ax3.set_xlabel("NIST SP 800-22 test number")
    ax3.set_ylabel("Passed − minimum required")
    ax3.set_title("(c) Minimum proportion margin (all categories)")
    ax3.legend(fontsize=8, loc="upper right")

    # (d)
    for _, lbl in ALGOS:
        ys = [min_pt[lbl].get(n) for n in nums]
        xs = [n + off[lbl] for n, y in zip(nums, ys) if y is not None]
        ys = [max(y, 1e-12) for y in ys if y is not None]
        ax4.plot(xs, ys, marker=markers[lbl], ls="-", lw=1, color=colors[lbl], label=lbl)
    ax4.set_yscale("log")
    ax4.axhline(1e-4, color="crimson", lw=1.3, ls="--", label=r"NIST threshold: $P_T = 10^{-4}$")
    ax4.set_ylim(1e-6, 1.5)
    ax4.set_xticks(nums)
    ax4.set_xlabel("NIST SP 800-22 test number")
    ax4.set_ylabel(r"Minimum $P_T$")
    ax4.set_title(r"(d) Minimum uniformity $P_T$ (all categories)")
    ax4.legend(fontsize=8, loc="lower right")

    legend_tests = "Tests: " + "; ".join(f"{i} — {name.replace(' Test', '')}" for i, (_f, name) in enumerate(battery.FAMILIES, 1))
    lines = []
    for _, lbl in ALGOS:
        rows = [o for o in overview if o["algorithm"] == lbl]
        if rows:
            lines.append(f"{lbl}: {len(rows)} categories, {sum(o['checks'] for o in rows)} checks; "
                           f"proportion failures: {sum(o['proportion_failed'] for o in rows)}, "
                           f"uniformity failures: {sum(o['uniformity_failed'] for o in rows)}")
    import textwrap
    _suptitle(fig, "NIST SP 800-22 statistical testing: all categories, FSM and AES-128", fontsize=14)
    fig.text(0.5, 0.005, "\n".join(lines + textwrap.wrap(legend_tests, 190)), ha="center", fontsize=8.5)
    fig.tight_layout(rect=(0, 0.075, 1, 0.96))
    fig.savefig(out / "figures" / "overview_all_categories.png", dpi=300)
    plt.close(fig)


# --------------------------------------------------------------------------
# Pass proportion by test number (in the style of Figure 4.1, Soto & Bassham, NISTIR 6483)
def _pass_ratio_data(per_algo: dict, alpha: float) -> dict:
    """{algorithm: {test no.: (minimum proportion, m of this check, check)}} and m for the bounds of each algorithm.

    For tests 14–15 (Random Excursions), m is the number of applicable sequences; it differs between
    the ciphers, so the acceptance bounds are drawn separately for FSM and AES-128.
    """
    data, m_by = {}, {}
    for alg, lbl in ALGOS:
        d, mb = {}, {}
        for r in per_algo.get(alg, []):
            if r["pass_ratio"] is None:
                continue
            no = battery.TEST_NO[r["family"]]
            if no not in d or r["pass_ratio"] < d[no][0]:
                d[no] = (r["pass_ratio"], r["m"], r["test_id"])
            mb[no] = min(mb.get(no, 10 ** 9), r["m"])
        data[lbl], m_by[lbl] = d, mb
    return {"points": data, "m": m_by}


def _draw_pass_ratio(ax, info: dict, alpha: float, title: str, small: bool = False) -> int:
    import numpy as np
    p_hat = 1 - alpha
    nums = list(range(1, 16))
    colors = {"FSM": "#c0504d", "AES-128": "#2f5597"}
    markers = {"FSM": "s", "AES-128": "o"}
    # acceptance bounds p̂ ± 3·sqrt(p̂(1−p̂)/m) for each test. Where m is the same for both ciphers, one
    # grey bound is drawn; where it differs (Random Excursions: own number of applicable sequences),
    # each cipher gets its own coloured bound under its point (FSM: left half, AES-128: right half).
    def band(m):
        s = 3 * np.sqrt(p_hat * (1 - p_hat) / m)
        return p_hat - s, min(1.0, p_hat + s)
    labelled = {"common": False}
    for n in nums:
        ms = {lbl: info["m"].get(lbl, {}).get(n) for _a, lbl in ALGOS}
        if not any(ms.values()):
            continue
        vals = {v for v in ms.values() if v}
        if len(vals) == 1:
            lo, hi = band(vals.pop())
            lab = None if labelled["common"] else "acceptance bounds"
            labelled["common"] = True
            ax.plot([n - 0.5, n + 0.5], [hi, hi], color="grey", ls="--", lw=1, label=lab)
            ax.plot([n - 0.5, n + 0.5], [lo, lo], color="grey", ls="--", lw=1)
        else:
            for k, (_a, lbl) in enumerate(ALGOS):
                if not ms[lbl]:
                    continue
                lo, hi = band(ms[lbl])
                x0, x1 = (n - 0.5, n) if k == 0 else (n, n + 0.5)
                lab = None if labelled.get(lbl) else f"acceptance bounds, {lbl} (RE)"
                labelled[lbl] = True
                ax.plot([x0, x1], [hi, hi], color=colors[lbl], ls="--", lw=1, label=lab)
                ax.plot([x0, x1], [lo, lo], color=colors[lbl], ls="--", lw=1)
    ax.plot([0.5, 15.5], [p_hat, p_hat], color="black", lw=1, label=r"$\hat p = 1-\alpha$")
    below = 0
    for k, (_, lbl) in enumerate(ALGOS):
        pts = info["points"].get(lbl, {})
        x = [n for n in nums if n in pts]
        y = [pts[n][0] for n in x]
        ax.scatter([v + (k - 0.5) * 0.12 for v in x], y, marker=markers[lbl], color=colors[lbl],
                   s=14 if small else 28, zorder=3, label=lbl)
        for n in x:
            r, m, _tid = pts[n]
            if r < p_hat - 3 * np.sqrt(p_hat * (1 - p_hat) / m) - 1e-12:
                below += 1
                ax.annotate(f"{n}", (n + (k - 0.5) * 0.12, r), textcoords="offset points", xytext=(0, -9),
                            ha="center", fontsize=6 if small else 8, color=colors[lbl])
    ax.set_xticks(nums)
    ax.set_xlim(0.5, 15.5)
    ax.set_title(title, fontsize=9 if small else 11)
    ax.grid(axis="y", alpha=0.3)
    ax.tick_params(labelsize=7 if small else 9)
    return below


def _pass_ratio_figures(out: Path, cats_data: list, alpha: float) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return
    _style()
    figdir = out / "figures"
    figdir.mkdir(exist_ok=True)
    infos = []
    for meta, per_algo, _recs in cats_data:
        info = _pass_ratio_data(per_algo, alpha)
        infos.append((meta, info))
        fig, ax = plt.subplots(figsize=(11, 4.6))
        _draw_pass_ratio(ax, info, alpha, "")
        ax.set_xlabel("Test number")
        ax.set_ylabel("Proportion")
        ax.legend(fontsize=8, loc="lower left", ncol=4)
        fig.tight_layout()
        fig.savefig(figdir / f"pass_ratio_{meta['category']}.png", dpi=300)
        plt.close(fig)

    # Final compact figure: all categories
    n = len(infos)
    cols = 3
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(15, 3.6 * rows + 1), squeeze=False)
    for ax, (meta, info) in zip(axes.flat, infos):
        _draw_pass_ratio(ax, info, alpha, f"{cat_title(meta)} (m = {meta['sequences']})", small=True)
    for ax in list(axes.flat)[n:]:
        ax.axis("off")
    for ax in axes[-1]:
        ax.set_xlabel("Test number", fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("Proportion", fontsize=8)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=4, fontsize=9, bbox_to_anchor=(0.5, 0.985))
    import textwrap
    tests = "Tests: " + "; ".join(f"{i} — {name.replace(' Test', '')}" for i, (_f, name) in enumerate(battery.FAMILIES, 1))
    _suptitle(fig, "Minimum pass proportion by NIST SP 800-22 test: FSM and AES-128, all categories", fontsize=13, y=1.0)
    fig.text(0.5, 0.003, "\n".join(textwrap.wrap(tests + ". Points below the lower bound are labelled with the test number.",
                                                  200)), ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 0.955))
    fig.savefig(figdir / "pass_ratio_all_categories.png", dpi=300, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    main()
