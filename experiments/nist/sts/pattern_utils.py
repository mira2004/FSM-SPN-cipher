from __future__ import annotations


def overlapping_pattern_counts(binary_data: str, pattern_lengths: list[int]) -> dict[int, list[int]]:
    if not pattern_lengths:
        return {}

    n = len(binary_data)
    lengths = sorted(set(int(k) for k in pattern_lengths if int(k) > 0), reverse=True)
    if not lengths:
        return {}

    wrap = max(lengths) - 1
    data = (binary_data + binary_data[:wrap]).encode("ascii")
    out: dict[int, list[int]] = {}

    for pattern_length in lengths:
        mask = (1 << pattern_length) - 1
        counts = [0] * (mask + 1)
        window = 0
        for idx in range(pattern_length):
            window = ((window << 1) | (data[idx] & 1)) & mask
        counts[window] += 1
        for start in range(1, n):
            window = ((window << 1) & mask) | (data[start + pattern_length - 1] & 1)
            counts[window] += 1
        out[pattern_length] = counts

    return out
