# sts: Python implementation of the NIST SP 800-22 Rev. 1a tests

Third-party code. Based on the **NIST Randomness Testsuit** project (Steven Kho Ang, Spence Churchill),
https://github.com/stevenang/randomness_testsuite, MIT license (the `LICENSE` file is kept unchanged).

The implementation is accelerated (template counting, matrix rank, random walks) and extended with the
Non-overlapping Template Matching test for the set of 148 templates (m = 9) and for templates from a file.

Changes relative to the original code:

| File | Change |
|---|---|
| `ApproximateEntropy.py`, `Serial.py` | `from nist.pattern_utils import …` → `from .pattern_utils import …` (relative package import) |
| `RunTest.py` | `from scipy import zeros` → `from numpy import zeros` (the function was removed from newer SciPy versions, the behavior is the same) |
| `RandomExcursions.py` | If the random walk ends at zero ($s_n = 0$), the original code counted an extra empty cycle: in `random_excursions_test` a second zero was appended to $S'$, and in `variant_test` it was `J = (number of zeros) + 1`. The last cycle is now counted only when $s_n \neq 0$, as in SP 800-22 §2.14.4 and NIST STS 2.1.2. This affects sequences with equal numbers of zeros and ones (probability ≈ $\sqrt{2/(\pi n)}$ ≈ 0.08% for $n = 2^{20}$). The verification against Appendix B did not change (62 + 2 of 64). Test: `tests/test_experiments.py`, class `TestRandomExcursionsCycles`. |

The graphical interface (`GUI.py`, `Main.py`) and auxiliary scripts were not carried over.

`data/`:
* `template9.txt`: 148 aperiodic templates of length 9 (as in NIST STS 2.1.2);
* `template6.txt`: 20 templates of length 6 (the "60 checks" mode);
* `data.e`, `data.pi`, `data.sqrt2`, `data.sqrt3`: NIST STS reference sequences for verifying
  the implementation against Appendix B of SP 800-22 (`python -m experiments.nist.check_sts_reference`).
