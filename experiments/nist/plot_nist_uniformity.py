"""Plot NIST STS family minima from one summary workbook."""

import argparse
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, Normalize
import numpy as np
from openpyxl import load_workbook


CATEGORIES = {
    "plaintext-avalanche": "Plaintext Avalanche",
    "key-avalanche": "Key Avalanche",
    "pt-ct-correlation": "Plaintext/Ciphertext Correlation",
    "cbc-zero": "CBC",
    "random-bbs": "Random Plaintext / Random Keys",
    "low-density": "Low Density Plaintext",
    "low-density-keys": "Low Density Keys",
    "high-density": "High Density Plaintext",
    "high-density-keys": "High Density Keys",
}
ALGORITHMS = {"AES-128": "AES-128", "FSM": "FSM"}
FAMILY_NUMBERS = tuple(range(1, 16))
INK = "#10223D"


def read_summary(path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        protocol = {}
        if "Protocol" in workbook:
            protocol = dict(workbook["Protocol"].iter_rows(min_col=1, max_col=2, values_only=True))
        threshold = float(protocol.get("Uniformity threshold P_T", 0.0001))
        if not 0 < threshold < 1:
            raise ValueError("The uniformity threshold must be between 0 and 1.")

        minima = {}
        for category in CATEGORIES:
            rows = workbook[category].values
            headers = next(rows)
            number_column = headers.index("Test no.")
            value_columns = {
                algorithm: headers.index(f"{algorithm}: P_T")
                for algorithm in ALGORITHMS
            }
            for row in rows:
                number = row[number_column]
                if number is None:
                    continue
                if number not in FAMILY_NUMBERS:
                    raise ValueError(f"Invalid test family number on {category}: {number}.")
                for algorithm, column in value_columns.items():
                    key = algorithm, category, number
                    current = minima.setdefault(key, math.inf)
                    value = row[column]
                    if value in (None, "", "—"):
                        continue
                    value = float(value)
                    if not 0 <= value <= 1:
                        raise ValueError(f"Invalid P_T for {key}: {value}.")
                    minima[key] = min(current, value)
        source = f"seed{protocol['seed']}" if "seed" in protocol else path.stem
        return source, threshold, minima
    finally:
        workbook.close()


def draw_heatmap(values, algorithm, source, threshold, output_dir):
    max_score = -math.log10(threshold)
    scores = -np.log10(np.maximum(values, threshold))
    palette = LinearSegmentedColormap.from_list(
        "uniformity", ["#edf4fb", "#c5ddeb", "#79a8c6", "#437da5", "#19486e"]
    )
    palette.set_bad("#e8e8e8")

    fig = plt.figure(figsize=(13.6, 3.9), facecolor="white")
    grid = fig.add_gridspec(
        1, 2, width_ratios=(36, 1), left=0.245, right=0.945,
        top=0.81, bottom=0.15, wspace=0.04,
    )
    ax = fig.add_subplot(grid[0, 0])
    color_ax = fig.add_subplot(grid[0, 1])
    mesh = ax.pcolormesh(
        np.ma.masked_invalid(scores), cmap=palette,
        norm=Normalize(0, max_score, clip=True), edgecolors="white", linewidth=0.6,
    )
    ax.invert_yaxis()
    ax.set_xticks(np.arange(len(FAMILY_NUMBERS)) + 0.5, FAMILY_NUMBERS)
    ax.set_yticks(np.arange(len(CATEGORIES)) + 0.5, list(CATEGORIES.values()))
    ax.tick_params(axis="both", length=0, pad=6, labelsize=9, colors=INK)
    ax.set_xlabel("NIST STS test family number", color=INK, labelpad=7)
    ax.set_title(algorithm, loc="left", color=INK, fontweight="bold", pad=12)
    for spine in ax.spines.values():
        spine.set_visible(False)

    for (row, col), value in np.ndenumerate(values):
        label = "—" if math.isnan(value) else ("≈0" if value == 0 else f"{value:.3g}")
        color = "white" if scores[row, col] >= max_score * 0.68 else INK
        ax.text(col + 0.5, row + 0.5, label, ha="center", va="center", fontsize=8, color=color)

    bar = fig.colorbar(mesh, cax=color_ax, ticks=np.linspace(0, max_score, 5))
    bar.outline.set_visible(False)
    bar.ax.tick_params(labelsize=8, length=3, colors=INK)
    bar.set_label(r"$-\log_{10}(P_T^{\min})$", color=INK)
    exponent = round(math.log10(threshold))
    label = rf"$10^{{{exponent}}}$" if math.isclose(threshold, 10.0 ** exponent) else f"{threshold:.3g}"
    color_ax.set_title(f"Threshold\n{label}", fontsize=8, color=INK, pad=5)

    stem = output_dir / f"NIST_uniformity_{algorithm}_{source}"
    for extension in (".png", ".pdf"):
        target = stem.parent / (stem.name + extension)
        fig.savefig(target, dpi=300)
        print(target)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path, help="Path to summary.xlsx or summary_seedN.xlsx")
    parser.add_argument("--out", type=Path, help="Output folder (default: uniformity beside the workbook)")
    args = parser.parse_args()
    try:
        source, threshold, minima = read_summary(args.summary)
        matrices = {
            title: np.array([
                [minima[algorithm, category, number] for number in FAMILY_NUMBERS]
                for category in CATEGORIES
            ])
            for algorithm, title in ALGORITHMS.items()
        }
    except (OSError, KeyError, ValueError, StopIteration) as error:
        parser.exit(2, f"Could not read the summary: {error}\n")

    output_dir = args.out or args.summary.parent / "uniformity"
    output_dir.mkdir(parents=True, exist_ok=True)
    for title, matrix in matrices.items():
        matrix[np.isinf(matrix)] = np.nan
        draw_heatmap(matrix, title, source, threshold, output_dir)


if __name__ == "__main__":
    main()
