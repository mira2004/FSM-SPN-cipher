# NIST SP 800-22 partial-round testing: Low Density Plaintext, seed 11, 300 sequences, mode full

Output after round r of the full cipher; α = 0.01; criterion of NISTIR 6483 (Soto, Bassham 2000): a check is suspicious if P{X ≥ x} < 0.0001 or P_T < 0.0001; a round is random if there are no suspicious checks.

| Round | Algorithm | Checks | Proportion failures | Expected E | 99% bound | P_T failures | Min. proportion | Min. P_T | Within random range |
|---|---|---|---|---|---|---|---|---|---|
| 1 | FSM | 188 | 0 | 0.01 | 1 | 0 | 0.9700 | 6.20e-03 | yes |
| 1 | AES-128 | 188 | 166 | 0.01 | 1 | 161 | 0.0000 | 0.00e+00 | NO |
| 2 | FSM | 188 | 0 | 0.01 | 1 | 0 | 0.9700 | 5.36e-03 | yes |
| 2 | AES-128 | 188 | 9 | 0.01 | 1 | 18 | 0.0000 | 0.00e+00 | NO |
| 3 | FSM | 188 | 0 | 0.01 | 1 | 0 | 0.9733 | 3.28e-03 | yes |
| 3 | AES-128 | 188 | 0 | 0.01 | 1 | 0 | 0.9667 | 2.04e-02 | yes |
| 4 | FSM | 188 | 0 | 0.01 | 1 | 0 | 0.9733 | 4.63e-03 | yes |
| 4 | AES-128 | 188 | 0 | 0.01 | 1 | 0 | 0.9733 | 1.43e-02 | yes |

- FSM: results within the random range from round 1.
- AES-128: results within the random range from round 3.
