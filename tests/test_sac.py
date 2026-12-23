"""Tests of the SAC module (without a full run).

  python -m unittest tests.test_sac
"""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from experiments.sac import run_sac, stats
from fsm_cipher import FSMCipher
from reference.aes128 import AES128


class TestStats(unittest.TestCase):
    def test_exact_threshold(self):
        """N = 100,000, alpha = 0.01, 128x128: exact threshold |n - N/2| >= 790 (the normal approximation would give 789)."""
        self.assertEqual(stats.critical_deviation(100_000, 0.01, 16384), 790)
        self.assertLessEqual(stats.tail_two_sided(790, 100_000), 0.01 / 16384)
        self.assertGreater(stats.tail_two_sided(789, 100_000), 0.01 / 16384)
        self.assertEqual(stats.critical_deviation(1001, 0.01, 16384) % 1, 0.5)   # odd N

    def test_threshold_with_round_correction(self):
        """family = run: alpha is divided by the number of rounds (FSM 8, AES 10)."""
        self.assertEqual(stats.critical_deviation(100_000, 0.01 / 8, 16384), 851)
        self.assertEqual(stats.critical_deviation(100_000, 0.01 / 10, 16384), 857)

    def test_protocol_power_values(self):
        """The powers in protocol.json agree with the exact computation and are assigned to their mode."""
        pw = run_sac.PROTOCOL["power"]
        n, delta, alpha = pw["samples"], pw["target_deviation"], run_sac.PROTOCOL["alpha"]
        self.assertEqual((n, delta, alpha), (100_000, 0.01, 0.01))
        self.assertAlmostEqual(stats.power_exact(n, delta, alpha, 16384), pw["family_matrix"], places=4)
        self.assertAlmostEqual(stats.power_exact(n, delta, alpha / 8, 16384), pw["family_run_fsm_8_rounds"], places=4)
        self.assertAlmostEqual(stats.power_exact(n, delta, alpha / 10, 16384), pw["family_run_aes_10_rounds"], places=4)
        self.assertEqual(run_sac.PROTOCOL["family"], "run")
        self.assertEqual(run_sac.PROTOCOL["comparison"]["seed"], 1)
        self.assertEqual(stats.power_exact(8, 0.01, 0.01, 16384), 0.0)      # too few samples

    def test_sample_size(self):
        """N = 100,000: a bias of 0.01 is detected with power at least 0.9 (exact)."""
        self.assertEqual(stats.required_samples(0.01, 0.01, 16384, 0.9), 98266)
        self.assertGreaterEqual(stats.power_exact(100_000, 0.01, 0.01, 16384), 0.9)

    def test_ideal_and_biased(self):
        rng = np.random.default_rng(1)
        n = 100_000
        counts = rng.binomial(n, 0.5, size=(128, 128))
        s = stats.analyze(counts, n)
        self.assertTrue(s["pass"])
        self.assertEqual(s["cells_rejected"], 0)
        self.assertAlmostEqual(s["cells_over_3sigma_expected"], 44.2, delta=1.0)
        counts[5, 7] = n // 2 + 790
        s = stats.analyze(counts, n)
        self.assertFalse(s["pass"])
        self.assertEqual(s["worst_cell"], [5, 7])
        counts[5, 7] = n // 2 - 789
        self.assertTrue(stats.analyze(counts, n)["pass"])

    def test_too_few_samples(self):
        """For very small N the criterion is not applicable: the result is None, not "passed"."""
        self.assertEqual(stats.critical_deviation(8, 0.01, 16384), float("inf"))
        a = stats.analyze(np.full((128, 128), 8), 8)             # all cells always change
        self.assertIsNone(a["pass"])
        self.assertIsNone(a["critical_count_dev"])
        self.assertIsNone(a["cells_rejected"])
        self.assertIsNone(stats.saturation_round({1: a, 2: a}))
        json.dumps(a, allow_nan=False)                           # no Infinity in stats.json

    def test_saturation_round(self):
        res = {1: {"pass": False}, 2: {"pass": True}, 3: {"pass": False}, 4: {"pass": True}, 8: {"pass": True}}
        self.assertEqual(stats.saturation_round(res), 4)
        self.assertIsNone(stats.saturation_round({1: {"pass": False}}))


class TestSampling(unittest.TestCase):
    def test_flip_bit_matches_nist(self):
        try:
            from experiments.nist import datasets
        except ImportError:
            self.skipTest("experiments.nist is not available")
        blk = bytes(range(16))
        for i in (0, 7, 8, 63, 127):
            self.assertEqual(run_sac.flip_bit(blk, i), datasets.flip_bit(blk, i, "msb"))
        self.assertEqual(run_sac.flip_bit(bytes(16), 0)[0], 0x80)


    def test_deterministic(self):
        a = run_sac.chunk_samples(2026, "pt", 3, 10)
        self.assertEqual(a, run_sac.chunk_samples(2026, "pt", 3, 10))
        self.assertNotEqual(a, run_sac.chunk_samples(2026, "key", 3, 10))
        self.assertNotEqual(a, run_sac.chunk_samples(2026, "pt", 4, 10))


class TestRoundOutputs(unittest.TestCase):
    def test_full_rounds(self):
        key, pt = bytes(range(16)), bytes(range(16, 32))
        f = FSMCipher(key)
        self.assertEqual(run_sac.round_outputs("fsm", f, pt, [8]), [f.encrypt_block(pt)])
        self.assertEqual(run_sac.round_outputs("fsm", f, pt, [1, 8])[1], f.encrypt_block(pt))
        a = AES128(key)
        self.assertEqual(run_sac.round_outputs("aes", a, pt, [1, 10]),
                         [a.encrypt_rounds(pt, 1), a.encrypt_block(pt)])

    def test_aes_rounds_fips197(self):
        """FIPS-197, Appendix B: state at the start of rounds 2–5 and the ciphertext."""
        a = AES128(bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"))
        pt = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
        out = run_sac.round_outputs("aes", a, pt, [1, 2, 3, 4, 10])
        self.assertEqual([o.hex() for o in out], [
            "a49c7ff2689f352b6b5bea43026a5049", "aa8f5f0361dde3ef82d24ad26832469a",
            "486c4eee671d9d0d4de3b138d65f58e7", "e0927fe8c86363c0d9b1355085b8be01",
            "3925841d02dc09fbdc118597196a0b32"])

    def test_aes_one_round_locality(self):
        """After 1 round of AES, a change in byte 0 affects only column 0 (bytes 0–3):
        a consistency check of the numbering of input and output bits."""
        pts, keys = run_sac.chunk_samples(7, "pt", 0, 20)
        c, hd = run_sac.chunk_counts("aes", "pt", [1], pts, keys)
        self.assertEqual(c.shape, (1, 128, 128))
        self.assertEqual(hd.shape, (1, 128, 129))
        self.assertTrue((hd[0, :, 33:] == 0).all())           # at most 32 bits change in 1 round
        self.assertEqual(int(c[0, 0:8, 32:].sum()), 0)
        self.assertGreater(int(c[0, 0:8, :32].sum()), 0)


class TestAvalanche(unittest.TestCase):
    def test_histogram_matches_direct_count(self):
        """The distance histograms agree with direct counting on the ciphertexts (key and plaintext)."""
        pts, keys = run_sac.chunk_samples(5, "key", 0, 6)
        for algo, make in (("aes", AES128), ("fsm", FSMCipher)):
            for matrix in ("pt", "key"):
                rounds = [10] if algo == "aes" else [8]
                counts, hd = run_sac.chunk_counts(algo, matrix, rounds, pts, keys, flush=4)
                direct = np.zeros((128, 129), dtype=np.int64)
                for pt, key in zip(pts, keys):
                    base = int.from_bytes(make(key).encrypt_block(pt), "big")
                    for i in range(128):
                        if matrix == "pt":
                            ct = make(key).encrypt_block(run_sac.flip_bit(pt, i))
                        else:
                            ct = make(run_sac.flip_bit(key, i)).encrypt_block(pt)
                        direct[i, bin(int.from_bytes(ct, "big") ^ base).count("1")] += 1
                self.assertTrue((hd[0] == direct).all(), (algo, matrix))
                self.assertTrue((hd[0].sum(axis=1) == 6).all())
                self.assertTrue(((hd[0] * np.arange(129)).sum(axis=1) == counts[0].sum(axis=1)).all())

    def test_cell_counts_match_direct_count(self):
        """Each SAC cell agrees with direct bitwise counting; the FSM rounds are the states after
        AddRoundKey of round r (round 8 is the ciphertext)."""
        from fsm_cipher.cipher import ADD_ROUND_KEY

        def outputs(algo, key, pt, rounds):
            if algo == "aes":
                return [AES128(key).encrypt_rounds(pt, r) for r in rounds]
            trace = []
            ct = FSMCipher(key).encrypt_block(pt, trace=trace)
            ark = {st.round: bytes(st.output) for st in trace if st.stage == ADD_ROUND_KEY}
            self.assertEqual(sorted(ark), list(range(9)))        # round 0 is the initial key addition
            self.assertEqual(ark[8], ct)
            return [ark[r] for r in rounds]

        for algo, rounds in (("aes", [1, 10]), ("fsm", [1, 8])):
            for matrix in ("pt", "key"):
                pts, keys = run_sac.chunk_samples(9, matrix, 0, 2)
                got, _ = run_sac.chunk_counts(algo, matrix, rounds, pts, keys)
                direct = np.zeros_like(got)
                for pt, key in zip(pts, keys):
                    base = outputs(algo, key, pt, rounds)
                    for i in range(128):
                        flipped = bytearray(pt if matrix == "pt" else key)
                        flipped[i // 8] ^= 0x80 >> (i % 8)
                        outs = (outputs(algo, key, bytes(flipped), rounds) if matrix == "pt"
                                else outputs(algo, bytes(flipped), pt, rounds))
                        for k in range(len(rounds)):
                            for j in range(128):
                                if (outs[k][j // 8] ^ base[k][j // 8]) & (0x80 >> (j % 8)):
                                    direct[k, i, j] += 1
                self.assertTrue((got == direct).all(), (algo, matrix))

    def test_groups(self):
        from scipy.stats import binom
        g = stats.hd_groups(100_000)
        self.assertTrue((np.diff(g) >= 0).all())
        expected = np.bincount(g, weights=100_000 * binom.pmf(np.arange(129), 128, 0.5))
        self.assertGreaterEqual(expected.min(), 20)
        self.assertAlmostEqual(expected.sum(), 100_000, places=6)

    def test_ideal_and_dependent(self):
        rng = np.random.default_rng(5)
        n = 100_000
        ideal = np.stack([np.bincount(rng.binomial(128, 0.5, n), minlength=129) for _ in range(128)])
        a = stats.analyze_avalanche(ideal, n)
        self.assertTrue(a["pass"])
        self.assertAlmostEqual(a["ideal_std"], 32 ** 0.5)
        self.assertAlmostEqual(a["mean"], 64, delta=0.01)
        self.assertAlmostEqual(a["std"], 32 ** 0.5, delta=0.01)
        # the output bits change in pairs: the mean 64 is preserved, the std is 8, the criterion rejects
        paired = np.stack([np.bincount(2 * rng.binomial(64, 0.5, n), minlength=129) for _ in range(128)])
        b = stats.analyze_avalanche(paired, n)
        self.assertAlmostEqual(b["mean"], 64, delta=0.02)
        self.assertAlmostEqual(b["std"], 8, delta=0.02)
        self.assertFalse(b["pass"])
        self.assertEqual(b["bits_rejected"], 128)
        # the histogram of one input bit is shifted
        one = ideal.copy()
        one[17] = np.bincount(rng.binomial(128, 0.51, n), minlength=129)
        c = stats.analyze_avalanche(one, n)
        self.assertFalse(c["pass"])
        self.assertEqual(c["bits_rejected"], 1)


class TestRun(unittest.TestCase):
    def test_chunks_and_finalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "aes_key"
            (out / "chunks").mkdir(parents=True)
            cfg = {"algo": "aes", "matrix": "key", "samples": 7, "seed": 1, "chunk": 4, "rounds": [2, 10],
                   "bit_order": "msb", "alpha": 0.01, "format": run_sac.FORMAT}
            run_sac._init(cfg)
            for idx in range(2):
                run_sac._task((idx, str(out)))
            res = run_sac.finalize(out, cfg)
            counts = np.load(out / "counts.npy")
            self.assertEqual(counts.shape, (2, 128, 128))
            self.assertTrue((counts <= 7).all())
            self.assertEqual(set(res["rounds"]), {"2", "10"})
            self.assertEqual(set(res["avalanche"]), {"2", "10"})
            self.assertEqual(res["family"], "matrix")
            self.assertEqual(res["rounds"]["10"]["alpha"], 0.01)
            res_run = run_sac.finalize(out, dict(cfg, family="run"))        # correction for 2 rounds
            self.assertEqual(res_run["rounds"]["10"]["alpha"], 0.005)
            self.assertEqual(res_run["avalanche"]["10"]["alpha"], 0.005)
            res = run_sac.finalize(out, cfg)
            hd = np.load(out / "hd_hist.npy")
            self.assertEqual(hd.shape, (2, 128, 129))
            self.assertTrue((hd.sum(axis=-1) == 7).all())
            self.assertTrue(json.loads((out / "stats.json").read_text(encoding="utf-8"))["rounds"]["10"]["cells"] == 16384)
            (out / "meta.json").write_text(json.dumps(cfg), encoding="utf-8")
            from experiments.sac import summarize
            runs = summarize.load(Path(tmp))
            summarize.write_matrices(runs, Path(tmp) / "m")
            import csv
            # the parameters of a series are taken from meta.json and stats.json, not from protocol.json
            params = summarize.run_parameters(runs)
            self.assertEqual(len(params), 1)
            row = params[0]
            self.assertEqual((row["series"], row["seed"], row["samples"], row["rounds"]), ("AES KEY", 1, 7, "2, 10"))
            self.assertEqual((row["family"], row["alpha_family"], row["alpha_per_round"]), ("matrix", 0.01, 0.01))
            self.assertEqual(row["sac_critical_count_dev"], res["rounds"]["2"]["critical_count_dev"])
            self.assertNotEqual(row["seed"], summarize.PROTOCOL["seed"])
            self.assertNotEqual(row["samples"], summarize.PROTOCOL["samples"])
            av = summarize.avalanche_rows(runs)
            summarize.write_tables(summarize.rows(runs), av, params, Path(tmp))
            with open(Path(tmp) / "run_parameters.csv", encoding="utf-8-sig") as f:
                got = list(csv.DictReader(f))
            self.assertEqual((got[0]["series"], got[0]["seed"], got[0]["samples"]), ("AES KEY", "1", "7"))
            try:
                from openpyxl import load_workbook
            except ImportError:
                load_workbook = None
            if load_workbook:
                ws = load_workbook(Path(tmp) / "sac_summary.xlsx")["protocol"]
                header = [c.value for c in ws[2]]
                values = dict(zip(header, [c.value for c in ws[3]]))
                self.assertEqual((values["series"], values["seed"], values["samples"]), ("AES KEY", 1, 7))
                labels = [r[0].value for r in ws.iter_rows()]
                self.assertNotIn("seed", labels)                      # no common seed and N on the sheet
                self.assertNotIn("samples", labels)
            summarize.write_avalanche(runs, av, Path(tmp))
            self.assertEqual(len(av), 2)
            with open(Path(tmp) / "avalanche_per_bit.csv", encoding="utf-8-sig") as f:
                self.assertEqual(sum(1 for _ in f), 1 + 2 * 128)
            with open(Path(tmp) / "m" / "sac_aes_key_r2.csv", encoding="utf-8") as f:
                rows = list(csv.reader(f))
            self.assertEqual(len(rows), 129)
            self.assertEqual(len(rows[0]), 129)
            self.assertAlmostEqual(float(rows[1 + 3][1 + 5]), counts[0, 3, 5] / 7)


class TestOldResults(unittest.TestCase):
    def test_results_without_histograms(self):
        """A series computed by a version without distance histograms: the SAC summary is built, the avalanche part is empty."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "aes_pt"
            (out / "chunks").mkdir(parents=True)
            cfg = {"algo": "aes", "matrix": "pt", "samples": 4, "seed": 2026, "chunk": 4, "rounds": [10],
                   "bit_order": "msb", "alpha": 0.01, "format": run_sac.FORMAT}
            run_sac._init(cfg)
            run_sac._task((0, str(out)))
            run_sac.finalize(out, cfg)
            (out / "meta.json").write_text(json.dumps({k: cfg[k] for k in cfg if k != "format"}), encoding="utf-8")
            st = json.loads((out / "stats.json").read_text(encoding="utf-8"))
            for k in ("avalanche", "avalanche_saturation_round", "family", "alpha_family", "alpha_per_round"):
                st.pop(k)
            (out / "stats.json").write_text(json.dumps(st), encoding="utf-8")
            (out / "hd_hist.npy").unlink()
            from experiments.sac import summarize
            runs = summarize.load(Path(tmp))
            self.assertIsNone(runs[0]["hd"])
            self.assertEqual(summarize.avalanche_rows(runs), [])
            row = summarize.run_parameters(runs)[0]
            self.assertEqual((row["seed"], row["samples"], row["family"], row["alpha_per_round"]),
                             (2026, 4, "matrix", 0.01))
            summarize.write_tables(summarize.rows(runs), [], [row], Path(tmp))


if __name__ == "__main__":
    unittest.main()
