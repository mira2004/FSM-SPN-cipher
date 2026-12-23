"""Automata of the round transformation and their inverses.

  A_sigma, A_sigma^-1 — permutation automaton            -> FA-Sub / InvFA-Sub
  A_mu,    A_mu^-1    — automaton without outputs        -> FA-BytePermute / InvFA-BytePermute
  A_rho,   A_rho^-1   — Mealy machine                    -> FA-Diffuse / InvFA-Diffuse
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .matrix import Matrix, rotate_ccw, rotate_cw

_DATA = Path(__file__).resolve().parent / "data"


def round_seed(round_key: bytes, r: int, bits: int, index: int = -1) -> int:
    """The bits least significant bits of byte h_index, where h = SHA256(k_r || byte(r))."""
    digest = hashlib.sha256(bytes(round_key) + bytes([r & 0xFF])).digest()
    return digest[index] & ((1 << bits) - 1)


def seed_n0(round_key: bytes, r: int) -> int:
    """n_0^(r) = h_31."""
    return round_seed(round_key, r, 8, -1)


def seed_rho(round_key: bytes, r: int) -> int:
    """q_rho,0^(r) = h_30 mod 32."""
    return round_seed(round_key, r, 5, -2)


def seed_mu(round_key: bytes, r: int) -> int:
    """q_mu,0^(1) = h_29 mod 4."""
    return round_seed(round_key, r, 2, -3)


# --------------------------------------------------------------------------
# A_sigma: delta_sigma(q, j) = S_j(q), j = 0..15
# --------------------------------------------------------------------------

def _load_sigma() -> tuple[list[list[int]], list[list[int]]]:
    s = json.loads((_DATA / "sigma_substitutions.json").read_text(encoding="utf-8"))["S"]
    if len(s) != 16 or any(sorted(row) != list(range(256)) for row in s):
        raise ValueError("16 bijective substitutions on 256 elements are expected.")
    inv = [[0] * 256 for _ in range(16)]
    for j, row in enumerate(s):
        for x, y in enumerate(row):
            inv[j][y] = x
    return s, inv


S, S_INV = _load_sigma()


def delta_sigma(q: int, j: int) -> int:
    return S[j][q]


def delta_sigma_inv(q: int, j: int) -> int:
    return S_INV[j][q]


def byte_delta_sigma(q: int, n: int) -> int:
    """Two transitions of A_sigma: S_{n_L}(S_{n_H}(q))."""
    q = delta_sigma(q, (n >> 4) & 0x0F)
    return delta_sigma(q, n & 0x0F)


def byte_delta_sigma_inv(q: int, n: int) -> int:
    """Two transitions of A_sigma^-1: S_{n_H}^-1(S_{n_L}^-1(q))."""
    q = delta_sigma_inv(q, n & 0x0F)
    return delta_sigma_inv(q, (n >> 4) & 0x0F)


@dataclass
class SubTrace:
    n0: int
    n: list[int]          # n_t, t = 0..15


def fa_sub(block: bytes, round_key: bytes, r: int) -> tuple[bytes, SubTrace]:
    """FA-Sub."""
    n = seed_n0(round_key, r)
    trace = SubTrace(n0=n, n=[])
    out = bytearray(16)
    for t in range(16):
        trace.n.append(n)
        y = byte_delta_sigma(block[t], n)
        out[t] = y
        if t < 15:
            n = byte_delta_sigma(y ^ round_key[t], n)
    return bytes(out), trace


def inv_fa_sub(block: bytes, round_key: bytes, r: int) -> tuple[bytes, SubTrace]:
    """InvFA-Sub."""
    n = seed_n0(round_key, r)
    trace = SubTrace(n0=n, n=[])
    out = bytearray(16)
    for t in range(16):
        trace.n.append(n)
        y = block[t]
        out[t] = byte_delta_sigma_inv(y, n)
        if t < 15:
            n = byte_delta_sigma(y ^ round_key[t], n)
    return bytes(out), trace


# --------------------------------------------------------------------------
# A_mu: delta_mu(q_a, u) = q_{(a + u) mod 4}
# --------------------------------------------------------------------------

Shifts = tuple[int, int, int, int]
Groups = tuple[tuple[tuple[int, int], ...], ...]

# Group offsets o = (o_0, o_1, o_2, o_3)
MU_SHIFTS: Shifts = (1, 1, 2, 3)

# Groups of positions (i, j) for the four states of A_mu
MU_GROUPS: dict[int, Groups] = {
    0: (((0, 0), (0, 1), (0, 2), (0, 3)),     # q0: rows
        ((1, 0), (1, 1), (1, 2), (1, 3)),
        ((2, 0), (2, 1), (2, 2), (2, 3)),
        ((3, 0), (3, 1), (3, 2), (3, 3))),
    1: (((0, 0), (1, 0), (2, 0), (3, 0)),     # q1: columns
        ((0, 1), (1, 1), (2, 1), (3, 1)),
        ((0, 2), (1, 2), (2, 2), (3, 2)),
        ((0, 3), (1, 3), (2, 3), (3, 3))),
    2: (((0, 0), (1, 1), (2, 2), (3, 3)),     # q2: main diagonals
        ((0, 1), (1, 2), (2, 3), (3, 0)),
        ((1, 0), (2, 1), (3, 2), (0, 3)),
        ((0, 2), (1, 3), (2, 0), (3, 1))),
    3: (((0, 3), (1, 2), (2, 1), (3, 0)),     # q3: anti-diagonals
        ((0, 0), (1, 3), (2, 2), (3, 1)),
        ((0, 1), (1, 0), (2, 3), (3, 2)),
        ((0, 2), (1, 1), (2, 0), (3, 3))),
}

MU_STATE_NAMES = {
    0: "q0 — row shifts",
    1: "q1 — column shifts",
    2: "q2 — main-diagonal groups",
    3: "q3 — anti-diagonal groups",
}


def delta_mu(q: int, u: int) -> int:
    return (q + u) & 0x03


def delta_mu_inv(q: int, u: int) -> int:
    return (q - u) & 0x03


def mu_input_symbol(round_key: bytes) -> int:
    """u_mu^(r) = (k_r[32], k_r[33]), bits are numbered from the most significant one."""
    b32 = (round_key[4] >> 7) & 1
    b33 = (round_key[4] >> 6) & 1
    return (b32 << 1) | b33


@dataclass
class MuRound:
    q_start: int      # q_mu,0^(r)
    u: int            # u_mu^(r)
    q_next: int       # q_mu^(r), selects the permutation


def mu_schedule(round_keys: list[bytes], rounds: int) -> dict[int, MuRound]:
    """States of A_mu for rounds 1..rounds."""
    sched: dict[int, MuRound] = {}
    q = seed_mu(round_keys[1], 1)
    for r in range(1, rounds + 1):
        u = mu_input_symbol(round_keys[r])
        q_next = delta_mu(q, u)
        sched[r] = MuRound(q_start=q, u=u, q_next=q_next)
        q = q_next
    return sched


def mu_inverse_step(q: int, u: int) -> MuRound:
    """One transition of A_mu^-1: q_mu^(r-1) = delta_mu^-1(q_mu^(r), u_mu^(r))."""
    return MuRound(q_start=delta_mu_inv(q, u), u=u, q_next=q)


def mu_inverse_schedule(round_keys: list[bytes], rounds: int, q_final: int) -> dict[int, MuRound]:
    """States of A_mu^-1 for rounds rounds..1, starting from q_mu^(R)."""
    sched: dict[int, MuRound] = {}
    q = q_final
    for r in range(rounds, 0, -1):
        sched[r] = mu_inverse_step(q, mu_input_symbol(round_keys[r]))
        q = sched[r].q_start
    return sched


def _shift_groups(m: Matrix, state: int, inverse: bool, groups: dict[int, Groups], shifts: Shifts) -> Matrix:
    out = [row[:] for row in m]
    for g, positions in enumerate(groups[state]):
        vals = [m[i][j] for i, j in positions]
        s = shifts[g] % 4
        vals = (vals[-s:] + vals[:-s]) if (inverse and s) else (vals[s:] + vals[:s])
        for (i, j), v in zip(positions, vals):
            out[i][j] = v
    return out


def fa_byte_permute(m: Matrix, state: int, groups: dict[int, Groups] = MU_GROUPS,
                    shifts: Shifts = MU_SHIFTS) -> Matrix:
    """FA-BytePermute: group g is cyclically shifted left by o_g positions."""
    return _shift_groups(m, state, False, groups, shifts)


def inv_fa_byte_permute(m: Matrix, state: int, groups: dict[int, Groups] = MU_GROUPS,
                        shifts: Shifts = MU_SHIFTS) -> Matrix:
    """InvFA-BytePermute: group g is cyclically shifted right by o_g positions."""
    return _shift_groups(m, state, True, groups, shifts)


def mu_fixed_positions(state: int, groups: dict[int, Groups] = MU_GROUPS,
                       shifts: Shifts = MU_SHIFTS) -> list[tuple[int, int]]:
    """Fixed positions of the permutation in the given state."""
    return [pos for g, positions in enumerate(groups[state]) if shifts[g] % 4 == 0 for pos in positions]


# --------------------------------------------------------------------------
# A_rho (rot4 mode): lambda_rho(q, u) = pi_q(u), delta_rho(q, u) = tau_{pi_q(u)}(q)
# --------------------------------------------------------------------------

def _load_rho() -> tuple[list[list[int]], list[list[int]]]:
    d = json.loads((_DATA / "rho_tables.json").read_text(encoding="utf-8"))
    pi, tau = d["pi"], d["tau"]
    if len(pi) != 32 or any(sorted(row) != list(range(16)) for row in pi):
        raise ValueError("pi: 32 permutations on 16 symbols are expected.")
    if len(tau) != 16 or any(sorted(row) != list(range(32)) for row in tau):
        raise ValueError("tau: 16 permutations on 32 states are expected.")
    return pi, tau


PI, TAU = _load_rho()

# RHO_TABLE[q][u] = (delta_rho(q, u), lambda_rho(q, u))
RHO_TABLE: list[list[tuple[int, int]]] = [
    [(TAU[PI[q][u]][q], PI[q][u]) for u in range(16)] for q in range(32)
]


def _invert_rho_table(table: list[list[tuple[int, int]]]) -> list[list[tuple[int, int]]]:
    """(q, u) -> (q', v)  =>  (q, v) -> (q', u)."""
    inv = [[(0, 0)] * 16 for _ in range(32)]
    for q, row in enumerate(table):
        for u, (q_next, v) in enumerate(row):
            inv[q][v] = (q_next, u)
    return inv


RHO_INV_TABLE = _invert_rho_table(RHO_TABLE)


def delta_rho(q: int, u: int) -> int:
    return RHO_TABLE[q][u][0]


def lambda_rho(q: int, u: int) -> int:
    return RHO_TABLE[q][u][1]


def delta_rho_inv(q: int, v: int) -> int:
    return RHO_INV_TABLE[q][v][0]


def lambda_rho_inv(q: int, v: int) -> int:
    return RHO_INV_TABLE[q][v][1]


def _rho_pass(m: Matrix, q0: int, table: list[list[tuple[int, int]]]) -> Matrix:
    """One pass over the 32 nibbles in column order (high nibble, then low nibble)."""
    out = [row[:] for row in m]
    q = q0
    for t in range(16):
        i, j = t % 4, t // 4
        x = m[i][j]
        q, hi = table[q][(x >> 4) & 0x0F]
        q, lo = table[q][x & 0x0F]
        out[i][j] = (hi << 4) | lo
    return out


def fa_diffuse(m: Matrix, q0: int) -> Matrix:
    """FA-Diffuse: four passes of A_rho, each followed by a 90° clockwise rotation."""
    for _ in range(4):
        m = rotate_cw(_rho_pass(m, q0, RHO_TABLE))
    return m


def inv_fa_diffuse(m: Matrix, q0: int) -> Matrix:
    """InvFA-Diffuse: four times a counterclockwise rotation followed by a pass of A_rho^-1."""
    for _ in range(4):
        m = _rho_pass(rotate_ccw(m), q0, RHO_INV_TABLE)
    return m
