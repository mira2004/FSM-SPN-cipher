"""Battery of NIST SP 800-22 Rev. 1a statistical tests for one binary sequence.

The tests are implemented by the third-party package sts/ (see sts/README.md). This module only calls the tests with
the default parameters of NIST STS 2.1.2 and converts the results into a flat form
{check identifier: p-value}.

Modes:
  full: 188 checks: 15 tests, Non-overlapping Template Matching with all 148 templates (m = 9);
  60:   60 checks: the same, but 20 templates with m = 6 (sts/data/template6.txt).

The Random Excursions (8 states) and Random Excursions Variant (18 states) tests are applicable
if the number of cycles of the random walk J >= max(0.005·sqrt(n), 500); J is stored for each
sequence, and applicability is taken into account in the summary.
"""

from __future__ import annotations

import math
from pathlib import Path

from .sts.ApproximateEntropy import ApproximateEntropy
from .sts.Complexity import ComplexityTest
from .sts.CumulativeSum import CumulativeSums
from .sts.FrequencyTest import FrequencyTest
from .sts.Matrix import Matrix
from .sts.RandomExcursions import RandomExcursions
from .sts.RunTest import RunTest
from .sts.Serial import Serial
from .sts.Spectral import SpectralTest
from .sts.TemplateMatching import TemplateMatching
from .sts.Universal import Universal

ALPHA = 0.01

# Version of the p-value computation (field "sts" in records.jsonl and meta.json); records without the field are "legacy".
STS_VERSION = "2026-11-10"
LEGACY_VERSION = "legacy"


def record_bits(rec: dict) -> int:
    """Sequence length of a record: the field n, or bytes × 8 for records without it."""
    if rec.get("n") is not None:
        return int(rec["n"])
    return int(rec["bytes"]) * 8


def record_version(rec: dict) -> str:
    return rec.get("sts", LEGACY_VERSION)


def check_records(records: list[dict], expected_bits: int | None = None) -> list[str]:
    """Integrity problems of a set of records: different lengths, length not as in the protocol, mixed computation versions."""
    problems = []
    lengths = sorted({record_bits(r) for r in records})
    versions = sorted({record_version(r) for r in records})
    if len(lengths) > 1:
        problems.append(f"records with different sequence lengths: {lengths}")
    if expected_bits is not None and any(n != expected_bits for n in lengths):
        problems.append(f"length {lengths} does not match the protocol ({expected_bits} bits)")
    if len(versions) > 1:
        problems.append(f"mixed STS computation versions: {versions}")
    return problems
_DATA = Path(__file__).resolve().parent / "sts" / "data"
TEMPLATE_FILES = {"full": (_DATA / "template9.txt", 9), "60": (_DATA / "template6.txt", 6)}

RE_STATES = ["-4", "-3", "-2", "-1", "+1", "+2", "+3", "+4"]
REV_STATES = [f"{v:+d}" for v in range(-9, 10) if v != 0]

# Test families (15) in the order of NIST SP 800-22
FAMILIES = [
    ("Frequency", "Frequency (Monobit) Test"),
    ("BlockFrequency", "Frequency Test within a Block"),
    ("Runs", "Runs Test"),
    ("LongestRun", "Test for the Longest Run of Ones in a Block"),
    ("Rank", "Binary Matrix Rank Test"),
    ("FFT", "Discrete Fourier Transform (Spectral) Test"),
    ("NonOverlappingTemplate", "Non-overlapping Template Matching Test"),
    ("OverlappingTemplate", "Overlapping Template Matching Test"),
    ("Universal", "Maurer's Universal Statistical Test"),
    ("LinearComplexity", "Linear Complexity Test"),
    ("Serial", "Serial Test"),
    ("ApproximateEntropy", "Approximate Entropy Test"),
    ("CumulativeSums", "Cumulative Sums Test"),
    ("RandomExcursions", "Random Excursions Test"),
    ("RandomExcursionsVariant", "Random Excursions Variant Test"),
]
RE_FAMILIES = ("RandomExcursions", "RandomExcursionsVariant")
TEST_NO = {fam: i for i, (fam, _t) in enumerate(FAMILIES, 1)}   # test number 1..15 according to SP 800-22


def test_no(test_id: str) -> int:
    return TEST_NO[family_of(test_id)]


def templates(mode: str) -> list[str]:
    path, size = TEMPLATE_FILES[mode]
    return list(TemplateMatching.load_template_patterns(template_file=str(path), pattern_size=size))


def test_ids(mode: str) -> list[str]:
    """All check identifiers of the mode (188 or 60) in NIST order."""
    ids = ["Frequency", "BlockFrequency", "Runs", "LongestRun", "Rank", "FFT"]
    ids += [f"NonOverlappingTemplate[{t}]" for t in templates(mode)]
    ids += ["OverlappingTemplate", "Universal", "LinearComplexity", "Serial[1]", "Serial[2]",
            "ApproximateEntropy", "CumulativeSums[F]", "CumulativeSums[R]"]
    ids += [f"RandomExcursions[{s}]" for s in RE_STATES]
    ids += [f"RandomExcursionsVariant[{s}]" for s in REV_STATES]
    return ids


def family_of(test_id: str) -> str:
    return test_id.split("[", 1)[0]


def bytes_to_bits(data: bytes) -> str:
    return "".join(f"{b:08b}" for b in data)


def cycles_count(bits: str) -> int:
    """J is the number of cycles of the random walk according to SP 800-22 (Section 2.14.4, step 4).

    Each return of the partial sum to zero completes a cycle; if the walk does not end at zero,
    the last (incomplete) cycle is added. If s_n = 0, the last cycle is already counted by the return to zero.
    """
    s, zeros = 0, 0
    for ch in bits:
        s += 1 if ch == "1" else -1
        if s == 0:
            zeros += 1
    return zeros + (1 if s != 0 else 0)


def re_applicable(j: int, n: int) -> bool:
    return j >= max(0.005 * math.sqrt(n), 500)


def run_battery(bits: str, mode: str = "full") -> dict:
    """Returns {"n": length, "J": cycles, "p": {test_id: p-value}}."""
    if mode not in TEMPLATE_FILES:
        raise ValueError("mode: full or 60")
    n = len(bits)
    p: dict[str, float] = {}
    p["Frequency"] = float(FrequencyTest.monobit_test(bits)[0])
    p["BlockFrequency"] = float(FrequencyTest.block_frequency(bits, block_size=128)[0])
    p["Runs"] = float(RunTest.run_test(bits)[0])
    p["LongestRun"] = float(RunTest.longest_one_block_test(bits)[0])
    p["Rank"] = float(Matrix.binary_matrix_rank_text(bits)[0])
    p["FFT"] = float(SpectralTest.spectral_test(bits)[0])
    for pattern, pv, _ in TemplateMatching.non_overlapping_test_many(bits, template_patterns=templates(mode), block=8):
        p[f"NonOverlappingTemplate[{pattern}]"] = float(pv)
    p["OverlappingTemplate"] = float(TemplateMatching.overlapping_patterns(bits)[0])
    p["Universal"] = float(Universal.statistical_test(bits)[0])
    p["LinearComplexity"] = float(ComplexityTest.linear_complexity_test(bits, block_size=500)[0])
    (p1, _), (p2, _) = Serial.serial_test(bits, pattern_length=16)
    p["Serial[1]"], p["Serial[2]"] = float(p1), float(p2)
    p["ApproximateEntropy"] = float(ApproximateEntropy.approximate_entropy_test(bits, pattern_length=10)[0])
    p["CumulativeSums[F]"] = float(CumulativeSums.cumulative_sums_test(bits, mode=0)[0])
    p["CumulativeSums[R]"] = float(CumulativeSums.cumulative_sums_test(bits, mode=1)[0])

    j = cycles_count(bits)
    for state, _x, _obs, pv, _ in RandomExcursions.random_excursions_test(bits):
        p[f"RandomExcursions[{state}]"] = float(pv)
    rev = {}
    for state, _x, _cnt, pv, _ in RandomExcursions.variant_test(bits):
        rev[f"{int(float(state)):+d}"] = float(pv)
    for s in REV_STATES:
        # A state never visited by the walk is skipped in the sts implementation;
        # according to NIST, its count is 0: p = erfc(J / sqrt(2J(4|x|-2))).
        if s not in rev:
            x = abs(int(s))
            rev[s] = math.erfc(j / math.sqrt(2 * j * (4 * x - 2)))
        p[f"RandomExcursionsVariant[{s}]"] = rev[s]
    return {"n": n, "J": j, "p": p}
