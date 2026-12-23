"""Empirical BIC for the FSMv2 block cipher.

Run from the repository root:
    python -m experiments.sac.run_bic --matrix pt --samples 1000 --seed 1
By default, the full eight-round cipher is analysed.
The results are saved as NPZ, CSV, PNG and PDF.
To build the plots from existing data, use --plot DIR_PT DIR_KEY.
std_rho is the descriptive standard deviation of the signed correlations (ddof=0).
The correlations are estimated on a sample of random plaintext-key pairs (the key changes between
trials). No statistical PASS/FAIL verdict is computed. Bit numbering: 0 is the MSB of the first byte.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

from experiments.sac.run_sac import BLOCK_BITS, chunk_samples, flip_bit, round_outputs
from fsm_cipher import FSMCipher

OUTPUT_J, OUTPUT_K = np.triu_indices(BLOCK_BITS, k=1)


def collect_counts(matrix, rounds, samples, seed, chunk_size):
    """Count joint changes over [round, input bit, output j, output k]."""
    shape = (len(rounds), BLOCK_BITS, BLOCK_BITS, BLOCK_BITS)
    joint_counts = np.zeros(shape, dtype=np.int64)

    for start in range(0, samples, chunk_size):
        size = min(chunk_size, samples - start)
        texts, keys = chunk_samples(seed, matrix, start // chunk_size, size)
        differences = np.empty((len(rounds), BLOCK_BITS, size, 16), dtype=np.uint8)
        for sample, (text, key) in enumerate(zip(texts, keys)):
            cipher = FSMCipher(key)
            base = np.frombuffer(b"".join(round_outputs("fsm", cipher, text, rounds)),
                                 dtype=np.uint8).reshape(len(rounds), 16)
            for bit in range(BLOCK_BITS):
                if matrix == "pt":
                    changed = round_outputs("fsm", cipher, flip_bit(text, bit), rounds)
                else:
                    changed_cipher = FSMCipher(flip_bit(key, bit))
                    changed = round_outputs("fsm", changed_cipher, text, rounds)
                changed_bytes = np.frombuffer(b"".join(changed), dtype=np.uint8)
                differences[:, bit, sample] = base ^ changed_bytes.reshape(len(rounds), 16)

        # The product of binary matrices gives the number of joint ones.
        # float64 preserves the precision of integer counts and allows BLAS to be used.
        for index, round_differences in enumerate(differences):
            bits = np.unpackbits(round_differences, axis=-1, bitorder="big").astype(np.float64)
            joint_counts[index] += (bits.swapaxes(-1, -2) @ bits).astype(np.int64)
        print(f"{start + size}/{samples} samples", flush=True)

    return joint_counts


def correlations(joint_counts, samples):
    """Pearson coefficient (phi) for each unique pair of binary variables."""
    counts = np.diagonal(joint_counts, axis1=-2, axis2=-1)
    p_j = counts[..., OUTPUT_J] / samples
    p_k = counts[..., OUTPUT_K] / samples
    p_11 = joint_counts[..., OUTPUT_J, OUTPUT_K] / samples
    denominator = np.sqrt(p_j * (1 - p_j) * p_k * (1 - p_k))
    rho = np.full(denominator.shape, np.nan)
    np.divide(p_11 - p_j * p_k, denominator, out=rho, where=denominator > 0)
    return np.clip(rho, -1, 1)


def save_results(out, config, joint_counts, rho):
    """Save the raw counts, the coefficients and the per-round summary."""
    np.savez_compressed(
        out / "bic_pairs.npz", rounds=config["rounds"], rho=rho,
        output_bit_j=OUTPUT_J, output_bit_k=OUTPUT_K,
        changed_counts=np.diagonal(joint_counts, axis1=-2, axis2=-1),
        n11=joint_counts[..., OUTPUT_J, OUTPUT_K],
    )
    with (out / "bic_summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow([
            "round", "defined_pairs", "undefined_pairs", "mean_abs_rho",
            "max_abs_rho", "max_input_bit", "max_output_bit_j", "max_output_bit_k",
            "mean_rho", "std_rho",
        ])
        for round_number, values in zip(config["rounds"], rho):
            absolute = np.abs(values)
            defined = int(np.isfinite(absolute).sum())
            row = [round_number, defined, values.size - defined]
            if defined:
                bit, pair = np.unravel_index(np.nanargmax(absolute), values.shape)
                row.extend([
                    np.nanmean(absolute), absolute[bit, pair],
                    bit, OUTPUT_J[pair], OUTPUT_K[pair],
                    np.nanmean(values), np.nanstd(values, ddof=0),
                ])
            else:
                row.extend([""] * 7)
            writer.writerow(row)
    (out / "meta.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")



def plot_results(paths, destination=None):
    """Build plots from existing results without re-encryption."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    series = []
    for path in paths:
        config = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        with np.load(path / "bic_pairs.npz", allow_pickle=False) as data:
            rounds = data["rounds"].astype(int)
            rho = data["rho"].copy()
        if rho.shape != (len(rounds), BLOCK_BITS, len(OUTPUT_J)):
            raise ValueError(f"{path}: unexpected correlation array shape {rho.shape}.")
        if list(rounds) != config["rounds"]:
            raise ValueError(f"{path}: rounds disagree with meta.json.")
        series.append((path, config, rounds, rho))

    reference = series[0][1]
    for _, config, _, _ in series[1:]:
        for field in ("samples", "seed", "chunk", "bit_order", "rounds"):
            if config[field] != reference[field]:
                raise ValueError(f"Series differ in {field}; plot them separately.")
    modes = [config["matrix"] for _, config, _, _ in series]
    if len(set(modes)) != len(modes):
        raise ValueError("Specify at most one plaintext and one key series.")

    destination = destination or paths[0] / "figures"
    destination.mkdir(parents=True, exist_ok=True)
    styles = {
        "pt": dict(color="#2a6fb0", marker="o", label="Plaintext BIC"),
        "key": dict(color="#c2571a", marker="s", label="Key BIC"),
    }
    rows = []
    with plt.rc_context({"font.family": "serif", "font.size": 11,
                         "mathtext.fontset": "dejavuserif"}):
        fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
        for path, config, rounds, rho in series:
            means, maxima = [], []
            for round_number, values in zip(rounds, rho):
                absolute = np.abs(values)
                finite = np.isfinite(absolute)
                count = int(finite.sum())
                mean = float(absolute[finite].mean()) if count else np.nan
                maximum = float(absolute[finite].max()) if count else np.nan
                means.append(mean)
                maxima.append(maximum)
                rows.append(dict(cipher="FSM", perturbation=config["matrix"],
                                 round=int(round_number), samples=config["samples"],
                                 mean_abs_rho=mean, max_abs_rho=maximum,
                                 mean_rho=float(values[finite].mean()) if count else np.nan,
                                 std_rho=float(values[finite].std(ddof=0)) if count else np.nan,
                                 defined_pairs=count, undefined_pairs=values.size-count))
            style = styles[config["matrix"]]
            axes[0].plot(rounds, means, **style)
            axes[1].plot(rounds, maxima, **style)

            # Show separately the strongest correlation for each input bit.
            final = np.abs(rho[-1])
            finite = np.isfinite(final)
            per_input = np.max(np.where(finite, final, -np.inf), axis=1)
            per_input[~finite.any(axis=1)] = np.nan
            bit_fig, bit_ax = plt.subplots(figsize=(7, 3.5))
            bit_ax.plot(np.arange(BLOCK_BITS), per_input, color=style["color"], lw=1)
            bit_ax.set(xlabel="Flipped input bit",
                       ylabel="Maximum |ρ|",
                       title=f"FSM — {style['label']}, round {rounds[-1]}")
            bit_ax.set_ylim(0, max(0.01, float(np.nanmax(per_input)) * 1.15) if np.isfinite(per_input).any() else 1)
            bit_ax.grid(alpha=0.25)
            bit_fig.tight_layout()
            for extension in ("png", "pdf"):
                bit_fig.savefig(destination / f"bic_{config['matrix']}_r{rounds[-1]}_per_input.{extension}",
                                dpi=300, bbox_inches="tight")
            plt.close(bit_fig)

        for ax, label in zip(axes, ("Mean |ρ|", "Maximum |ρ|")):
            ax.set(xlabel="Round", ylabel=label)
            ax.set_xticks(series[0][2])
            values = np.concatenate([line.get_ydata() for line in ax.lines])
            finite_values = values[np.isfinite(values)]
            upper = max(0.01, float(finite_values.max()) * 1.15) if finite_values.size else 1
            ax.set_ylim(0, upper)
            ax.grid(alpha=0.25)
            ax.legend()
        fig.suptitle(f"FSM — BIC (N = {reference['samples']:,})")
        fig.tight_layout()
        for extension in ("png", "pdf"):
            fig.savefig(destination / f"bic_rounds.{extension}", dpi=300, bbox_inches="tight")
        plt.close(fig)

    with (destination / "bic_table.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Figures and table: {destination}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", choices=("pt", "key"))
    parser.add_argument("--rounds", nargs="+", type=int, choices=range(1, 9), default=[8])
    parser.add_argument("--samples", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--chunk", type=int, default=500)
    parser.add_argument("--out", type=Path, help="New output directory")
    parser.add_argument("--plot", nargs="+", type=Path,
                        help="Existing result directories; encryption is skipped.")
    parser.add_argument("--figures", type=Path, help="Destination for figures and table")
    args = parser.parse_args()
    if args.plot:
        plot_results(args.plot, args.figures)
        return
    if args.matrix is None:
        parser.error("--matrix is required for encryption.")
    if args.samples < 2 or args.seed < 0 or args.chunk < 1:
        parser.error("Require samples >= 2, seed >= 0 and chunk >= 1.")
    rounds = sorted(set(args.rounds))
    round_label = "-".join(map(str, rounds))
    out = args.out or (Path(__file__).resolve().parent / "bic_results" /
                       f"fsmv2_{args.matrix}_r{round_label}_n{args.samples}_s{args.seed}_c{args.chunk}")
    if out.exists():
        parser.error(f"Output path already exists: {out}. Use --out with a new path.")

    config = dict(matrix=args.matrix, rounds=rounds, samples=args.samples,
                  seed=args.seed, chunk=args.chunk, bit_order="msb")
    counts = collect_counts(args.matrix, rounds, args.samples, args.seed, args.chunk)
    rho = correlations(counts, args.samples)
    out.mkdir(parents=True)
    save_results(out, config, counts, rho)
    plot_results([out], args.figures)
    print(out)


if __name__ == "__main__":
    main()
