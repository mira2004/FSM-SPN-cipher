"""Tests of the statistical experiment infrastructure (without running the NIST tests on ciphertexts).

  python -m unittest tests.test_experiments
"""

import unittest

from experiments.nist import battery, datasets
from experiments.nist.summarize import min_passes, uniformity_pt
from fsm_cipher import FSMCipher
from reference.aes128 import AES128


class TestAES(unittest.TestCase):
    def test_fips197(self):
        """FIPS 197: Appendix C.1 and the example of Appendix B."""
        self.assertEqual(AES128(bytes(range(16))).encrypt_block(bytes.fromhex("00112233445566778899aabbccddeeff")).hex(),
                         "69c4e0d86a7b0430d8cdb78070b4c55a")
        self.assertEqual(AES128(bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")).encrypt_block(
            bytes.fromhex("3243f6a8885a308d313198a2e0370734")).hex(), "3925841d02dc09fbdc118597196a0b32")


class TestDatasets(unittest.TestCase):
    def test_density_sets(self):
        lo, hi = datasets.low_density_blocks(), datasets.high_density_blocks()
        self.assertEqual(len(lo), 8257)
        self.assertEqual(len(set(lo)), 8257)
        self.assertEqual(sorted(bin(int.from_bytes(b, "big")).count("1") for b in lo)[-1], 2)
        self.assertTrue(all(bytes(x ^ 0xFF for x in a) == b for a, b in zip(lo, hi)))

    def test_bbs_deterministic(self):
        self.assertEqual(datasets.generate_keys(3, 7), datasets.generate_keys(3, 7))
        self.assertNotEqual(datasets.generate_keys(3, 7), datasets.generate_keys(3, 8))

    def test_stream_length_and_repeatability(self):
        ctx = datasets.prepare("cbc-zero", 1, 2)
        fsm = lambda k: FSMCipher(k)  # noqa: E731
        s1 = datasets.build_stream(ctx, 0, fsm)
        self.assertEqual(len(s1) * 8, 1_048_576)
        self.assertEqual(s1, datasets.build_stream(datasets.prepare("cbc-zero", 1, 2), 0, fsm))
        self.assertNotEqual(s1, datasets.build_stream(ctx, 1, fsm))

    def test_sequence_lengths(self):
        """NISTIR 6390, Table 2: 2^20 bits; for the four density categories, 8257 blocks (1,056,896 bits)."""
        want = {"key-avalanche": 1_048_576, "plaintext-avalanche": 1_048_576, "pt-ct-correlation": 1_048_576,
                "cbc-zero": 1_048_576, "random-bbs": 1_048_576, "low-density": 1_056_896,
                "high-density": 1_056_896, "low-density-keys": 1_056_896, "high-density-keys": 1_056_896}
        for c, n in want.items():
            self.assertEqual(datasets.bits_per_sequence(c), n, c)
        ctx = datasets.prepare("random-bbs", 1, 1)
        self.assertEqual(len(datasets.build_stream(ctx, 0, AES128)) * 8, 1_048_576)

    def test_protocol_sizes(self):
        self.assertEqual({c.key: c.sequences for c in datasets.CATEGORIES.values()}["cbc-zero"], 300)
        self.assertEqual(len(datasets.CATEGORIES), 9)


class TestSummaryRules(unittest.TestCase):
    def test_check_counts(self):
        self.assertEqual(len(battery.test_ids("full")), 188)
        self.assertEqual(len(battery.test_ids("60")), 60)

    def test_proportion_thresholds(self):
        """SP 800-22 Section 4.2.1 with α = 0.01 (124/128, 292/300, 375/384)."""
        self.assertEqual(min_passes(128, 0.01), 124)
        self.assertEqual(min_passes(300, 0.01), 292)
        self.assertEqual(min_passes(384, 0.01), 375)

    def test_uniformity(self):
        self.assertGreater(uniformity_pt([(i + 0.5) / 100 for i in range(100)]), 0.99)
        self.assertLess(uniformity_pt([0.05] * 100), 1e-4)
        self.assertIsNone(uniformity_pt([0.5] * 10))

    def test_excursions_applicability(self):
        n = 1_048_576
        self.assertTrue(battery.re_applicable(500, n))
        self.assertFalse(battery.re_applicable(499, n))


if __name__ == "__main__":
    unittest.main()


def _reference_cycles(bits: str) -> tuple[int, list[int]]:
    """Direct count according to SP 800-22 Section 2.14.4: cycles between zeros S' = 0, S_1..S_n, 0 without an empty cycle."""
    s, walk = 0, []
    for ch in bits:
        s += 1 if ch == "1" else -1
        walk.append(s)
    zeros = sum(1 for v in walk if v == 0)
    return zeros + (1 if walk[-1] != 0 else 0), walk


class TestRandomExcursionsCycles(unittest.TestCase):
    """Number of cycles J for s_n = 0 and s_n != 0 (the "extra cycle" error, fixed on 2026-11-10)."""

    @staticmethod
    def _bits(seed: int, n: int, end_at_zero: bool) -> str:
        import random
        rnd = random.Random(seed)
        bits = [rnd.choice("01") for _ in range(n)]
        ones = bits.count("1")
        if end_at_zero:          # equalize the numbers of ones and zeros without touching the beginning
            i = n - 1
            while ones != n // 2:
                want = "0" if ones > n // 2 else "1"
                if bits[i] != want:
                    bits[i] = want
                    ones += 1 if want == "1" else -1
                i -= 1
        return "".join(bits)

    def test_cycles_count(self):
        for seed in range(6):
            for end0 in (True, False):
                b = self._bits(seed, 20_000, end0)
                j, walk = _reference_cycles(b)
                self.assertEqual(walk[-1] == 0, end0)
                self.assertEqual(battery.cycles_count(b), j)

    def test_variant_uses_reference_j(self):
        import math
        from experiments.nist.sts.RandomExcursions import RandomExcursions
        for seed in range(4):
            for end0 in (True, False):
                b = self._bits(100 + seed, 20_000, end0)
                j, walk = _reference_cycles(b)
                for state, _x, count, p, _ in RandomExcursions.variant_test(b):
                    x = int(float(state))
                    self.assertEqual(count, sum(1 for v in walk if v == x))
                    ref = math.erfc(abs(count - j) / math.sqrt(2 * j * (4 * abs(x) - 2)))
                    self.assertAlmostEqual(p, ref, places=12)

    def test_excursions_uses_reference_cycles(self):
        from scipy.special import gammaincc
        from experiments.nist.sts.RandomExcursions import RandomExcursions
        for seed in range(4):
            for end0 in (True, False):
                b = self._bits(200 + seed, 20_000, end0)
                j, walk = _reference_cycles(b)
                # number of visits to each state in each cycle
                cycles, cur = [], []
                for v in walk:
                    if v == 0:
                        cycles.append(cur)
                        cur = []
                    else:
                        cur.append(v)
                if walk[-1] != 0:
                    cycles.append(cur)
                self.assertEqual(len(cycles), j)
                got = {s: p for s, _x, _o, p, _ in RandomExcursions.random_excursions_test(b)}
                for x in (-4, -3, -2, -1, 1, 2, 3, 4):
                    nu = [0] * 6
                    for c in cycles:
                        nu[min(c.count(x), 5)] += 1
                    pi = [RandomExcursions.get_pi_value(k, x) for k in range(6)]
                    chi2 = sum((nu[k] - j * pi[k]) ** 2 / (j * pi[k]) for k in range(6))
                    self.assertAlmostEqual(got[f"{x:+d}"], gammaincc(2.5, chi2 / 2), places=10)


class TestResultIntegrity(unittest.TestCase):
    """Mixed lengths and computation versions in one folder are neither resumed nor summarized (2026-11-10)."""

    def _folder(self, tmp, recs, category="random-bbs"):
        import json, os
        d = os.path.join(tmp, f"{category}_seed5")
        os.makedirs(d)
        meta = {"category": category, "seed": 5, "sequences": 2, "mode": "none",
                "bit_order": "msb", "title": "t", "title_ru": "t"}
        with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
        with open(os.path.join(d, "records.jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
        return d

    def test_check_records(self):
        new = {"bytes": 131072, "sts": battery.STS_VERSION}
        old_len = {"bytes": 130048}                              # 8128 blocks, records without the field n
        self.assertEqual(battery.record_bits(old_len), 1_040_384)
        self.assertEqual(battery.check_records([new, new], 1_048_576), [])
        self.assertTrue(battery.check_records([new, {**old_len, "sts": battery.STS_VERSION}], 1_048_576))
        self.assertTrue(battery.check_records([new, {"bytes": 131072}], 1_048_576))   # legacy + new version

    def _run(self, out, *extra):
        import os, subprocess, sys
        return subprocess.run([sys.executable, "-m", "experiments.nist.run_category", "--category", "random-bbs",
                               "--seed", "5", "--sequences", "2", "--mode", "none", "--algorithms", "aes",
                               "--out", out, *extra], capture_output=True, text=True, encoding="utf-8",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})

    def test_resume_refuses_mixed(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            # the first record has the correct length, the second the old one (8128 blocks): previously only the first was checked
            d = self._folder(tmp, [{"idx": 0, "algorithm": "aes", "bytes": 131072, "sts": battery.STS_VERSION},
                                   {"idx": 1, "algorithm": "aes", "bytes": 130048, "sts": battery.STS_VERSION}])
            r = self._run(d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("1040384", r.stderr.replace(" ", ""))
        with tempfile.TemporaryDirectory() as tmp:
            # correct length, but records of another computation version and unfinished tasks
            d = self._folder(tmp, [{"idx": 0, "algorithm": "aes", "bytes": 131072}])
            r = self._run(d)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("legacy", r.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            # clean folder: the run succeeds, each record gets the computation version
            import json, os
            d = os.path.join(tmp, "ok")
            r = self._run(d)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(d, "records.jsonl"), encoding="utf-8") as fh:
                recs = [json.loads(x) for x in fh]
            self.assertTrue(all(x["sts"] == battery.STS_VERSION and x["bytes"] == 131072 for x in recs))

    def test_summarize_refuses_mixed(self):
        import tempfile
        from pathlib import Path
        from experiments.nist.summarize import load
        with tempfile.TemporaryDirectory() as tmp:
            d = self._folder(tmp, [{"idx": 0, "algorithm": "aes", "bytes": 131072, "n": 1048576, "J": 600, "p": {}},
                                   {"idx": 1, "algorithm": "aes", "bytes": 130048, "n": 1040384, "J": 600, "p": {}}])
            with self.assertRaises(SystemExit):
                load(Path(d))

    def test_resume_checks_meta_before_done(self):
        """A finished folder with seed=7 is not taken for seed=13 (meta.json is checked before "already done")."""
        import json, os, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = self._folder(tmp, [{"idx": i, "algorithm": "aes", "bytes": 131072, "sts": battery.STS_VERSION}
                                   for i in range(2)])
            with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
            meta["seed"] = 7
            with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
                json.dump(meta, f)
            r = self._run(d)                                   # seed 5 requested
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("seed=7", r.stderr)


class TestDensityKeyCache(unittest.TestCase):
    def test_low_and_high_density_keys_in_one_process(self):
        """Low and High Density Keys in one process with one factory give the streams of their own keys."""
        lo = datasets.prepare("low-density-keys", 3, 1)
        hi = datasets.prepare("high-density-keys", 3, 1)
        s_lo = datasets.build_stream(lo, 0, AES128)
        s_hi = datasets.build_stream(hi, 0, AES128)
        p = hi.keys[0]
        ref_hi = b"".join(AES128(k).encrypt_block(p) for k in hi.blocks)
        self.assertEqual(s_hi, ref_hi)
        self.assertNotEqual(s_lo, s_hi)
        self.assertEqual(datasets.build_stream(lo, 0, AES128), s_lo)


class TestPartialRounds(unittest.TestCase):
    """Partial-round testing: intermediate outputs of FSM and AES-128."""

    def test_aes_round_states_fips197_appendix_b(self):
        c = AES128(bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"))
        p = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
        self.assertEqual(c.encrypt_rounds(p, 1).hex(), "a49c7ff2689f352b6b5bea43026a5049")   # start of round 2
        self.assertEqual(c.encrypt_rounds(p, 10), c.encrypt_block(p))

    def test_fsm_round_outputs(self):
        from fsm_cipher import FSMCipher
        from fsm_cipher.cipher import ADD_ROUND_KEY
        from experiments.nist.run_category import _FSMRounds
        c = FSMCipher(bytes(range(16)))
        p = bytes(range(16, 32))
        trace = []
        ct = c.encrypt_block(p, trace=trace)
        after = {s.round: bytes(s.output) for s in trace if s.stage == ADD_ROUND_KEY}
        for r in range(1, 9):
            self.assertEqual(_FSMRounds(c, r).encrypt_block(p), after[r])
        self.assertEqual(_FSMRounds(c, 8).encrypt_block(p), ct)
        self.assertNotEqual(_FSMRounds(c, 1).encrypt_block(p), ct)

