# experimental_ddt_stream.py

from pathlib import Path
import csv
import random
import secrets
import math

from automaton_sha256_n0_8bit import (
    AUTOMATON_TEXT,
    load_automaton_from_text,
    compute_n0,
    automaton_two_pass,
    compute_next_n,
)


# ============================================================
# 1. Experiment settings
# ============================================================

# Lengths of the random byte stream for which the computation is repeated.
# The same key is used for all lengths; the stream of length L is the beginning
# of one and the same stream (a single seed RANDOM_SEED).
STREAM_LENGTHS = [10_000, 100_000, 1_000_000, 10_000_000]   # lengths used in the article (Section 6.1.2)

# One key
NUM_KEYS = 1

# Key of the experiment reported in the article. None: a random 16-byte key on every run.
FIXED_KEY_HEX = "A6F46DFBCC6A318CEEB093063944EDCB"

# Round number
ROUND_NUMBER = 1

# Fixed seed for a reproducible random stream
RANDOM_SEED = 20260519

# How many initial steps of the trajectory n_i are saved to CSV.
# None: the whole trajectory (stream length); a number: at most this many steps.
CONTROL_TRACE_STEPS = None

# Uniform reference. The substitution is bijective, so for dx != 0 the output
# difference dy = 0 is impossible: the uniform distribution is over the 255 nonzero dy.
UNIFORM_P = 1 / 255
UNIFORM_H = math.log2(255)

# Significance level of the chi-square test. When several stream lengths are compared,
# 2 * (number of lengths) tests are performed; the Bonferroni correction alpha / m is applied.
ALPHA = 0.05

# Output folder: subfolders L_10000, L_100000, ... are created inside it
OUT_DIR = Path(__file__).resolve().parent / "results" / "experimental_ddt_stream_by_length"


# ============================================================
# 2. Helper functions
# ============================================================

def random_key_16() -> bytes:
    """
    Generates one random 16-byte key.
    """
    return secrets.token_bytes(16)


def random_byte_stream(length: int, rng: random.Random) -> bytes:
    """
    Generates a random byte sequence of the given length.
    """
    return bytes(rng.randrange(0, 256) for _ in range(length))


def delta_transition(q: int, n: int, automaton: list[list[int]]) -> int:
    """
    Extended transition function of the automaton:

        Δ(q,n) = δ(δ(q,n_H), n_L),

    where:
        q   is the current state, i.e., the input byte;
        n   is the 8-bit control value;
        n_H is the high nibble of n;
        n_L is the low nibble of n.

    automaton_two_pass returns:
        n_H, intermediate_state, n_L, output_state.
    """
    _, _, _, q_out = automaton_two_pass(q, n, automaton)
    return q_out


def entropy_from_counts(counts: list[int]) -> float:
    """
    Computes the entropy of a DDT row:

        H = - sum p log2(p).
    """
    total = sum(counts)

    if total == 0:
        return 0.0

    entropy = 0.0

    for c in counts:
        if c > 0:
            p = c / total
            entropy -= p * math.log2(p)

    return entropy


# ============================================================
# 3. Saving the trajectory of the control value n_i
# ============================================================

def save_control_trajectory_csv(
    *,
    automaton: list[list[int]],
    key: bytes,
    stream: bytes,
    round_number: int,
    path: Path,
    max_steps: int,
) -> None:
    """
    Saves the trajectory of the control value n_i.

    The following values are recorded:
        i                  is the byte number in the stream;
        q_i                is the input byte;
        key_index          is the key byte index i mod 16;
        key_byte           is the key byte k_{i mod 16};
        n_i                is the current control value;
        n_H                is the high nibble of n_i;
        n_L                is the low nibble of n_i;
        intermediate_state is the intermediate state after the first transition;
        y_i                is the output after the second transition;
        phi_i              is phi_i = y_i XOR key_byte;
        n_next             is the next control value n_{i+1}.
    """

    if len(key) != 16:
        raise ValueError("The key must consist of exactly 16 bytes.")

    if max_steps <= 0:
        raise ValueError("max_steps must be a positive number.")

    n_i = compute_n0(key, round_number)

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow([
            "i",
            "q_i",
            "key_index",
            "key_byte",
            "n_i",
            "n_H",
            "n_L",
            "intermediate_state",
            "y_i",
            "phi_i",
            "n_next",
        ])

        for i, q_i in enumerate(stream[:max_steps]):
            key_index = i % 16
            key_byte = key[key_index]

            n_H, intermediate_state, n_L, y_i = automaton_two_pass(
                q_i,
                n_i,
                automaton,
            )

            # phi_i = y_i XOR k_{i mod 16}
            phi_i = y_i ^ key_byte

            # n_{i+1} = Δ(phi_i, n_i)
            _, _, _, _, n_next = compute_next_n(
                y_byte=y_i,
                key_byte=key_byte,
                n_i=n_i,
                automaton=automaton,
            )

            writer.writerow([
                i,
                f"{q_i:02X}",
                key_index,
                f"{key_byte:02X}",
                f"{n_i:02X}",
                f"{n_H:01X}",
                f"{n_L:01X}",
                f"{intermediate_state:02X}",
                f"{y_i:02X}",
                f"{phi_i:02X}",
                f"{n_next:02X}",
            ])

            n_i = n_next


# ============================================================
# 4. Building the full experimental 256 x 256 DDT
# ============================================================

def compute_full_experimental_ddt_stream(
    *,
    automaton: list[list[int]],
    key: bytes,
    stream: bytes,
    round_number: int,
) -> dict:
    """
    Builds the full experimental 256 x 256 DDT.

    Logic:

        1. One key K is generated.
        2. One random stream of L bytes is generated:
               q_0, q_1, ..., q_{L-1}.
        3. For each Δx = 00,...,FF, the stream is fed
           to the automaton sequentially.
        4. n_0 is computed once at the beginning of the stream:
               n_0 = SHA256(K || byte(r)) mod 256.
        5. For each byte q_i:
               y_i       = Δ(q_i, n_i)
               y_i_delta = Δ(q_i XOR Δx, n_i)
               Δy        = y_i XOR y_i_delta
               DDT[Δx][Δy] += 1
        6. The control value is updated along the main trajectory:
               φ_i = y_i XOR k_{i mod 16}
               n_{i+1} = Δ(φ_i, n_i)
    """

    if len(key) != 16:
        raise ValueError("The key must consist of exactly 16 bytes.")

    if len(stream) == 0:
        raise ValueError("The byte stream must not be empty.")

    ddt_counts = [[0 for _ in range(256)] for _ in range(256)]

    n0 = compute_n0(key, round_number)

    print("=" * 80)
    print("FULL EXPERIMENTAL DDT 256 x 256 FOR STREAM MODE")
    print("=" * 80)
    print(f"Number of keys              : 1")
    print(f"Stream length               : {len(stream)} bytes")
    print(f"Trials per Δx               : {len(stream)}")
    print(f"Round number r              : {round_number}")
    print(f"Key                         : {key.hex().upper()}")
    print(f"n0                          : {n0:02X}")
    print("=" * 80)

    for delta_x in range(256):
        print(f"[Δx = {delta_x:02X}] Processing...")

        n_i = n0

        for i, q_i in enumerate(stream):
            key_byte = key[i % 16]

            y_i = delta_transition(q_i, n_i, automaton)

            q_i_delta = q_i ^ delta_x

            y_i_delta = delta_transition(q_i_delta, n_i, automaton)

            delta_y = y_i ^ y_i_delta

            ddt_counts[delta_x][delta_y] += 1

            _, _, _, _, n_next = compute_next_n(
                y_byte=y_i,
                key_byte=key_byte,
                n_i=n_i,
                automaton=automaton,
            )

            n_i = n_next

    trials_per_delta_x = len(stream)

    ddt_probabilities = []

    for delta_x in range(256):
        row_prob = [
            count / trials_per_delta_x
            for count in ddt_counts[delta_x]
        ]
        ddt_probabilities.append(row_prob)

    dp_max = 0.0
    dp_max_delta_x = 0
    dp_max_delta_y = 0

    for delta_x in range(1, 256):
        for delta_y in range(256):
            p = ddt_probabilities[delta_x][delta_y]

            if p > dp_max:
                dp_max = p
                dp_max_delta_x = delta_x
                dp_max_delta_y = delta_y

    entropy_by_delta_x = [
        entropy_from_counts(ddt_counts[delta_x])
        for delta_x in range(256)
    ]

    nonzero_entropies = entropy_by_delta_x[1:]

    summary = {
        "num_keys": 1,
        "stream_length": len(stream),
        "round_number": round_number,
        "trials_per_delta_x": trials_per_delta_x,
        "key_hex": key.hex().upper(),
        "n0": n0,
        "dp_max": dp_max,
        "dp_max_delta_x": dp_max_delta_x,
        "dp_max_delta_y": dp_max_delta_y,
        "entropy_min": min(nonzero_entropies),
        "entropy_avg": sum(nonzero_entropies) / len(nonzero_entropies),
        "entropy_max": max(nonzero_entropies),
        "entropy_by_delta_x": entropy_by_delta_x,
    }

    return {
        "counts": ddt_counts,
        "probabilities": ddt_probabilities,
        "summary": summary,
    }

def collect_nibbles_uniformity_counts(csv_path: Path) -> tuple[list[int], list[int], int]:
    """
    Reads the saved trajectory from CSV and returns the frequencies of the
    high (n_H) and low (n_L) nibbles of the control value n_i.
    """
    nh_counts = [0 for _ in range(16)]
    nl_counts = [0 for _ in range(16)]
    total_rows = 0

    if not csv_path.exists():
        raise FileNotFoundError(f"File {csv_path} not found for analysis.")

    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            nh_val = int(row["n_H"], 16)
            nl_val = int(row["n_L"], 16)
            nh_counts[nh_val] += 1
            nl_counts[nl_val] += 1
            total_rows += 1

    if total_rows == 0:
        raise ValueError("The control sequence trajectory file is empty.")

    return nh_counts, nl_counts, total_rows


def check_nibbles_uniformity(csv_path: Path) -> tuple[list[int], list[int], int]:
    """
    Tests the distributions of the high (n_H) and low (n_L) nibbles
    for uniformity and returns the frequencies for the Excel report.
    """
    from scipy import stats

    try:
        nh_counts, nl_counts, total_rows = collect_nibbles_uniformity_counts(csv_path)
    except (FileNotFoundError, ValueError) as exc:
        print(exc)
        return [], [], 0

    expected_value = total_rows / 16

    print("\n" + "=" * 60)
    print("STATISTICAL ANALYSIS OF THE CONTROL SEQUENCE")
    print("=" * 60)
    print(f"Total trajectory steps processed (N): {total_rows}")
    print(f"Expected frequency for each of the 16 values (E): {expected_value:.2f}\n")

    for name, counts in [
        ("n_H (high nibble)", nh_counts),
        ("n_L (low nibble)", nl_counts),
    ]:
        print(f"--- Uniformity test for {name} ---")
        print(f"{'Value (hex)':^14} | {'Observed (O_i)':^18} | {'Deviation (O_i - E)':^20}")
        print("-" * 58)

        for val in range(16):
            diff = counts[val] - expected_value
            print(f"      {val:X}        |        {counts[val]:<9} | {diff:^+20.2f}")

        unused = [idx for idx, c in enumerate(counts) if c == 0]
        if unused:
            print(f"\n[WARNING] The following values never occur: {[hex(x).upper() for x in unused]}")
        else:
            print("\n[OK] All 16 values occur.")

        chi2_stat, p_value = stats.chisquare(counts)
        print(f"Chi2 statistic           : {chi2_stat:.4f}")
        print(f"p-value                   : {p_value:.5f}")

        alpha = 0.05
        if p_value > alpha:
            print(f"Conclusion: the distribution is UNIFORM (p-value > {alpha}). No bias detected.\n")
        else:
            print(f"Conclusion: the distribution is NONUNIFORM (p-value <= {alpha}). A statistical bias is present!\n")

    return nh_counts, nl_counts, total_rows

# ============================================================
# 5. Saving the results
# ============================================================

def save_ddt_counts_csv(ddt_counts: list[list[int]], path: Path) -> None:
    """
    Saves the full 256 x 256 DDT as counts.
    """
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        header = ["Delta_x \\ Delta_y"] + [f"{dy:02X}" for dy in range(256)]
        writer.writerow(header)

        for dx in range(256):
            writer.writerow([f"{dx:02X}"] + ddt_counts[dx])


def save_ddt_probabilities_csv(
    ddt_probabilities: list[list[float]],
    path: Path,
) -> None:
    """
    Saves the full 256 x 256 DDT as probabilities.
    """
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        header = ["Delta_x \\ Delta_y"] + [f"{dy:02X}" for dy in range(256)]
        writer.writerow(header)

        for dx in range(256):
            writer.writerow(
                [f"{dx:02X}"] +
                [f"{p:.10f}" for p in ddt_probabilities[dx]]
            )


def save_entropy_csv(summary: dict, path: Path) -> None:
    """
    Saves the entropy for each input difference Δx.
    """
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        writer.writerow(["Delta_x", "Entropy"])

        for dx, h in enumerate(summary["entropy_by_delta_x"]):
            writer.writerow([f"{dx:02X}", f"{h:.10f}"])


def save_key_and_stream_info(
    *,
    key: bytes,
    stream: bytes,
    summary: dict,
    out_dir: Path,
) -> None:
    """
    Saves the key, n0 and information about the stream.
    The stream itself is also saved to a hex file for reproducibility.
    """
    info_path = out_dir / "experimental_ddt_key_and_stream_info.txt"
    stream_path = out_dir / "experimental_ddt_input_stream_hex.txt"

    with info_path.open("w", encoding="utf-8") as f:
        f.write("Key and stream information\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Key                         : {key.hex().upper()}\n")
        f.write(f"Round number r              : {summary['round_number']}\n")
        f.write(f"n0                          : {summary['n0']:02X}\n")
        f.write(f"Stream length               : {len(stream)} bytes\n")
        f.write(f"Trials per Δx               : {summary['trials_per_delta_x']}\n")

    with stream_path.open("w", encoding="utf-8") as f:
        hex_stream = stream.hex().upper()
        for i in range(0, len(hex_stream), 64):
            f.write(hex_stream[i:i + 64] + "\n")


def save_summary_txt(summary: dict, path: Path) -> None:
    """
    Saves the main results of the experiment.
    """
    with path.open("w", encoding="utf-8") as f:
        f.write("Full experimental DDT for permutation finite automaton A_sigma\n")
        f.write("Stream mode: one key, one continuous byte stream\n")
        f.write("=" * 80 + "\n\n")

        f.write("Experiment parameters\n")
        f.write("-" * 80 + "\n")
        f.write(f"Number of keys               : {summary['num_keys']}\n")
        f.write(f"Key                          : {summary['key_hex']}\n")
        f.write(f"Stream length                : {summary['stream_length']} bytes\n")
        f.write(f"Trials per Δx                : {summary['trials_per_delta_x']}\n")
        f.write(f"Round number r               : {summary['round_number']}\n")
        f.write(f"Initial control value n0     : {summary['n0']:02X}\n")
        f.write("\n")

        f.write("Main DDT result\n")
        f.write("-" * 80 + "\n")
        f.write(f"DP_max                       : {summary['dp_max']:.10f}\n")
        f.write(f"DP_max input difference Δx   : {summary['dp_max_delta_x']:02X}\n")
        f.write(f"DP_max output difference Δy  : {summary['dp_max_delta_y']:02X}\n")
        f.write("\n")

        f.write("Entropy over nonzero Δx\n")
        f.write("-" * 80 + "\n")
        f.write(f"Entropy min                  : {summary['entropy_min']:.10f}\n")
        f.write(f"Entropy avg                  : {summary['entropy_avg']:.10f}\n")
        f.write(f"Entropy max                  : {summary['entropy_max']:.10f}\n")
        f.write("\n")

        f.write("Reference\n")
        f.write("-" * 80 + "\n")
        f.write("For an ideal uniform distribution over the 255 nonzero output differences\n")
        f.write("(dy = 0 is impossible for dx != 0 because the substitution is bijective):\n")
        f.write(f"1 / 255 = {UNIFORM_P:.10f}\n")
        f.write(f"Maximum entropy = log2(255) = {UNIFORM_H:.10f}\n")

def save_uniformity_excel(nh_counts: list[int], nl_counts: list[int], total_steps: int, path: Path) -> None:
    """
    Creates an Excel file with the uniformity analysis of n_H and n_L.

    In addition to the chart of absolute frequencies, a chart scaled
    to 1000 steps is built: O_i(1000)=O_i/N*1000, E_i(1000)=1000/16=62.5.
    """
    try:
        import openpyxl
        from openpyxl.chart import BarChart, Reference
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        print("\n[WARNING] Failed to import 'openpyxl'. The Excel report with charts was not created.")
        print("Please install openpyxl: pip install openpyxl\n")
        return

    if total_steps <= 0:
        print("\n[WARNING] Excel report not created: total_steps must be positive.")
        return

    wb = openpyxl.Workbook()
    if "Sheet" in wb.sheetnames:
        wb.remove(wb["Sheet"])

    expected_val = total_steps / 16
    expected_per_1000 = 1000 / 16
    critical_value_05 = 24.996

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    bold_font = Font(name="Calibri", size=11, bold=True)
    regular_font = Font(name="Calibri", size=11)
    thin_border = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )
    double_bottom_border = Border(
        top=Side(style="thin", color="000000"),
        bottom=Side(style="double", color="000000"),
    )
    align_center = Alignment(horizontal="center", vertical="center")
    align_right = Alignment(horizontal="right", vertical="center")

    sheets_config = [
        ("n_H_Uniformity", nh_counts, "Uniformity analysis of the high nibble (n_H)"),
        ("n_L_Uniformity", nl_counts, "Uniformity analysis of the low nibble (n_L)"),
    ]

    for sheet_name, counts, title_text in sheets_config:
        ws = wb.create_sheet(title=sheet_name)
        ws.views.sheetView[0].showGridLines = True

        ws["A1"] = title_text
        ws["A1"].font = title_font
        ws.row_dimensions[1].height = 25

        headers = [
            "Value (hex)",
            "Observed (O_i)",
            "Expected (E_i)",
            "Deviation (O_i - E_i)",
            "Chi2 component",
            "O_i per 1000 steps",
            "E_i per 1000 steps",
        ]
        for col_idx, header in enumerate(headers, 1):
            cell = ws.cell(row=3, column=col_idx, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = align_center
        ws.row_dimensions[3].height = 24

        for i in range(16):
            r_idx = 4 + i
            ws.row_dimensions[r_idx].height = 18

            c_val = ws.cell(row=r_idx, column=1, value=f"{i:X}")
            c_obs = ws.cell(row=r_idx, column=2, value=counts[i])
            c_exp = ws.cell(row=r_idx, column=3, value=expected_val)
            c_diff = ws.cell(row=r_idx, column=4, value=f"=B{r_idx}-C{r_idx}")
            c_chi2 = ws.cell(row=r_idx, column=5, value=f"=(D{r_idx}^2)/C{r_idx}")
            c_obs_1000 = ws.cell(row=r_idx, column=6, value=f"=B{r_idx}/$C$22*1000")
            c_exp_1000 = ws.cell(row=r_idx, column=7, value=expected_per_1000)

            for cell_obj in [c_val, c_obs, c_exp, c_diff, c_chi2, c_obs_1000, c_exp_1000]:
                cell_obj.font = regular_font
                cell_obj.border = thin_border

            c_val.alignment = align_center
            for cell_obj in [c_obs, c_exp, c_diff, c_chi2, c_obs_1000, c_exp_1000]:
                cell_obj.alignment = align_right

            c_obs.number_format = "#,##0"
            c_exp.number_format = "#,##0.00"
            c_diff.number_format = "+#,##0.00;-#,##0.00;0.00"
            c_chi2.number_format = "0.0000"
            c_obs_1000.number_format = "0.0000"
            c_exp_1000.number_format = "0.0000"

        sum_row = 20
        ws.row_dimensions[sum_row].height = 20
        ws.cell(row=sum_row, column=1, value="Sum").font = bold_font
        ws.cell(row=sum_row, column=1).alignment = align_center
        ws.cell(row=sum_row, column=2, value="=SUM(B4:B19)").font = bold_font
        ws.cell(row=sum_row, column=2).number_format = "#,##0"
        ws.cell(row=sum_row, column=3, value="=SUM(C4:C19)").font = bold_font
        ws.cell(row=sum_row, column=3).number_format = "#,##0.00"
        ws.cell(row=sum_row, column=6, value="=SUM(F4:F19)").font = bold_font
        ws.cell(row=sum_row, column=6).number_format = "0.0000"
        ws.cell(row=sum_row, column=7, value="=SUM(G4:G19)").font = bold_font
        ws.cell(row=sum_row, column=7).number_format = "0.0000"

        for col_idx in range(1, 8):
            ws.cell(row=sum_row, column=col_idx).border = double_bottom_border

        ws.cell(row=22, column=1, value="Number of steps N:").font = bold_font
        ws.cell(row=22, column=3, value=total_steps).font = bold_font
        ws.cell(row=22, column=3).number_format = "#,##0"

        ws.cell(row=23, column=1, value="Chi2 statistic (observed):").font = bold_font
        ws.cell(row=23, column=3, value="=SUM(E4:E19)").font = bold_font
        ws.cell(row=23, column=3).number_format = "0.0000"

        ws.cell(row=24, column=1, value="Critical value (df=15, α=0.05):").font = regular_font
        ws.cell(row=24, column=3, value=critical_value_05).font = regular_font

        ws.cell(row=25, column=1, value="Conclusion:").font = bold_font
        ws.cell(row=25, column=3, value='=IF(C23<=C24, "UNIFORM", "NONUNIFORM")').font = bold_font

        ws.cell(row=27, column=1, value="Scaling:").font = bold_font
        ws.cell(row=27, column=3, value="O_i(1000)=O_i/N*1000; E_i(1000)=1000/16=62.5").font = regular_font

        chart_abs = BarChart()
        chart_abs.type = "col"
        chart_abs.style = 10
        chart_abs.title = f"Empirical frequencies O_i for {sheet_name.split('_')[0]}"
        chart_abs.y_axis.title = "Frequency (O_i)"
        chart_abs.x_axis.title = "Value (hex)"
        chart_abs.legend = None

        data_abs = Reference(ws, min_col=2, min_row=3, max_row=19)
        cats_ref = Reference(ws, min_col=1, min_row=4, max_row=19)
        chart_abs.add_data(data_abs, titles_from_data=True)
        chart_abs.set_categories(cats_ref)
        chart_abs.height = 14
        chart_abs.width = 22
        ws.add_chart(chart_abs, "I3")

        chart_1000 = BarChart()
        chart_1000.type = "col"
        chart_1000.style = 11
        chart_1000.title = f"Uniformity of {sheet_name.split('_')[0]} scaled to 1000 steps"
        chart_1000.y_axis.title = "Frequency per 1000 steps"
        chart_1000.x_axis.title = "Value (hex)"
        chart_1000.legend.position = "b"

        data_1000 = Reference(ws, min_col=6, max_col=7, min_row=3, max_row=19)
        chart_1000.add_data(data_1000, titles_from_data=True)
        chart_1000.set_categories(cats_ref)
        chart_1000.height = 14
        chart_1000.width = 22
        ws.add_chart(chart_1000, "I25")

        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 13)

        ws.column_dimensions["A"].width = 16
        ws.column_dimensions["D"].width = 22
        ws.column_dimensions["E"].width = 16
        ws.column_dimensions["F"].width = 18
        ws.column_dimensions["G"].width = 18
        ws.column_dimensions["I"].width = 18

    wb.save(path)
    print(f"\nExcel uniformity report saved: {path}")


def save_uniformity_png_charts(
    nh_counts: list[int],
    nl_counts: list[int],
    total_steps: int,
    out_dir: Path,
) -> list[Path]:
    """
    Saves the uniformity charts of the control nibbles n_H and n_L
    as separate PNG files.

    The charts are built from the absolute observed frequencies O_i.
    The Y axis is fixed in the range from 0 to 8000 so that the bars
    stay lower and there is free space above the expected line.

    In addition, a combined chart is created in which, for each nibble
    value 0..F, two bars are shown side by side: O_i(n_H) and O_i(n_L).
    """
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("\n[WARNING] Failed to import 'matplotlib'. PNG charts were not created.")
        print("Please install matplotlib: pip install matplotlib\n")
        return []

    if total_steps <= 0:
        print("\n[WARNING] PNG charts not created: total_steps must be positive.")
        return []

    out_dir.mkdir(parents=True, exist_ok=True)

    expected_value = total_steps / 16
    x_labels = [f"{i:X}" for i in range(16)]
    x_positions = list(range(16))

    # The Y-axis scale is chosen according to the stream length: for N = 100000 (E = 6250)
    # the range is 0..8000 with step 1000.
    y_min = 0
    y_step = expected_value * 1.28 / 8
    magnitude = 10 ** math.floor(math.log10(y_step))
    y_step = min(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= y_step)
    y_max = y_step * 8
    y_ticks = [y_step * k for k in range(9)]
    if max(max(nh_counts), max(nl_counts)) > y_max * 0.97:
        y_max = max(max(nh_counts), max(nl_counts)) * 1.1
        y_ticks = None

    def safe_savefig(path: Path) -> Path:
        """
        Saves the figure. If the file is open or locked, saves a copy
        with the suffix _new so that the program does not fail.
        """
        try:
            plt.savefig(path, dpi=300, bbox_inches="tight")
            return path
        except PermissionError:
            alt_path = path.with_name(path.stem + "_new" + path.suffix)
            plt.savefig(alt_path, dpi=300, bbox_inches="tight")
            print(f"[WARNING] Chart file is locked: {path}")
            print(f"[OK] Chart saved under a new name: {alt_path}")
            return alt_path

    saved_paths: list[Path] = []

    # ------------------------------------------------------------
    # 1) Separate charts for n_H and n_L from the absolute O_i
    # ------------------------------------------------------------
    chart_configs = [
        (
            "n_H",
            nh_counts,
            "Distribution of observed frequencies O_i for the high nibble n_H",
            out_dir / "uniformity_n_H_Oi.png",
        ),
        (
            "n_L",
            nl_counts,
            "Distribution of observed frequencies O_i for the low nibble n_L",
            out_dir / "uniformity_n_L_Oi.png",
        ),
    ]

    for label, counts, title, path in chart_configs:
        plt.figure(figsize=(10, 6.2), dpi=200)
        plt.bar(x_positions, counts, label=f"Observed frequency O_i for {label}")
        plt.axhline(
            expected_value,
            linestyle="--",
            linewidth=1.5,
            label=f"Expected value E_i = {expected_value:.2f}",
        )
        plt.xticks(x_positions, x_labels)
        if y_ticks is not None:
            plt.yticks(y_ticks)
        plt.ylim(y_min, y_max)
        plt.xlabel("Nibble value, hex", labelpad=10)
        plt.ylabel("Observed frequency O_i", labelpad=10)
        plt.title(title, pad=18)
        plt.grid(axis="y", alpha=0.25)
        plt.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=1, frameon=False)
        plt.subplots_adjust(bottom=0.24, top=0.88)

        saved_path = safe_savefig(path)
        plt.close()
        saved_paths.append(saved_path)

    # ------------------------------------------------------------
    # 2) Combined chart: n_H and n_L side by side for each value 0..F
    # ------------------------------------------------------------
    combined_path = out_dir / "uniformity_n_H_n_L_Oi_combined.png"
    bar_width = 0.38
    x_left = [x - bar_width / 2 for x in x_positions]
    x_right = [x + bar_width / 2 for x in x_positions]

    plt.figure(figsize=(11.5, 6.4), dpi=200)
    plt.bar(x_left, nh_counts, width=bar_width, label="O_i for n_H")
    plt.bar(x_right, nl_counts, width=bar_width, label="O_i for n_L")
    plt.axhline(
        expected_value,
        linestyle="--",
        linewidth=1.5,
        label=f"Expected value E_i = {expected_value:.2f}",
    )
    plt.xticks(x_positions, x_labels)
    if y_ticks is not None:
        plt.yticks(y_ticks)
    plt.ylim(y_min, y_max)
    plt.xlabel("Nibble value, hex", labelpad=10)
    plt.ylabel("Observed frequency O_i", labelpad=10)
    plt.title("Comparison of the observed frequencies O_i for n_H and n_L", pad=18)
    plt.grid(axis="y", alpha=0.25)
    plt.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=3, frameon=False)
    plt.subplots_adjust(bottom=0.24, top=0.88)

    saved_combined_path = safe_savefig(combined_path)
    plt.close()
    saved_paths.append(saved_combined_path)

    print("\nPNG uniformity charts of O_i saved:")
    for path in saved_paths:
        print(f"- {path}")

    return saved_paths

# ============================================================
# 6. Computation for one stream length
# ============================================================

def theoretical_average_ddt(automaton: list[list[int]]) -> dict:
    """
    Theoretical DDT averaged over all 256 control values n:

        P(Δx -> Δy) = #{(q, n) : Δ(q,n) xor Δ(q xor Δx, n) = Δy} / 65536.

    If n_i is uniformly distributed and independent of q_i, the experimental
    DDT of the stream mode should converge to it.
    """
    import numpy as np

    a = np.array(automaton, dtype=np.int64)
    q = np.arange(256)[:, None]
    n = np.arange(256)[None, :]
    T = a[a[q, n >> 4], n & 15]
    counts = np.zeros((256, 256), dtype=np.int64)
    for dx in range(256):
        dy = (T ^ T[q ^ dx, n]).ravel()
        counts[dx] = np.bincount(dy, minlength=256)
    probs = counts / 65536.0
    k = int(np.argmax(probs[1:]))
    ent = [entropy_from_counts(list(counts[dx])) for dx in range(1, 256)]
    return {
        "probabilities": probs,
        "dp_max": float(probs[1:].flat[k]),
        "dp_max_delta_x": k // 256 + 1,
        "dp_max_delta_y": k % 256,
        "entropy_avg": sum(ent) / len(ent),
    }


def run_one_length(
    *,
    automaton: list[list[int]],
    key: bytes,
    stream: bytes,
    out_dir: Path,
    theory: dict,
) -> dict:
    """Full computation for one stream length; returns the results for comparison."""
    from scipy import stats

    out_dir.mkdir(parents=True, exist_ok=True)
    length = len(stream)
    trace_steps = length if CONTROL_TRACE_STEPS is None else min(CONTROL_TRACE_STEPS, length)

    print("\n" + "#" * 80)
    print(f"# STREAM LENGTH L = {length}")
    print("#" * 80)

    # ------------------------------------------------------------
    # Save the trajectory of the control value n_i
    # ------------------------------------------------------------

    control_trace_path = out_dir / "control_trajectory_n_i.csv"

    save_control_trajectory_csv(
        automaton=automaton,
        key=key,
        stream=stream,
        round_number=ROUND_NUMBER,
        path=control_trace_path,
        max_steps=trace_steps,
    )

    print("=" * 80)
    print("CONTROL TRAJECTORY SAVED")
    print("=" * 80)
    print(f"Control trajectory: {control_trace_path}")
    print(f"Saved steps       : {trace_steps}")
    print("=" * 80)

    # ------------------------------------------------------------
    # Main DDT computation
    # ------------------------------------------------------------

    result = compute_full_experimental_ddt_stream(
        automaton=automaton,
        key=key,
        stream=stream,
        round_number=ROUND_NUMBER,
    )

    ddt_counts = result["counts"]
    ddt_probabilities = result["probabilities"]
    summary = result["summary"]

    counts_path = out_dir / "experimental_ddt_counts_256x256.csv"
    probabilities_path = out_dir / "experimental_ddt_probabilities_256x256.csv"
    entropy_path = out_dir / "experimental_ddt_entropy_by_delta_x.csv"
    summary_path = out_dir / "experimental_ddt_summary.txt"

    save_ddt_counts_csv(ddt_counts, counts_path)
    save_ddt_probabilities_csv(ddt_probabilities, probabilities_path)
    save_entropy_csv(summary, entropy_path)
    save_key_and_stream_info(
        key=key,
        stream=stream,
        summary=summary,
        out_dir=out_dir,
    )
    save_summary_txt(summary, summary_path)

    print("\n" + "=" * 80)
    print("FULL EXPERIMENTAL DDT SAVED")
    print("=" * 80)
    print(f"Counts DDT        : {counts_path}")
    print(f"Probabilities DDT : {probabilities_path}")
    print(f"Entropy           : {entropy_path}")
    print(f"Summary           : {summary_path}")
    print(f"Key/stream info   : {out_dir / 'experimental_ddt_key_and_stream_info.txt'}")
    print(f"Input stream      : {out_dir / 'experimental_ddt_input_stream_hex.txt'}")
    print(f"Control trajectory: {control_trace_path}")

    print("\nMain result:")
    print(f"DP_max  = {summary['dp_max']:.10f}")
    print(f"Δx      = {summary['dp_max_delta_x']:02X}")
    print(f"Δy      = {summary['dp_max_delta_y']:02X}")
    print(f"H_min   = {summary['entropy_min']:.10f}")
    print(f"H_avg   = {summary['entropy_avg']:.10f}")
    print(f"H_max   = {summary['entropy_max']:.10f}")

    # ------------------------------------------------------------
    # Analysis of the distribution of the control sequence n_i
    # and saving the Excel report with uniformity charts
    # ------------------------------------------------------------

    nh_counts, nl_counts, total_steps = check_nibbles_uniformity(control_trace_path)

    if total_steps > 0:
        uniformity_excel_path = out_dir / "control_sequence_uniformity_analysis.xlsx"
        save_uniformity_excel(
            nh_counts=nh_counts,
            nl_counts=nl_counts,
            total_steps=total_steps,
            path=uniformity_excel_path,
        )
        print(f"Uniformity Excel : {uniformity_excel_path}")

        uniformity_charts_dir = out_dir / "uniformity_charts"
        uniformity_png_paths = save_uniformity_png_charts(
            nh_counts=nh_counts,
            nl_counts=nl_counts,
            total_steps=total_steps,
            out_dir=uniformity_charts_dir,
        )
        for png_path in uniformity_png_paths:
            print(f"Uniformity PNG   : {png_path}")

    chi2_h, p_h = stats.chisquare(nh_counts)
    chi2_l, p_l = stats.chisquare(nl_counts)

    theor = theory["probabilities"]
    tvd_theor = sum(
        0.5 * sum(abs(ddt_probabilities[dx][dy] - theor[dx][dy]) for dy in range(256))
        for dx in range(1, 256)
    ) / 255
    # uniform distribution over nonzero dy: 0 for dy = 0, 1/255 for dy != 0
    tvd_unif = sum(
        0.5 * sum(abs(ddt_probabilities[dx][dy] - (UNIFORM_P if dy else 0.0)) for dy in range(256))
        for dx in range(1, 256)
    ) / 255

    return {
        "L": length,
        "dp_max": summary["dp_max"],
        "dp_max_delta_x": summary["dp_max_delta_x"],
        "dp_max_delta_y": summary["dp_max_delta_y"],
        "entropy_min": summary["entropy_min"],
        "entropy_avg": summary["entropy_avg"],
        "entropy_max": summary["entropy_max"],
        "tvd_theor": tvd_theor,
        "tvd_unif": tvd_unif,
        "trace_steps": total_steps,
        "chi2_n_H": float(chi2_h), "p_n_H": float(p_h),
        "chi2_n_L": float(chi2_l), "p_n_L": float(p_l),
    }


# ============================================================
# 7. Comparison of stream lengths and conclusions
# ============================================================

def comparison_conclusions(rows: list[dict], theory: dict, key: bytes, n0: int, alpha: float = ALPHA) -> list[str]:
    m = 2 * len(rows)                 # number of chi-square tests (n_H and n_L for each length)
    alpha_b = alpha / m               # Bonferroni-corrected threshold
    lines = []
    lines.append("=" * 100)
    lines.append("COMPARISON OF RESULTS FOR DIFFERENT STREAM LENGTHS (one key, one continuous chain n_i)")
    lines.append("=" * 100)
    lines.append(f"Key K = {key.hex().upper()}, n0 = {n0:02X}, round r = {ROUND_NUMBER}, stream seed = {RANDOM_SEED}")
    lines.append("The stream of length L is the beginning of one and the same stream of maximum length.")
    lines.append(f"Theoretical DDT averaged over n: DP_max = {theory['dp_max']:.6f} "
                 f"(Δx = {theory['dp_max_delta_x']:02X}, Δy = {theory['dp_max_delta_y']:02X}), "
                 f"mean row entropy = {theory['entropy_avg']:.6f}")
    lines.append(f"Uniform distribution over the 255 nonzero Δy: 1/255 = {UNIFORM_P:.8f}, entropy log2(255) = {UNIFORM_H:.6f}")
    lines.append(f"Chi-square tests: {m}; level alpha = {alpha}; Bonferroni-corrected threshold alpha/{m} = {alpha_b:.5f}")
    lines.append("")
    head = (f"{'L':>9} | {'DP_max':>9} | {'Δx':>2} {'Δy':>2} | {'H_min':>7} | {'H_avg':>7} | {'H_max':>7} | "
            f"{'TVD theor':>8} | {'TVD 1/255':>9} | {'p(n_H)':>7} | {'p(n_L)':>7}")
    lines.append(head)
    lines.append("-" * len(head))
    for r in rows:
        lines.append(
            f"{r['L']:>9} | {r['dp_max']:>9.6f} | {r['dp_max_delta_x']:02X} {r['dp_max_delta_y']:02X} | "
            f"{r['entropy_min']:>7.4f} | {r['entropy_avg']:>7.4f} | {r['entropy_max']:>7.4f} | "
            f"{r['tvd_theor']:>8.5f} | {r['tvd_unif']:>9.5f} | {r['p_n_H']:>7.4f} | {r['p_n_L']:>7.4f}"
        )
    lines.append("")
    lines.append("CONCLUSIONS")
    lines.append("-" * 100)
    for r in rows:
        lines.append(f"L = {r['L']}:")
        lines.append(f"  DP_max = {r['dp_max']:.6f} at Δx = {r['dp_max_delta_x']:02X}, Δy = {r['dp_max_delta_y']:02X} "
                     f"({r['dp_max'] / theory['dp_max']:.2f} of the theoretical {theory['dp_max']:.6f}; "
                     f"{r['dp_max'] / UNIFORM_P:.2f} of 1/255)")
        lines.append(f"  DDT row entropy: min {r['entropy_min']:.4f}, mean {r['entropy_avg']:.4f}, "
                     f"max {r['entropy_max']:.4f} (theory {theory['entropy_avg']:.4f}, ideal log2(255) = {UNIFORM_H:.4f})")
        lines.append(f"  distance to the theoretical DDT {r['tvd_theor']:.5f}, to the uniform 1/255 {r['tvd_unif']:.5f}")
        for name, p, chi2 in (("n_H", r["p_n_H"], r["chi2_n_H"]), ("n_L", r["p_n_L"], r["chi2_n_L"])):
            verdict = (f"UNIFORM (p-value > {alpha_b:.5f}, Bonferroni-corrected)" if p > alpha_b
                       else f"NONUNIFORM (p-value <= {alpha_b:.5f}, Bonferroni-corrected)")
            lines.append(f"  {name}: Chi2 = {chi2:.4f}, p-value = {p:.5f} -> {verdict}")
        lines.append("")

    first, last = rows[0], rows[-1]
    lines.append("Overall conclusion:")
    lines.append(f"  * As L grows from {first['L']} to {last['L']}, DP_max decreases from {first['dp_max']:.6f} "
                 f"to {last['dp_max']:.6f} and approaches the theoretical {theory['dp_max']:.6f};")
    lines.append("    for small L, DP_max is inflated by statistical noise (few pairs per DDT cell).")
    lines.append(f"  * The mean row entropy grows from {first['entropy_avg']:.4f} to {last['entropy_avg']:.4f} "
                 f"(theory {theory['entropy_avg']:.4f}).")
    lines.append(f"  * The distance to the theoretical DDT falls from {first['tvd_theor']:.5f} to {last['tvd_theor']:.5f} "
                 f"(roughly as 1/sqrt(L)), while the distance to the uniform 1/255 stays about {last['tvd_unif']:.3f}:")
    lines.append("    the experimental DDT converges to the DDT of the automaton averaged over n, not to the uniform distribution.")
    bad = [f"{name} at L = {r['L']}" for r in rows
           for name, p in (("n_H", r["p_n_H"]), ("n_L", r["p_n_L"])) if p <= alpha_b]
    raw = [f"{name} at L = {r['L']} (p = {p:.4f})" for r in rows
           for name, p in (("n_H", r["p_n_H"]), ("n_L", r["p_n_L"])) if alpha_b < p <= alpha]
    if bad:
        lines.append(f"  * Uniformity of the nibbles is rejected with the Bonferroni correction (p <= {alpha_b:.5f}): {', '.join(bad)}.")
    else:
        lines.append(f"  * Uniformity of the nibbles n_H and n_L is not rejected for any length "
                     f"(all p-values > {alpha_b:.5f} with the Bonferroni correction for {m} tests).")
    if raw:
        lines.append(f"    Without the correction (p <= {alpha}), it would be rejected for: {', '.join(raw)}; with {m} tests "
                     f"at level {alpha}, such cases are expected {alpha * m:.1f} times on average.")
    return lines


def save_comparison_excel(rows: list[dict], theory: dict, key: bytes, n0: int, path: Path) -> None:
    try:
        import openpyxl
        from openpyxl.chart import LineChart, Reference
        from openpyxl.styles import Font
    except ImportError:
        print("[WARNING] openpyxl is not installed; the comparison Excel file was not created.")
        return

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Comparison"
    ws["A1"] = "Experimental DDT, stream mode: one key, different stream lengths"
    ws["A1"].font = Font(size=14, bold=True)
    ws["A2"] = f"Key = {key.hex().upper()}, n0 = {n0:02X}, round = {ROUND_NUMBER}, stream seed = {RANDOM_SEED}"
    ws["A3"] = (f"Theoretical DDT averaged over n: DP_max = {theory['dp_max']:.6f}, "
                f"row entropy = {theory['entropy_avg']:.6f}; uniform over 255 nonzero dy: 1/255 = {UNIFORM_P:.8f}, "
                f"H = log2(255) = {UNIFORM_H:.6f}")
    m = 2 * len(rows)
    alpha_b = ALPHA / m
    ws["A4"] = (f"Chi-square verdicts use the Bonferroni correction for {m} tests: "
                f"alpha / m = {ALPHA} / {m} = {alpha_b:.5f}")
    header = ["L", "DP_max", "DP_max theoretical", "Δx", "Δy", "H_min", "H_avg", "H_max", "H theoretical",
              "TVD to theoretical", "TVD to uniform 1/255", "Chi2 n_H", "p n_H", "n_H verdict",
              "Chi2 n_L", "p n_L", "n_L verdict"]
    ws.append(header)            # row 4 holds the note on the Bonferroni correction, the header is in row 5
    for c in ws[5]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([
            r["L"], r["dp_max"], theory["dp_max"], f"{r['dp_max_delta_x']:02X}", f"{r['dp_max_delta_y']:02X}",
            r["entropy_min"], r["entropy_avg"], r["entropy_max"], theory["entropy_avg"],
            r["tvd_theor"], r["tvd_unif"],
            r["chi2_n_H"], r["p_n_H"], "uniform" if r["p_n_H"] > alpha_b else "NOT uniform",
            r["chi2_n_L"], r["p_n_L"], "uniform" if r["p_n_L"] > alpha_b else "NOT uniform",
        ])
    for i, w in enumerate([10, 12, 18, 6, 6, 10, 10, 10, 14, 18, 15, 10, 10, 14, 10, 10, 14], 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    first, last = 6, 5 + len(rows)
    cats = Reference(ws, min_col=1, min_row=first, max_row=last)
    for title, cols, anchor in (("DP_max vs stream length", (2, 3), "A12"),
                                ("Distance to theoretical / uniform DDT", (10, 11), "J12")):
        ch = LineChart()
        ch.title = title
        ch.x_axis.title = "Stream length L"
        for col in cols:
            ch.add_data(Reference(ws, min_col=col, min_row=5, max_row=last), titles_from_data=True)
        ch.set_categories(cats)
        ch.height, ch.width = 9, 16
        ws.add_chart(ch, anchor)
    wb.save(path)
    print(f"Comparison Excel: {path}")


# ============================================================
# 8. Main run
# ============================================================

def parse_args() -> None:
    """
    Command-line parameters; without parameters, the settings at the beginning of the file are used.

    Examples (from the repository root):
        python experiments/ddt/experimental_ddt_stream.py
        python experiments/ddt/experimental_ddt_stream.py --lengths 10000 100000 --key 00112233445566778899AABBCCDDEEFF
    """
    import argparse

    global STREAM_LENGTHS, FIXED_KEY_HEX, RANDOM_SEED, ROUND_NUMBER, CONTROL_TRACE_STEPS, OUT_DIR

    ap = argparse.ArgumentParser(description="Experimental DDT of A_sigma in the stream mode for different stream lengths")
    ap.add_argument("--lengths", type=int, nargs="+", default=STREAM_LENGTHS,
                    help="stream lengths, for example 10000 100000 1000000 10000000")
    ap.add_argument("--key", default=FIXED_KEY_HEX,
                    help="key, 32 hex characters (default: the key from the article)")
    ap.add_argument("--seed", type=int, default=RANDOM_SEED, help="seed of the random stream")
    ap.add_argument("--round", type=int, default=ROUND_NUMBER, help="round number r")
    ap.add_argument("--trace-steps", type=int, default=CONTROL_TRACE_STEPS,
                    help="how many steps of the trajectory n_i to save to CSV (default: all)")
    ap.add_argument("--out", type=Path, default=OUT_DIR, help="output folder")
    args = ap.parse_args()

    STREAM_LENGTHS = args.lengths
    FIXED_KEY_HEX = args.key
    RANDOM_SEED = args.seed
    ROUND_NUMBER = args.round
    CONTROL_TRACE_STEPS = args.trace_steps
    OUT_DIR = args.out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    rng = random.Random(RANDOM_SEED)

    automaton = load_automaton_from_text(AUTOMATON_TEXT)

    key = bytes.fromhex(FIXED_KEY_HEX) if FIXED_KEY_HEX else random_key_16()
    if len(key) != 16:
        raise ValueError("FIXED_KEY_HEX must specify exactly 16 bytes (32 hex characters).")
    n0 = compute_n0(key, ROUND_NUMBER)

    lengths = sorted(STREAM_LENGTHS)
    full_stream = random_byte_stream(lengths[-1], rng)

    theory = theoretical_average_ddt(automaton)

    rows = []
    for length in lengths:
        rows.append(run_one_length(
            automaton=automaton,
            key=key,
            stream=full_stream[:length],
            out_dir=OUT_DIR / f"L_{length}",
            theory=theory,
        ))

    lines = comparison_conclusions(rows, theory, key, n0)
    text = "\n".join(lines)
    print("\n" + text)
    (OUT_DIR / "comparison_by_length.txt").write_text(text + "\n", encoding="utf-8")
    with (OUT_DIR / "comparison_by_length.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    save_comparison_excel(rows, theory, key, n0, OUT_DIR / "comparison_by_length.xlsx")
    print(f"Comparison (text): {OUT_DIR / 'comparison_by_length.txt'}")


if __name__ == "__main__":
    parse_args()
    main()
