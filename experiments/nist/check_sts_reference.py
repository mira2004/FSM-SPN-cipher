"""Verification of the test implementation (sts/) against the reference values of NIST SP 800-22 Rev. 1a, Appendix B.

  python -m experiments.nist.check_sts_reference

For the first 1,000,000 bits of the binary expansions of e, π, √2, √3, the p-values of 16 checks
with the Appendix B parameters are computed and compared with the published values (6 decimal places).
The result is saved to experiments/nist/results/sts_reference_check.csv.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.nist.sts.ApproximateEntropy import ApproximateEntropy  # noqa: E402
from experiments.nist.sts.Complexity import ComplexityTest               # noqa: E402
from experiments.nist.sts.CumulativeSum import CumulativeSums            # noqa: E402
from experiments.nist.sts.FrequencyTest import FrequencyTest             # noqa: E402
from experiments.nist.sts.Matrix import Matrix                           # noqa: E402
from experiments.nist.sts.RandomExcursions import RandomExcursions       # noqa: E402
from experiments.nist.sts.RunTest import RunTest                         # noqa: E402
from experiments.nist.sts.Serial import Serial                           # noqa: E402
from experiments.nist.sts.Spectral import SpectralTest                   # noqa: E402
from experiments.nist.sts.TemplateMatching import TemplateMatching       # noqa: E402
from experiments.nist.sts.Universal import Universal                     # noqa: E402

DATA = Path(__file__).resolve().parent / "sts" / "data"
N = 1_000_000
TOL = 5e-7        # exact match with the published value (rounded to 6 decimal places)
TOL_LAST = 1.5e-6  # difference of 1 in the 6th decimal place: a different numerical approximation of the normal distribution

# NIST SP 800-22 Rev. 1a (April 2010), Appendix B "Empirical Results for Sample Data"
TESTS = ["Frequency", "BlockFrequency (M=128)", "CumulativeSums-Forward", "CumulativeSums-Reverse", "Runs",
         "LongestRun", "Rank", "FFT", "NonOverlappingTemplate (m=9, B=000000001)", "OverlappingTemplate (m=9)",
         "Universal", "ApproximateEntropy (m=10)", "RandomExcursions (x=+1)", "RandomExcursionsVariant (x=-1)",
         "LinearComplexity (M=500)", "Serial (m=16, P1)"]
APPENDIX_B = {
    "data.e": [0.953749, 0.211072, 0.669887, 0.724266, 0.561917, 0.718945, 0.306156, 0.847187,
               0.078790, 0.110434, 0.282568, 0.700073, 0.786868, 0.826009, 0.826335, 0.766182],
    "data.pi": [0.578211, 0.380615, 0.628308, 0.663369, 0.419268, 0.024390, 0.083553, 0.010186,
                0.165757, 0.296897, 0.669012, 0.361595, 0.844143, 0.760966, 0.255475, 0.143005],
    "data.sqrt2": [0.811881, 0.833222, 0.879009, 0.957206, 0.313427, 0.012117, 0.823810, 0.581909,
                   0.569461, 0.791982, 0.130805, 0.884740, 0.216235, 0.566118, 0.317127, 0.861925],
    "data.sqrt3": [0.610051, 0.473961, 0.917121, 0.689519, 0.261123, 0.446726, 0.314498, 0.776046,
                   0.532235, 0.082716, 0.165981, 0.180481, 0.783283, 0.155066, 0.346469, 0.157500],
}


def read_bits(path: Path) -> str:
    return "".join(ch for ch in path.read_text(encoding="ascii", errors="ignore") if ch in "01")[:N]


def compute(bits: str) -> list[float]:
    re_ = {s: p for s, _x, _o, p, _ in RandomExcursions.random_excursions_test(bits)}
    rev = {int(float(s)): p for s, _x, _c, p, _ in RandomExcursions.variant_test(bits)}
    return [
        FrequencyTest.monobit_test(bits)[0],
        FrequencyTest.block_frequency(bits, block_size=128)[0],
        CumulativeSums.cumulative_sums_test(bits, mode=0)[0],
        CumulativeSums.cumulative_sums_test(bits, mode=1)[0],
        RunTest.run_test(bits)[0],
        RunTest.longest_one_block_test(bits)[0],
        Matrix.binary_matrix_rank_text(bits)[0],
        SpectralTest.spectral_test(bits)[0],
        TemplateMatching.non_overlapping_test(bits, template_pattern="000000001")[0],
        TemplateMatching.overlapping_patterns(bits)[0],
        Universal.statistical_test(bits)[0],
        ApproximateEntropy.approximate_entropy_test(bits, pattern_length=10)[0],
        re_["+1"],
        rev[-1],
        ComplexityTest.linear_complexity_test(bits, block_size=500)[0],
        Serial.serial_test(bits, pattern_length=16)[0][0],
    ]


def main() -> None:
    out = Path(__file__).resolve().parent / "results"
    out.mkdir(exist_ok=True)
    rows, bad, last = [], 0, 0
    for name, ref in APPENDIX_B.items():
        bits = read_bits(DATA / name)
        got = compute(bits)
        print(f"\n{name} ({len(bits)} bits)")
        for t, r, g in zip(TESTS, ref, got):
            g = float(g)
            d = abs(g - r)
            if d <= TOL:
                verdict = "match"
            elif d <= TOL_LAST:
                verdict = "match up to 1 in the 6th decimal place"
                last += 1
            else:
                verdict = "MISMATCH"
                bad += 1
            rows.append([name, t, f"{r:.6f}", f"{g:.6f}", f"{d:.2e}", verdict])
            print(f"  {t:42s} reference {r:.6f}  obtained {g:.6f}  {verdict}")
    with open(out / "sts_reference_check.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Data", "Test", "Appendix B", "Implementation", "|Difference|", "Result"])
        w.writerows(rows)
    print(f"\nExact matches: {len(rows) - bad - last}; up to 1 in the 6th decimal place: {last}; "
          f"mismatches: {bad} of {len(rows)}. Table: {out / 'sts_reference_check.csv'}")


if __name__ == "__main__":
    main()
