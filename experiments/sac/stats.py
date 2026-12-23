"""Statistics of the SAC (strict avalanche criterion) matrix.

counts[i, j] is the number of samples in which output bit j changed when input bit i was inverted;
for an ideal cipher, counts[i, j] ~ Bin(N, 1/2).

The main criterion is the exact two-sided binomial test of each cell with the Bonferroni correction
for the number of cells M: a cell is rejected if |n_ij - N/2| >= d*, where d* is the smallest deviation with
P(|X - N/2| >= d*) <= alpha / M, X ~ Bin(N, 1/2). The Bonferroni correction is valid for any dependence
between the cells. The number of cells with |z| > 3 is reported only descriptively (the cells are dependent, so
p-values are not computed for it or for the distribution of z).
"""

from __future__ import annotations

import math

import numpy as np
from scipy.stats import binom, chi2, norm


def tail_two_sided(dev: float, n: int) -> float:
    """P(|X - n/2| >= dev) for X ~ Bin(n, 1/2), dev >= 0 (exact)."""
    hi = math.ceil(n / 2 + dev - 1e-9)
    lo = math.floor(n / 2 - dev + 1e-9)
    if hi <= lo:                                    # dev = 0
        return 1.0
    return min(1.0, float(binom.sf(hi - 1, n, 0.5) + binom.cdf(lo, n, 0.5)))


def critical_deviation(n: int, alpha: float, cells: int) -> float:
    """Smallest deviation d* = c - n/2 (c is an integer > n/2) allowed for rejection with
    P(|X - n/2| >= d*) <= alpha / cells. A cell is rejected if |n_ij - n/2| >= d*."""
    level = alpha / cells
    lo, hi = math.floor(n / 2) + 1, n                # c is a count above the midpoint
    if tail_two_sided(hi - n / 2, n) > level:
        return math.inf                              # for such n, no rejection is possible
    while lo < hi:
        mid = (lo + hi) // 2
        if tail_two_sided(mid - n / 2, n) <= level:
            hi = mid
        else:
            lo = mid + 1
    return lo - n / 2


def power_exact(n: int, delta: float, alpha: float, cells: int) -> float:
    """Probability of rejecting one cell with bias p = 1/2 + delta (exact, binomial)."""
    d = critical_deviation(n, alpha, cells)
    if math.isinf(d):                                 # for such n, no deviation is significant
        return 0.0
    p = 0.5 + delta
    return float(binom.sf(math.ceil(n / 2 + d - 1e-9) - 1, n, p) + binom.cdf(math.floor(n / 2 - d + 1e-9), n, p))


def required_samples(delta: float, alpha: float, cells: int, power: float) -> int:
    """Sample size from the normal approximation (to choose N; checked by power_exact)."""
    return math.ceil(((float(norm.isf(alpha / (2 * cells))) + float(norm.isf(1 - power))) * 0.5 / delta) ** 2)


def analyze(counts: np.ndarray, n: int, alpha: float = 0.01) -> dict:
    counts = np.asarray(counts, dtype=np.int64)
    cells = counts.size
    p = counts / n
    dev = np.abs(counts - n / 2)
    i, j = np.unravel_index(int(dev.argmax()), dev.shape)
    d_crit = critical_deviation(n, alpha, cells)
    testable = not math.isinf(d_crit)                 # for very small n, no deviation is significant
    sigma = 0.5 / math.sqrt(n)
    z3 = 3 * math.sqrt(n) / 2                         # 3 sigma in count units
    return {
        "samples": n,
        "cells": cells,
        "mean": float(p.mean()),
        "std": float(p.std(ddof=1)),
        "std_expected": sigma,
        "min": float(p.min()),
        "max": float(p.max()),
        "max_abs_dev": float(dev.max() / n),
        "max_abs_z": float(dev.max() / (math.sqrt(n) / 2)),
        "worst_cell": [int(i), int(j)],
        "worst_cell_p": tail_two_sided(float(dev.max()), n),
        "alpha": alpha,
        "critical_count_dev": d_crit if testable else None,
        "dev_threshold": d_crit / n if testable else None,
        "cells_rejected": int((dev >= d_crit).sum()) if testable else None,
        "pass": bool(dev.max() < d_crit) if testable else None,     # None: the criterion is not applicable
        "cells_over_3sigma": int((dev > z3).sum()),
        "cells_over_3sigma_expected": cells * tail_two_sided(math.floor(n / 2 + z3) + 1 - n / 2, n),
        "ev_reference": sigma * math.sqrt(2 * math.log(cells)),
    }


def hd_groups(n: int, block_bits: int = 128, min_expected: float = 20.0) -> np.ndarray:
    """Grouping of the Hamming distance values h = 0..block_bits into groups with expected frequency
    at least min_expected under Bin(block_bits, 1/2) and n samples. Returns the group number for each h.

    The threshold is 20 rather than the usual 5: p-values are compared with the level alpha/128 ~ 7.8e-5, and with groups
    of expected frequency 5 the chi-square approximation in such a far tail inflates the number of rejections
    (simulation, 10^6 ideal histograms with n = 10^5: 106 rejections against the expected 78.1;
    with threshold 20, 75)."""
    expected = n * binom.pmf(np.arange(block_bits + 1), block_bits, 0.5)
    group = np.zeros(block_bits + 1, dtype=np.int64)
    g, acc = 0, 0.0
    for h in range(block_bits + 1):
        group[h] = g
        acc += expected[h]
        if acc >= min_expected:
            g, acc = g + 1, 0.0
    if acc > 0 and g > 0:                             # an incomplete tail is merged with the last group
        group[group == g] = g - 1
    return group


def analyze_avalanche(hist: np.ndarray, n: int, alpha: float = 0.01) -> dict:
    """Avalanche effect from the Hamming distance histograms hist[input bit i, h], h = 0..B.

    For an ideal cipher, the distance ~ Bin(B, 1/2): mean B/2, standard deviation sqrt(B)/2.
    Criterion: for each input bit, the chi-square goodness-of-fit test of the histogram against Bin(B, 1/2)
    (groups with expected frequency >= 20, see hd_groups), with the Bonferroni correction for the number of input bits.
    The samples of one input bit are independent; between input bits they are dependent,
    which the Bonferroni correction does not require.
    """
    hist = np.asarray(hist, dtype=np.int64)
    n_in, width = hist.shape
    bits = width - 1
    h = np.arange(width)
    mean = (hist * h).sum(axis=1) / n
    var = (hist * (h[None, :] - mean[:, None]) ** 2).sum(axis=1) / (n - 1)
    std = np.sqrt(var)
    pooled = hist.sum(axis=0)
    total = int(pooled.sum())
    p_mean = float((pooled * h).sum() / total)
    p_std = float(math.sqrt((pooled * (h - p_mean) ** 2).sum() / (total - 1)))

    group = hd_groups(n, bits)
    n_groups = int(group.max()) + 1
    out = {
        "samples": n,
        "input_bits": n_in,
        "ideal_mean": bits / 2,
        "ideal_std": math.sqrt(bits) / 2,
        "mean": p_mean,
        "std": p_std,
        "mean_se": math.sqrt(bits) / 2 / math.sqrt(n),
        "bit_mean_min": float(mean.min()),
        "bit_mean_max": float(mean.max()),
        "bit_std_min": float(std.min()),
        "bit_std_max": float(std.max()),
        "alpha": alpha,
        "chi2_groups": n_groups,
        "bit_mean": [float(x) for x in mean],
        "bit_std": [float(x) for x in std],
    }
    if n_groups < 2:
        out.update({"bit_chi2_p": [None] * n_in, "min_p": None, "bits_rejected": None, "pass": None})
        return out
    indicator = np.zeros((width, n_groups))
    indicator[h, group] = 1.0
    observed = hist @ indicator
    expected = (n * binom.pmf(h, bits, 0.5)) @ indicator
    stat = ((observed - expected) ** 2 / expected).sum(axis=1)
    pvals = chi2.sf(stat, n_groups - 1)
    level = alpha / n_in
    out.update({
        "bit_chi2_p": [float(x) for x in pvals],
        "min_p": float(pvals.min()),
        "p_threshold": level,
        "bits_rejected": int((pvals < level).sum()),
        "pass": bool((pvals >= level).all()),
    })
    return out


def saturation_round(results: dict[int, dict]) -> int | None:
    """The smallest round r from which the criterion holds in all subsequent rounds
    (meaningful when all rounds are checked in sequence). If the criterion is not applicable (pass = None), None."""
    rounds = sorted(results)
    for k, r in enumerate(rounds):
        if all(results[q]["pass"] for q in rounds[k:]):
            return r
    return None
