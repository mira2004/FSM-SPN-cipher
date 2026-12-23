# SAC and avalanche effect

One pass gives two tests for the FSM cipher and AES-128 (reference), for the plaintext (PT) and the key (KEY),
for each round (FSM 1–8, AES 1–10):

* **SAC**: 128×128 matrices $\hat p_{ij} = \Pr[c_j \text{ changes} \mid \text{input bit } i \text{ is inverted}]$;
* **avalanche effect**: Hamming distance between the outputs when input bit $i$ is inverted.

Methodology after Huseynli et al., *Cryptography* 2026, 10(4), 52; parameters are in `protocol.json`.

## Usage (from the repository root)

The comparison of the FSM cipher and AES-128 is reproduced with an explicit `--seed 1` (the default is 2026);
the significance level is set by the `family` field in `protocol.json`:

```
python -m experiments.sac.run_sac --algo fsm --matrix pt  --seed 1 --workers 0
python -m experiments.sac.run_sac --algo fsm --matrix key --seed 1 --workers 0
python -m experiments.sac.run_sac --algo aes --matrix pt  --seed 1 --workers 0
python -m experiments.sac.run_sac --algo aes --matrix key --seed 1 --workers 0
python -m experiments.sac.summarize
```

If `results/<algo>_<matrix>` already contains a run with other parameters (seed, N), the program refuses
to continue: specify another `--results` folder.

An interrupted run is resumed by the same command (finished chunks are in `results/<algo>_<matrix>/chunks`).

## SAC criterion

* Exact two-sided binomial test of each cell with the Bonferroni correction for $M = 16\,384$ cells,
  $\alpha = 0.01$. A cell is rejected if $|n_{ij} - N/2| \ge d^*$, where $d^*$ is the smallest deviation with
  $P(|X - N/2| \ge d^*) \le \alpha/M$, $X \sim \mathrm{Bin}(N, 1/2)$. A matrix passes if no cell is rejected.
* With $N = 10^5$ and `family = matrix`: $d^* = 790$ ($|\hat p_{ij} - 0.5| \ge 0.0079$); a bias of 0.01
  in one cell is detected with power 90.85% (`stats.power_exact`).
* Descriptive (without p-values, the cells are dependent): the number of cells with $|z|>3$ and its expected value (≈ 44.2);
  $\sigma\sqrt{2\ln M}$ is the typical maximum for random data.

## Avalanche criterion

* Ideal: distance $\sim \mathrm{Bin}(128, 1/2)$, mean 64, standard deviation $\sqrt{32} = 5.657$.
* For each input bit: chi-square goodness-of-fit test of the distance histogram against $\mathrm{Bin}(128, 1/2)$
  (groups with expected frequency ≥ 20; 41 groups for $N = 10^5$), $\alpha = 0.01$ with the Bonferroni correction for
  128 input bits (rejection if $p < 7.8\cdot10^{-5}$). The calibration was verified by simulation.
* Descriptive: mean and standard deviation for each input bit and overall.

## Significance level and rounds (`family` in `protocol.json`)

* `"matrix"`: $\alpha = 0.01$ for each matrix, i.e., for each round separately. With 8–10 rounds
  and two tests (16–20 checks per run), the probability of at least one false rejection somewhere
  in the run can reach 15–18%.
* `"run"` (set in `protocol.json` and used for the results in the article): $\alpha = 0.01$ for all rounds of a run together
  (an additional Bonferroni correction for the number of rounds $R$).
  With $N = 10^5$: $d^* = 851$ (FSM, 8 rounds) and 857 (AES, 10 rounds); a bias of 0.01 is detected
  with power 82.79% and 81.80%, a bias of 0.0106 with power 0.9.

The data do not depend on this choice (the criterion is applied to the saved counts); the choice is fixed before the run.
The saturation round is the smallest $r$ from which the criterion holds in all subsequent rounds.

## Results

`results/<algo>_<matrix>/`: `counts.npy` (SAC counts [round, i, j]), `hd_hist.npy` (distance histograms
[round, i, h]), `stats.json`.

`results/summary/`:
* `run_parameters.csv` and the `protocol` sheet in Excel: the actual parameters of each series (FSM PT, FSM KEY,
  AES PT, AES KEY): seed, N and rounds from `meta.json`; `family`, significance level and thresholds from `stats.json`;
* `sac_summary.csv|xlsx`, `sac_table.tex`, `matrices/sac_<algo>_<matrix>_r<r>.csv` (full matrices $\hat p_{ij}$:
  row is the input bit $i$, column is the output bit $j$);
* `avalanche_summary.csv`, `avalanche_per_bit.csv` (mean, standard deviation and p for each input bit),
  `avalanche_table.tex`;
* `figures/sac_rounds.png`, `figures/sac_<algo>_<matrix>_r<r>.png` (heat maps, scale ± threshold),
  `figures/avalanche_rounds.png`, `figures/avalanche_hist_<algo>_<matrix>_r<r>.png`.

The outputs of intermediate AES rounds are given by `AES128.encrypt_rounds` in `reference/aes128.py`.

In this repository, the SAC results of the article are in `results_fsmv2_run_seed1/`, and the BIC results are in `bic_results/`.
