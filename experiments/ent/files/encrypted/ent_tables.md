## Entropy Test

**FSMv2, CBC**

| File | Ptext: Entropy, bits/byte (ideal 8) | Ctext: Entropy, bits/byte (ideal 8) | C xor P: Entropy, bits/byte (ideal 8) |
|---|---|---|---|
| T1_lower | 3.000000 | 7.963326 | 7.971333 |
| T2 | 0.000000 | 7.968204 | 7.968204 |
| T3 | 0.000000 | 7.965897 | 7.965897 |
| T4 | 3.000000 | 7.961490 | 7.962299 |

## Chi-Square Test

**FSMv2, CBC**

| File | Ptext: Chi-square (percent) | Ctext: Chi-square (percent) | C xor P: Chi-square (percent) |
|---|---|---|---|
| T1_lower | 158720.00 (< 0.01%) | 254.00 (50.59%) | 203.50 (99.23%) |
| T2 | 1305600.00 (< 0.01%) | 225.70 (90.67%) | 225.70 (90.67%) |
| T3 | 1305600.00 (< 0.01%) | 235.50 (80.42%) | 235.50 (80.42%) |
| T4 | 400745.50 (< 0.01%) | 270.40 (24.26%) | 269.60 (25.34%) |

## Arithmetic Mean

**FSMv2, CBC**

| File | Ptext: Mean (ideal 127.5) | Ctext: Mean (ideal 127.5) | C xor P: Mean (ideal 127.5) |
|---|---|---|---|
| T1_lower | 100.5000 | 127.4764 | 127.3928 |
| T2 | 48.0000 | 127.9445 | 127.7008 |
| T3 | 49.0000 | 126.1281 | 125.4836 |
| T4 | 63.8020 | 127.9357 | 128.6838 |

## Monte Carlo Value for Pi

**FSMv2, CBC**

| File | Ptext: Pi (error, %) | Ctext: Pi (error, %) | C xor P: Pi (error, %) |
|---|---|---|---|
| T1_lower | 4.000000000 (27.32%) | 3.184056272 (1.35%) | 3.127784291 (0.44%) |
| T2 | 4.000000000 (27.32%) | 3.038686987 (3.28%) | 3.043376319 (3.13%) |
| T3 | 4.000000000 (27.32%) | 3.212192263 (2.25%) | 3.216881594 (2.40%) |
| T4 | 4.000000000 (27.32%) | 3.127784291 (0.44%) | 3.109026964 (1.04%) |

## Serial Correlation Coefficient

**FSMv2, CBC**

| File | Ptext: SCC (ideal 0) | Ctext: SCC (ideal 0) | C xor P: SCC (ideal 0) |
|---|---|---|---|
| T1_lower | 0.833333 | -0.006282 | -0.019248 |
| T2 | undefined | -0.000087 | -0.000262 |
| T3 | undefined | -0.000623 | -0.000301 |
| T4 | 0.548847 | 0.000904 | 0.000811 |
