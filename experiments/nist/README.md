# Statistical testing of the FSM cipher (NIST SP 800-22)

Nine categories of test data following the AES finalist evaluation methodology (Soto, Bassham, NISTIR 6483),
the full NIST SP 800-22 Rev. 1a battery, comparison with AES-128. Parameters are in `protocol.json` (the BBS generator seed of each category is in the `seeds` field).

## Installation

```bash
pip install -r experiments/nist/requirements.txt
```

All commands are run from the repository root.

## Usage

```bash
python -m unittest discover tests                    # cipher, AES-128, summary rules
python -m experiments.nist.check_sts_reference       # test implementation against SP 800-22 Appendix B
python -m experiments.nist.run_all --workers 0       # 9 categories with the seeds from protocol.json + summary
```

One category:

```bash
python -m experiments.nist.run_category --category cbc-zero --seed <seed> --workers 0
python -m experiments.nist.summarize --seed <seed>
```

Partial-round testing:

```bash
python -m experiments.nist.prt --sequences 300 --mode full --criterion soto2000 --workers 0
```

An interrupted run resumes from where it stopped when the same command is run again.
`--workers 0` uses all cores except one.

## Results

* `results/summary.xlsx`: final summary for the nine categories.
* `results_prt_soto300_r1-4/`: summaries of the partial-round testing.

## Files

| File | Purpose |
|---|---|
| `datasets.py` | generators of the 9 categories |
| `bbs.py` | Blum-Blum-Shub generator |
| `battery.py` | 188 (or 60) NIST checks for one sequence |
| `run_category.py`, `run_all.py` | running the tests |
| `summarize.py` | second-level analysis: pass proportion, uniformity P_T, applicability of Random Excursions |
| `prt.py` | partial-round testing |
| `plot_nist_uniformity.py` | heat map of the minimum P_T from summary.xlsx |
| `check_sts_reference.py` | verification of the test implementation against Appendix B of SP 800-22 |
| `sts/` | Python implementation of the NIST tests (third-party code, MIT, see `sts/README.md`) |
| `../../reference/aes128.py` | reference AES-128 |
