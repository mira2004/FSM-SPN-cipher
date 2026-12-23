"""Tests: python -m unittest discover tests"""

import hashlib
import json
import random
import unittest
from pathlib import Path

from fsm_cipher import FSMCipher
from fsm_cipher import automata as fa
from fsm_cipher.key_schedule import AES_SBOX, expand_key
from fsm_cipher.matrix import to_bytes, to_matrix

HERE = Path(__file__).resolve().parent


class TestFSMCipher(unittest.TestCase):
    KEY = bytes(range(16))
    PLAIN = bytes.fromhex("00112233445566778899aabbccddeeff")

    def test_known_vector(self):
        """Test vector for the key 00..0F (README)."""
        c = FSMCipher(self.KEY)
        ct = "E28C68C291985D30368972139460DBC7"
        self.assertEqual(c.encrypt_block(self.PLAIN).hex().upper(), ct)
        self.assertEqual(c.decrypt_block(bytes.fromhex(ct)), self.PLAIN)

    def test_reference_vectors(self):
        """302 reference vectors."""
        for v in json.loads((HERE / "reference_vectors.json").read_text()):
            c = FSMCipher(bytes.fromhex(v["key"]))
            ct = c.encrypt_block(bytes.fromhex(v["plaintext"]))
            self.assertEqual(ct.hex().upper(), v["ciphertext"])
            self.assertEqual(c.decrypt_block(ct), bytes.fromhex(v["plaintext"]))

    def test_roundtrip(self):
        rng = random.Random(1)
        for _ in range(200):
            k = bytes(rng.randrange(256) for _ in range(16))
            p = bytes(rng.randrange(256) for _ in range(16))
            c = FSMCipher(k)
            self.assertEqual(c.decrypt_block(c.encrypt_block(p)), p)

    def test_aes128_key_expansion(self):
        """FIPS 197, Appendix A.1: k_10 for the key 2B7E1516...09CF4F3C."""
        rk = expand_key(bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"), rounds=10)
        self.assertEqual(rk[10].hex(), "d014f9a8c9ee2589e13f0cc8b6630ca6")

    def test_key_schedule_sbox(self):
        """SubWord of the key expansion is the substitution S_0 of A_sigma."""
        k = bytes(range(16))
        self.assertEqual(FSMCipher(k).round_keys, expand_key(k, fa.S[0]))
        self.assertNotEqual(fa.S[0], list(AES_SBOX))

    def test_layers_invertible(self):
        rng = random.Random(2)
        for _ in range(100):
            x = bytes(rng.randrange(256) for _ in range(16))
            k = bytes(rng.randrange(256) for _ in range(16))
            r = rng.randrange(1, 9)
            y, _ = fa.fa_sub(x, k, r)
            self.assertEqual(fa.inv_fa_sub(y, k, r)[0], x)
            for q in range(4):
                m = fa.fa_byte_permute(to_matrix(x), q)
                self.assertEqual(to_bytes(fa.inv_fa_byte_permute(m, q)), x)
            q0 = rng.randrange(32)
            self.assertEqual(to_bytes(fa.inv_fa_diffuse(fa.fa_diffuse(to_matrix(x), q0), q0)), x)

    def test_mu_groups(self):
        """Each state of A_mu partitions the 16 positions into 4 groups of 4."""
        g = fa.MU_GROUPS[2]
        self.assertEqual(g[1], ((0, 1), (1, 2), (2, 3), (3, 0)))
        self.assertEqual(g[2], ((1, 0), (2, 1), (3, 2), (0, 3)))
        for q in range(4):
            cells = [p for grp in fa.MU_GROUPS[q] for p in grp]
            self.assertEqual(sorted(cells), [(i, j) for i in range(4) for j in range(4)])

    def test_shifts(self):
        self.assertEqual(fa.MU_SHIFTS, (1, 1, 2, 3))

    def test_no_fixed_positions(self):
        """No matrix position stays in place in any state of A_mu."""
        x = bytes(range(16))
        for q in range(4):
            self.assertEqual(fa.mu_fixed_positions(q), [])
            y = to_bytes(fa.fa_byte_permute(to_matrix(x), q))
            self.assertEqual(sorted(y), sorted(x))
            self.assertTrue(all(a != b for a, b in zip(x, y)))

    def test_shift_direction(self):
        """q0: m'[i][j] = m[i][(j + s_i) mod 4]; q1: m'[i][j] = m[(i + s_j) mod 4][j]."""
        m = [[4 * i + j for j in range(4)] for i in range(4)]
        s = fa.MU_SHIFTS
        out = fa.fa_byte_permute(m, 0)
        for i in range(4):
            for j in range(4):
                self.assertEqual(out[i][j], m[i][(j + s[i]) % 4])
        out = fa.fa_byte_permute(m, 1)
        for i in range(4):
            for j in range(4):
                self.assertEqual(out[i][j], m[(i + s[j]) % 4][j])

    def test_seed_bytes(self):
        """n_0 = h_31, q_rho,0 = h_30 mod 32, q_mu,0 = h_29 mod 4, h = SHA256(k_r || byte(r))."""
        rng = random.Random(5)
        for _ in range(50):
            c = FSMCipher(bytes(rng.randrange(256) for _ in range(16)))
            for r in range(1, 9):
                h = hashlib.sha256(c.round_keys[r] + bytes([r])).digest()
                self.assertEqual(c.context[r].n0, h[31])
                self.assertEqual(c.context[r].q_rho0, h[30] & 31)
            h1 = hashlib.sha256(c.round_keys[1] + bytes([1])).digest()
            self.assertEqual(c.mu_forward[1].q_start, h1[29] & 3)

    def test_mu_schedule(self):
        """The permutation of round r is selected by q_mu^(r) = delta_mu(q_mu,0^(r), u^(r))."""
        rng = random.Random(6)
        for _ in range(50):
            rk = expand_key(bytes(rng.randrange(256) for _ in range(16)), fa.S[0])
            sched = fa.mu_schedule(rk, 8)
            self.assertEqual(sched[1].q_start, fa.seed_mu(rk[1], 1))
            for r in range(1, 9):
                self.assertEqual(sched[r].q_next, fa.delta_mu(sched[r].q_start, sched[r].u))
                if r < 8:
                    self.assertEqual(sched[r + 1].q_start, sched[r].q_next)

    def test_inverse_sigma(self):
        for j in range(16):
            for q in range(256):
                self.assertEqual(fa.delta_sigma_inv(fa.delta_sigma(q, j), j), q)
                self.assertEqual(fa.delta_sigma(fa.delta_sigma_inv(q, j), j), q)
        for n in range(256):
            for q in range(0, 256, 17):
                self.assertEqual(fa.byte_delta_sigma_inv(fa.byte_delta_sigma(q, n), n), q)

    def test_inverse_mu_table(self):
        """Transition function of A_mu^-1 (columns u = 00, 01, 10, 11)."""
        expected = {0: [0, 3, 2, 1], 1: [1, 0, 3, 2], 2: [2, 1, 0, 3], 3: [3, 2, 1, 0]}
        for q, row in expected.items():
            self.assertEqual([fa.delta_mu_inv(q, u) for u in range(4)], row)
            for u in range(4):
                self.assertEqual(fa.delta_mu_inv(fa.delta_mu(q, u), u), q)

    def test_inverse_mu_chain(self):
        """A_mu^-1 starting from q_mu^(R) recovers the states of all rounds."""
        rng = random.Random(4)
        for _ in range(50):
            rk = expand_key(bytes(rng.randrange(256) for _ in range(16)), fa.S[0])
            fwd = fa.mu_schedule(rk, 8)
            self.assertEqual(fa.mu_inverse_schedule(rk, 8, fwd[8].q_next), fwd)

    def test_inverse_rho(self):
        """(q, u) -> (q', v) in A_rho  =>  (q, v) -> (q', u) in A_rho^-1."""
        for q in range(32):
            for u in range(16):
                q_next, v = fa.delta_rho(q, u), fa.lambda_rho(q, u)
                self.assertEqual(v, fa.PI[q][u])
                self.assertEqual(q_next, fa.TAU[v][q])
                self.assertEqual((fa.delta_rho_inv(q, v), fa.lambda_rho_inv(q, v)), (q_next, u))

    def test_trace_inverse_matches(self):
        c = FSMCipher(self.KEY)
        enc, dec = [], []
        ct = c.encrypt_block(self.PLAIN, enc)
        self.assertEqual(c.decrypt_block(ct, dec), self.PLAIN)
        self.assertEqual(len(enc), len(dec))


if __name__ == "__main__":
    unittest.main()
