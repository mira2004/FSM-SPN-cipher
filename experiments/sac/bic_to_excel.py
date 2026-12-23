"""Export saved FSM BIC results to an Excel workbook.

Run from the project root:
    python -m experiments.sac.bic_to_excel

Dependencies:
    python -m pip install numpy openpyxl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def read_result(folder: Path, round_number: int):
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    with np.load(folder / "bic_pairs.npz", allow_pickle=False) as data:
        rounds = data["rounds"].tolist()
        if round_number not in rounds:
            raise ValueError(f"{folder}: round {round_number} is missing.")
        rho = data["rho"][rounds.index(round_number)]
        if rho.shape != (128, 8128):
            raise ValueError(f"{folder}: unexpected array shape {rho.shape}.")
        values = rho[np.isfinite(rho)]
        if not values.size:
            raise ValueError(f"{folder}: all correlations are undefined.")
        if np.any(np.abs(values) > 1):
            raise ValueError(f"{folder}: correlation outside [-1, 1].")
        metrics = [
            float(values.mean()),
            float(values.std(ddof=0)),
            float(np.abs(values).mean()),
            float(np.abs(values).max()),
        ]
        undefined = int(rho.size - values.size)
    return meta, metrics, undefined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path,
                        default=Path(__file__).resolve().parent / "bic_results")
    parser.add_argument("--round", type=int, default=8)
    parser.add_argument("--samples", type=int, default=100000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--chunk", type=int, default=500)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    selected = {}
    for meta_path in sorted(args.results.rglob("meta.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        matches = (
            meta.get("samples") == args.samples
            and meta.get("seed") == args.seed
            and meta.get("chunk") == args.chunk
            and args.round in meta.get("rounds", [])
            and meta.get("matrix") in ("pt", "key")
        )
        if matches:
            mode = meta["matrix"]
            if mode in selected:
                parser.error(f"Multiple matching {mode} series. Specify a narrower --results directory.")
            selected[mode] = meta_path.parent
    if set(selected) != {"pt", "key"}:
        parser.error(
            f"Could not find both pt and key series in {args.results} "
            f"for N={args.samples}, seed={args.seed}, chunk={args.chunk}, round={args.round}."
        )

    book = Workbook()
    sheet = book.active
    sheet.title = "BIC"
    sheet.append(["Bit independence criterion (BIC) results for FSM"])
    sheet.merge_cells("A1:F1")
    sheet["A1"].font = Font(size=14, bold=True, color="17365D")
    sheet.append([
        f"Round {args.round}. N = {args.samples:,}. Seed = {args.seed}. "
        "Standard deviation computed with ddof = 0."
    ])
    sheet.merge_cells("A2:F2")
    sheet.append([])
    sheet.append([
        "Cipher", "Bit flipped in", "Mean r",
        "Standard deviation of r", "Mean |r|", "Maximum |r|",
    ])
    notes = []
    bit_orders = []
    for mode, label in (("pt", "Plaintext"), ("key", "Key")):
        meta, metrics, undefined = read_result(selected[mode], args.round)
        bit_orders.append(meta.get("bit_order"))
        sheet.append(["FSM", label, *metrics])
        notes.append(f"Undefined correlations ({label}) = {undefined}.")
    if len(set(bit_orders)) != 1:
        parser.error("The series use different bit orders.")

    for cell in sheet[4]:
        cell.fill = PatternFill("solid", fgColor="17365D")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    sheet.row_dimensions[4].height = 42
    for row in sheet.iter_rows(min_row=5, max_row=6, min_col=3, max_col=6):
        row[0].number_format = "0.00000E+00"
        for cell in row[1:]:
            cell.number_format = "0.000000"
    for index, width in enumerate([12, 24, 22, 25, 22, 24], start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for index, note in enumerate(notes, start=8):
        sheet.cell(index, 1, note)
        sheet.merge_cells(start_row=index, start_column=1, end_row=index, end_column=6)
    for index, mode in enumerate(("pt", "key"), start=11):
        sheet.cell(index, 1, f"Source ({mode}) · bic_results/{selected[mode].name}")
        sheet.merge_cells(start_row=index, start_column=1, end_row=index, end_column=6)
        sheet.cell(index, 1).alignment = Alignment(wrap_text=True)
        sheet.row_dimensions[index].height = 32
    sheet.freeze_panes = "C5"
    sheet.sheet_view.showGridLines = False
    output = args.output or args.results / "FSM_BIC_table.xlsx"
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        book.save(output)
    except PermissionError:
        parser.error(f"Close {output} in Excel and rerun the command.")
    print(f"Excel workbook saved to {output.resolve()}")


if __name__ == "__main__":
    main()
