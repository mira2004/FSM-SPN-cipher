"""Encryption E_K and decryption D_K.

Encryption:
  M^(0) = AddRoundKey(X, k_0)
  r = 1..7: FA-Sub -> FA-BytePermute -> FA-Diffuse -> AddRoundKey(k_r)
  r = 8   : FA-Sub -> FA-BytePermute -> AddRoundKey(k_8)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from . import automata as fa
from .key_schedule import ROUNDS, expand_key
from .matrix import to_bytes, to_matrix, xor_block

# Stage names for the trace
KEY_EXPANSION = "KeyExpansion"
ADD_ROUND_KEY = "AddRoundKey"
FA_SUB = "FA-Sub"
FA_BYTE_PERMUTE = "FA-BytePermute"
FA_DIFFUSE = "FA-Diffuse"
INV_FA_SUB = "InvFA-Sub"
INV_FA_BYTE_PERMUTE = "InvFA-BytePermute"
INV_FA_DIFFUSE = "InvFA-Diffuse"


@dataclass
class Step:
    round: int
    stage: str
    output: bytes
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class RoundContext:
    """Initial parameters of the round automata."""
    n0: int          # n_0^(r) for A_sigma
    q_rho0: int      # q_{rho,0}^(r) for A_rho


class FSMCipher:
    def __init__(self, key: bytes, *, rounds: int = ROUNDS, key_schedule_sbox: Sequence[int] | None = None):
        """key_schedule_sbox is the SubWord table of the key expansion (default S_0)."""
        self.key = bytes(key)
        self.rounds = rounds
        if key_schedule_sbox is None:
            key_schedule_sbox = fa.S[0]
        self.round_keys = expand_key(self.key, key_schedule_sbox, rounds)
        self.context = {
            r: RoundContext(
                n0=fa.seed_n0(self.round_keys[r], r),
                q_rho0=fa.seed_rho(self.round_keys[r], r),
            )
            for r in range(1, rounds + 1)
        }
        self.mu_forward = fa.mu_schedule(self.round_keys, rounds)
        # q_mu^(R) is the initial state of A_mu^-1 during decryption
        self.mu_final = self.mu_forward[rounds].q_next

    # ------------------------------------------------------------------
    def encrypt_block(self, plaintext: bytes, trace: list[Step] | None = None) -> bytes:
        rk, R = self.round_keys, self.rounds
        log = trace.append if trace is not None else (lambda _s: None)

        state = xor_block(plaintext, rk[0])
        log(Step(0, ADD_ROUND_KEY, state, {"k_0": rk[0].hex().upper()}))

        for r in range(1, R + 1):
            ctx = self.context[r]
            state, st = fa.fa_sub(state, rk[r], r)
            log(Step(r, FA_SUB, state, {
                "n_0": f"{st.n0:02X}",
                "n_t (t=0..15)": " ".join(f"{v:02X}" for v in st.n),
            }))

            mu = self.mu_forward[r]
            m = fa.fa_byte_permute(to_matrix(state), mu.q_next)
            state = to_bytes(m)
            log(Step(r, FA_BYTE_PERMUTE, state, _mu_params(mu)))

            if r < R:
                m = fa.fa_diffuse(m, ctx.q_rho0)
                state = to_bytes(m)
                log(Step(r, FA_DIFFUSE, state, {"q_rho,0": f"{ctx.q_rho0:02X}", "mode": "rot4"}))

            state = xor_block(state, rk[r])
            log(Step(r, ADD_ROUND_KEY, state, {f"k_{r}": rk[r].hex().upper()}))
        return state

    # ------------------------------------------------------------------
    def decrypt_block(self, ciphertext: bytes, trace: list[Step] | None = None) -> bytes:
        rk, R = self.round_keys, self.rounds
        log = trace.append if trace is not None else (lambda _s: None)
        state = bytes(ciphertext)
        q_mu = self.mu_final  # q_mu^(R)

        for r in range(R, 0, -1):
            ctx = self.context[r]
            state = xor_block(state, rk[r])
            log(Step(r, ADD_ROUND_KEY, state, {f"k_{r}": rk[r].hex().upper()}))

            m = to_matrix(state)
            if r < R:
                m = fa.inv_fa_diffuse(m, ctx.q_rho0)
                state = to_bytes(m)
                log(Step(r, INV_FA_DIFFUSE, state, {"q_rho,0": f"{ctx.q_rho0:02X}", "mode": "rot4"}))

            mu = fa.mu_inverse_step(q_mu, fa.mu_input_symbol(rk[r]))
            state = to_bytes(fa.inv_fa_byte_permute(m, mu.q_next))
            log(Step(r, INV_FA_BYTE_PERMUTE, state, _mu_inv_params(mu)))
            q_mu = mu.q_start

            state, st = fa.inv_fa_sub(state, rk[r], r)
            log(Step(r, INV_FA_SUB, state, {
                "n_0": f"{st.n0:02X}",
                "n_t (t=0..15)": " ".join(f"{v:02X}" for v in st.n),
            }))

        state = xor_block(state, rk[0])
        log(Step(0, ADD_ROUND_KEY, state, {"k_0": rk[0].hex().upper()}))
        return state


def _mu_params(mu: fa.MuRound) -> dict[str, str]:
    return {
        "q_mu,0": f"q{mu.q_start}",
        "u_mu": f"{mu.u:02b}",
        "transition": f"q{mu.q_start} -> q{mu.q_next}",
        "algorithm": fa.MU_STATE_NAMES[mu.q_next],
    }


def _mu_inv_params(mu: fa.MuRound) -> dict[str, str]:
    return {
        "q_mu": f"q{mu.q_next}",
        "u_mu": f"{mu.u:02b}",
        "inverse transition": f"q{mu.q_next} -> q{mu.q_start}",
        "algorithm": fa.MU_STATE_NAMES[mu.q_next],
    }
