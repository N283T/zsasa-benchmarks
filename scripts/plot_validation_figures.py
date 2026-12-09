#!/usr/bin/env python3
"""Generate validation-focused exploratory figures from existing CSV results.

The script intentionally reads the checked benchmark CSV exports directly instead of
reconstructing plots from a database.  That keeps this first validation pass small,
repeatable, and close to the legacy validation scripts in
``/Users/nagaet/freesasa-zig/benchmarks``.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import numpy as np

try:
    from scripts.benchlib.reporting import adopted_for_reporting
except ModuleNotFoundError:  # pragma: no cover - supports direct script execution
    from benchlib.reporting import adopted_for_reporting

try:
    from scripts.benchlib.metrics import r2_score, relative_error_percent
except ModuleNotFoundError:  # pragma: no cover - supports direct script execution
    from benchlib.metrics import r2_score, relative_error_percent

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT.joinpath("results", "benchmark.duckdb")
DEFAULT_STATIC_DIR = ROOT.joinpath("results", "validation", "zsasa_v0_6_0_ecoli")
DEFAULT_MD_DIR = ROOT.joinpath("results", "validation_md", "zsasa_v0_6_0_5wvo_C_validation")
DEFAULT_OUT_DIR = ROOT.joinpath("results", "figures", "validation")

ID_COLUMNS = {"structure", "n_atoms", "frame"}
TOOL_ORDER = [
    "zsasa_f64",
    "zsasa_f32",
    "zsasa_filter_f64",
    "zsasa_filter_f32",
    "zsasa_bitmask_f64",
    "zsasa_bitmask_f32",
    "zsasa_bitmask_corrected_f64",
    "zsasa_bitmask_corrected_f32",
    "zsasa_cli_f64",
    "zsasa_cli_f32",
    "zsasa_cli_filter_f64",
    "zsasa_cli_filter_f32",
    "zsasa_cli_bitmask_f64",
    "zsasa_cli_bitmask_f32",
    "zsasa_mdtraj",
    "zsasa_mdtraj_filter",
    "zsasa_mdanalysis",
    "zsasa_mdanalysis_filter",
    "rustsasa",
    "lahuta",
    "lahuta_bitmask",
    "mdtraj",
    "freesasa",
]
COLORS = {
    # References / external tools
    "freesasa": "#3498db",  # blue
    "mdtraj": "#2c7fb8",  # blue
    "rustsasa": "#e74c3c",  # red
    "lahuta": "#8e44ad",  # purple
    "lahuta_bitmask": "#c39bd3",  # light purple
    # zsasa/Zig family: yellow/orange across every figure
    "zsasa_f64": "#f39c12",
    "zsasa_f32": "#f6c85f",
    "zsasa_filter_f64": "#935116",
    "zsasa_filter_f32": "#ca6f1e",
    "zsasa_bitmask_f64": "#e67e22",
    "zsasa_bitmask_f32": "#ffb347",
    "zsasa_bitmask_corrected_f64": "#d35400",
    "zsasa_bitmask_corrected_f32": "#f5b041",
    "zsasa_cli_f64": "#f39c12",
    "zsasa_cli_f32": "#f6c85f",
    "zsasa_cli_filter_f64": "#935116",
    "zsasa_cli_filter_f32": "#ca6f1e",
    "zsasa_cli_bitmask_f64": "#e67e22",
    "zsasa_cli_bitmask_f32": "#ffb347",
    "zsasa_mdtraj": "#d35400",
    "zsasa_mdanalysis": "#b9770e",
    "zsasa_mdtraj_filter": "#6e2c00",
    "zsasa_mdanalysis_filter": "#9a7d0a",
}
STATIC_STORY_COLORS = {
    "zsasa_f64": COLORS["zsasa_f64"],
    "zsasa_bitmask_f32": "#d35400",
    "zsasa_bitmask_corrected_f32": "#b9770e",
}
MD_STORY_COLORS = {
    "zsasa_cli_f64": COLORS["zsasa_cli_f64"],
    "zsasa_cli_bitmask_f32_single": "#d35400",
    "zsasa_cli_bitmask_f32_single_corrected": "#b9770e",
}
DISPLAY_NAMES = {
    "freesasa": "FreeSASA",
    "mdtraj": "MDTraj",
    "rustsasa": "RustSASA",
    "lahuta": "Lahuta",
    "lahuta_bitmask": "Lahuta bitmask",
    "zsasa_f64": "zsasa f64",
    "zsasa_f32": "zsasa f32",
    "zsasa_filter_f64": "zsasa filter f64",
    "zsasa_filter_f32": "zsasa filter f32",
    "zsasa_bitmask_f64": "zsasa bitmask f64",
    "zsasa_bitmask_f32": "zsasa bitmask f32",
    "zsasa_bitmask_corrected_f64": "zsasa bitmask corrected f64",
    "zsasa_bitmask_corrected_f32": "zsasa bitmask corrected f32",
    "zsasa_cli_f64": "zsasa CLI f64",
    "zsasa_cli_f32": "zsasa CLI f32",
    "zsasa_cli_filter_f64": "zsasa CLI filter f64",
    "zsasa_cli_filter_f32": "zsasa CLI filter f32",
    "zsasa_cli_bitmask_f64": "zsasa CLI bitmask f64",
    "zsasa_cli_bitmask_f32": "zsasa CLI bitmask f32",
    "zsasa_mdtraj": "zsasa + MDTraj XTC",
    "zsasa_mdanalysis": "zsasa + MDAnalysis XTC",
    "zsasa_mdtraj_filter": "zsasa + MDTraj XTC filter",
    "zsasa_mdanalysis_filter": "zsasa + MDAnalysis XTC filter",
}


@dataclass(frozen=True)
class PairSummary:
    n: int
    r2: float
    mean_error_percent: float
    max_error_percent: float
    mean_abs_delta: float
    max_abs_delta: float


@dataclass(frozen=True)
class ResultCsv:
    path: Path
    points: int
    label: str
    rows: list[dict[str, str]]


@dataclass(frozen=True)
class SummaryRecord:
    group: str
    points: int
    candidate: str
    summary: PairSummary


@dataclass(frozen=True)
class ScatterSpec:
    csv_data: ResultCsv
    reference: str
    candidate: str


def run_column_name(run: dict[str, object]) -> str:
    """Map benchmark_runs metadata to the plotting column names used in figures."""
    benchmark_kind = str(run.get("benchmark_kind") or "")
    tool_id = str(run.get("tool_id") or "")
    precision = str(run.get("precision") or "")
    mode = str(run.get("mode") or "")
    variant = str(run.get("variant") or "")

    if tool_id == "freesasa_batch":
        return "freesasa"
    if tool_id == "mdtraj":
        return "mdtraj"
    if tool_id == "rustsasa":
        return "rustsasa"
    if tool_id in {
        "zsasa_mdtraj",
        "zsasa_mdanalysis",
        "zsasa_mdtraj_filter",
        "zsasa_mdanalysis_filter",
    }:
        return tool_id
    if tool_id == "lahuta":
        return "lahuta_bitmask" if mode == "bitmask" else "lahuta"
    if tool_id == "zsasa":
        # The filter mode returns standard SR areas, but it is its own series.
        prefix = {"bitmask": "zsasa_bitmask", "bitmask_filter": "zsasa_filter"}.get(mode, "zsasa")
        if variant == "corrected":
            prefix = "zsasa_bitmask_corrected"
        return f"{prefix}_{precision}"
    if tool_id == "zig":
        prefix = "zsasa_cli" if benchmark_kind == "trajectory_validation" else "zsasa"
        return f"{prefix}_{precision}"
    if tool_id == "zig_filter":
        prefix = "zsasa_cli_filter" if benchmark_kind == "trajectory_validation" else "zsasa_filter"
        return f"{prefix}_{precision}"
    if tool_id == "zig_bitmask":
        prefix = (
            "zsasa_cli_bitmask" if benchmark_kind == "trajectory_validation" else "zsasa_bitmask"
        )
        return f"{prefix}_{precision}_{variant}" if variant else f"{prefix}_{precision}"
    if precision and mode == "bitmask":
        return f"{tool_id}_bitmask_{precision}"
    if precision:
        return f"{tool_id}_{precision}"
    return tool_id


def run_points(run: dict[str, object]) -> int | None:
    value = run.get("n_points") if run.get("n_points") is not None else run.get("n_slices")
    return int(value) if value is not None else None


def structure_sort_key(structure_id: str) -> tuple[int, object]:
    match = re.fullmatch(r"frame_(\d+)", structure_id)
    if match:
        return (0, int(match.group(1)))
    return (1, structure_id)


def db_scalar_to_text(value: object) -> str:
    return "" if value is None else str(value)


def load_run_values(
    con: duckdb.DuckDBPyConnection, run_id: str
) -> dict[str, tuple[int | None, float | None]]:
    rows = con.execute(
        """
        SELECT structure_id, n_atoms, total_sasa
        FROM validation_results
        WHERE run_id = ?
        ORDER BY structure_id
        """,
        [run_id],
    ).fetchall()
    return {str(structure_id): (n_atoms, total_sasa) for structure_id, n_atoms, total_sasa in rows}


def load_validation_tables_from_db(
    db_path: Path,
    *,
    benchmark_kind: str,
    reference_tool_id: str,
    reference_column: str,
    algorithm: str | None = "sr",
    dataset_id: str | None = None,
) -> list[ResultCsv]:
    """Load validation results from DuckDB and pivot runs into figure-ready tables."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        available_columns = {
            row[1] for row in con.execute("PRAGMA table_info('benchmark_runs')").fetchall()
        }
        optional_columns = {
            "variant": "variant" if "variant" in available_columns else "NULL AS variant",
            "source_path": (
                "source_path" if "source_path" in available_columns else "NULL AS source_path"
            ),
            "status": "status" if "status" in available_columns else "'imported' AS status",
        }
        query = f"""
            SELECT run_id, benchmark_kind, dataset_id, tool_id, algorithm, precision, mode,
                   {optional_columns["variant"]}, n_points, n_slices, threads, source_kind,
                   {optional_columns["source_path"]}, {optional_columns["status"]}
            FROM benchmark_runs
            WHERE benchmark_kind = ?
              AND (? IS NULL OR algorithm = ?)
              AND (? IS NULL OR dataset_id = ?)
            ORDER BY dataset_id, algorithm, COALESCE(n_points, n_slices), tool_id,
                     precision, mode, run_id
        """
        columns = [
            "run_id",
            "benchmark_kind",
            "dataset_id",
            "tool_id",
            "algorithm",
            "precision",
            "mode",
            "variant",
            "n_points",
            "n_slices",
            "threads",
            "source_kind",
            "source_path",
            "status",
        ]
        run_rows = con.execute(
            query,
            [benchmark_kind, algorithm, algorithm, dataset_id, dataset_id],
        ).fetchall()
        filter_adopted = "source_path" in available_columns and "status" in available_columns
        runs = [
            dict(zip(columns, row, strict=True))
            for row in run_rows
            if not filter_adopted or adopted_for_reporting(benchmark_kind, row[-2], row[-1])
        ]

        grouped: dict[tuple[str, str, int], list[dict[str, object]]] = {}
        for run in runs:
            points = run_points(run)
            if points is None:
                continue
            key = (str(run["dataset_id"]), str(run["algorithm"]), points)
            grouped.setdefault(key, []).append(run)

        tables: list[ResultCsv] = []
        for (group_dataset_id, group_algorithm, points), group_runs in sorted(
            grouped.items(), key=lambda item: (item[0][0], item[0][1], item[0][2])
        ):
            reference_runs = [run for run in group_runs if run["tool_id"] == reference_tool_id]
            if not reference_runs:
                continue

            rows_by_structure: dict[str, dict[str, str]] = {}
            for run in reference_runs + [
                run for run in group_runs if run["tool_id"] != reference_tool_id
            ]:
                column = run_column_name(run)
                for structure_id, (n_atoms, total_sasa) in load_run_values(
                    con, str(run["run_id"])
                ).items():
                    is_frame = structure_id.startswith("frame_")
                    row = rows_by_structure.setdefault(
                        structure_id,
                        {
                            "frame" if is_frame else "structure": (
                                structure_id.removeprefix("frame_") if is_frame else structure_id
                            )
                        },
                    )
                    if n_atoms is not None:
                        row["n_atoms"] = db_scalar_to_text(n_atoms)
                    elif "n_atoms" not in row and not is_frame:
                        row["n_atoms"] = ""
                    row[column] = db_scalar_to_text(total_sasa)

            sorted_rows = [
                rows_by_structure[key] for key in sorted(rows_by_structure, key=structure_sort_key)
            ]
            label = f"{benchmark_kind} {group_dataset_id} {group_algorithm} {points}p"
            # Keep the reference column name stable even if the raw DB tool maps differently.
            if reference_column != run_column_name(reference_runs[0]):
                for row in sorted_rows:
                    raw_ref = run_column_name(reference_runs[0])
                    if raw_ref in row:
                        row[reference_column] = row.pop(raw_ref)
            tables.append(ResultCsv(path=db_path, points=points, label=label, rows=sorted_rows))
        return tables
    finally:
        con.close()


def parse_result_points(path: Path) -> int:
    """Return the point count encoded in validation result CSV names."""
    match = re.fullmatch(r"results_(?:lahuta_)?(\d+)\.csv", path.name)
    if match is None:
        raise ValueError(f"unrecognized validation results file name: {path.name}")
    return int(match.group(1))


def discover_result_csvs(directory: Path) -> list[Path]:
    """Find validation CSV files sorted by point count and then file name."""
    return sorted(
        directory.glob("results*.csv"), key=lambda path: (parse_result_points(path), path.name)
    )


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def select_columns(csvs: list[ResultCsv], columns: set[str]) -> list[ResultCsv]:
    """Return copies of validation tables restricted to primary reporting columns."""
    return [
        ResultCsv(
            path=table.path,
            points=table.points,
            label=table.label,
            rows=[
                {key: value for key, value in row.items() if key in columns or key in ID_COLUMNS}
                for row in table.rows
            ],
        )
        for table in csvs
    ]


def load_result_csvs(directory: Path, label_prefix: str) -> list[ResultCsv]:
    return [
        ResultCsv(
            path=path,
            points=parse_result_points(path),
            label=f"{label_prefix} {path.stem}",
            rows=read_rows(path),
        )
        for path in discover_result_csvs(directory)
    ]


def tool_sort_key(name: str) -> tuple[int, str]:
    if name.startswith("zsasa_cli_bitmask_"):
        precision = name.split("_")[3]
        return (TOOL_ORDER.index(f"zsasa_cli_bitmask_{precision}"), name)
    try:
        return (TOOL_ORDER.index(name), name)
    except ValueError:
        return (len(TOOL_ORDER), name)


def display_name(name: str) -> str:
    match = re.fullmatch(r"zsasa_cli_bitmask_(f32|f64)_(.+)", name)
    if match:
        precision, variant = match.groups()
        option = variant.replace("per_frame", "per-frame").replace("_corrected", " + corrected")
        return f"zsasa CLI bitmask {precision} ({option})"
    return DISPLAY_NAMES.get(name, name)


def tool_color(name: str) -> str:
    """Return the globally consistent color for a plotted tool/variant."""
    if name.startswith("zsasa_cli_bitmask_f64_"):
        return COLORS["zsasa_cli_bitmask_f64"]
    if name.startswith("zsasa_cli_bitmask_f32_"):
        return COLORS["zsasa_cli_bitmask_f32"]
    return COLORS.get(name, "#7f8c8d")


def slugify(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text).strip("_").lower()


def format_percentage(value: float) -> str:
    """Format a percentage compactly for an in-panel publication annotation."""
    if value == 0.0:
        return "0%"
    if abs(value) >= 0.001:
        return f"{value:.3g}%"
    exponent = math.floor(math.log10(abs(value)))
    coefficient = value / (10**exponent)
    superscript = str(exponent).translate(str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹"))
    return f"{coefficient:.3g} × 10{superscript}%"


def format_r2(value: float) -> str:
    """Format R² without rounding a near-perfect fit to exact agreement."""
    if value == 1.0:
        return "= 1.000000"
    if value > 0.999999:
        return "> 0.999999"
    return f"= {value:.6f}"


def numeric_value(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        result = float(text)
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def candidate_columns(rows: list[dict[str, str]], reference: str) -> list[str]:
    """Return numeric data columns other than IDs and the reference column."""
    if not rows:
        return []
    columns = rows[0].keys()
    candidates: list[str] = []
    for column in columns:
        if column in ID_COLUMNS or column == reference:
            continue
        if any(numeric_value(row.get(column)) is not None for row in rows):
            candidates.append(column)
    return sorted(candidates, key=tool_sort_key)


def paired_values(
    rows: list[dict[str, str]], reference: str, candidate: str
) -> tuple[list[float], list[float]]:
    reference_values: list[float] = []
    candidate_values: list[float] = []
    for row in rows:
        ref = numeric_value(row.get(reference))
        obs = numeric_value(row.get(candidate))
        if ref is None or obs is None:
            continue
        reference_values.append(ref)
        candidate_values.append(obs)
    return reference_values, candidate_values


def summarize_pair(rows: list[dict[str, str]], reference: str, candidate: str) -> PairSummary:
    reference_values, candidate_values = paired_values(rows, reference, candidate)
    if not reference_values:
        return PairSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0)

    rel_errors = [
        relative_error_percent(obs, ref)
        for ref, obs in zip(reference_values, candidate_values, strict=True)
    ]
    abs_deltas = [
        abs(obs - ref) for ref, obs in zip(reference_values, candidate_values, strict=True)
    ]
    return PairSummary(
        n=len(reference_values),
        r2=r2_score(reference_values, candidate_values),
        mean_error_percent=sum(rel_errors) / len(rel_errors),
        max_error_percent=max(rel_errors),
        mean_abs_delta=sum(abs_deltas) / len(abs_deltas),
        max_abs_delta=max(abs_deltas),
    )


def relative_errors(rows: list[dict[str, str]], reference: str, candidate: str) -> list[float]:
    reference_values, candidate_values = paired_values(rows, reference, candidate)
    errors = [
        relative_error_percent(obs, ref)
        for ref, obs in zip(reference_values, candidate_values, strict=True)
    ]
    return [value for value in errors if math.isfinite(value)]


def signed_relative_errors(
    rows: list[dict[str, str]], reference: str, candidate: str
) -> list[float]:
    reference_values, candidate_values = paired_values(rows, reference, candidate)
    errors = [
        100.0 * (obs - ref) / abs(ref)
        for ref, obs in zip(reference_values, candidate_values, strict=True)
        if ref != 0.0
    ]
    return [value for value in errors if math.isfinite(value)]


def abs_deltas(rows: list[dict[str, str]], left: str, right: str) -> list[float]:
    left_values, right_values = paired_values(rows, left, right)
    return [abs(right - left) for left, right in zip(left_values, right_values, strict=True)]


def setup_style() -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 9,
            "axes.titlesize": 10,
            "axes.labelsize": 9,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.fontsize": 8,
            "legend.frameon": False,
            "figure.dpi": 140,
            "savefig.dpi": 200,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )


def save_figure(fig: plt.Figure, out_dir: Path, name: str) -> list[Path]:
    written: list[Path] = []
    for ext in ("png", "svg", "pdf"):
        path = out_dir.joinpath(ext, f"{name}.{ext}")
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, bbox_inches="tight")
        written.append(path)
    plt.close(fig)
    return written


def add_panel_label(ax: plt.Axes, label: str) -> None:
    """Place a consistent publication-style label above a panel."""
    ax.text(
        -0.12,
        1.04,
        f"({label})",
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=11,
        fontweight="bold",
        clip_on=False,
    )


def subplot_shape(n_items: int) -> tuple[int, int]:
    n_cols = max(1, math.ceil(math.sqrt(n_items)))
    n_rows = max(1, math.ceil(n_items / n_cols))
    return n_rows, n_cols


def make_grid(
    items: Sequence[object],
    draw: Callable[[plt.Axes, object], None],
    *,
    title: str,
    out_dir: Path,
    name: str,
    cell_width: float = 4.5,
    cell_height: float = 4.2,
) -> list[Path]:
    if not items:
        return []
    n_rows, n_cols = subplot_shape(len(items))
    fig, axes = plt.subplots(
        n_rows,
        n_cols,
        figsize=(cell_width * n_cols, cell_height * n_rows),
        squeeze=False,
        layout="constrained",
    )
    fig.suptitle(title)
    flat_axes = list(axes.flat)
    for ax, item in zip(flat_axes, items, strict=False):
        draw(ax, item)
    for ax in flat_axes[len(items) :]:
        ax.set_visible(False)
    return save_figure(fig, out_dir, name)


def make_point_grid(
    specs: Sequence[ScatterSpec],
    draw: Callable[[plt.Axes, ScatterSpec], None],
    *,
    title: str,
    out_dir: Path,
    name: str,
    cell_width: float = 4.2,
    cell_height: float = 3.8,
) -> list[Path]:
    """Grid scatter specs as rows=point counts and columns=tool variants."""
    if not specs:
        return []
    points = sorted({spec.csv_data.points for spec in specs})
    candidates = sorted({spec.candidate for spec in specs}, key=tool_sort_key)
    spec_map = {(spec.csv_data.points, spec.candidate): spec for spec in specs}
    fig, axes = plt.subplots(
        len(points),
        len(candidates),
        figsize=(cell_width * len(candidates), cell_height * len(points)),
        squeeze=False,
        layout="constrained",
    )
    fig.suptitle(title)
    for row_idx, point in enumerate(points):
        for col_idx, candidate in enumerate(candidates):
            ax = axes[row_idx][col_idx]
            spec = spec_map.get((point, candidate))
            if spec is None:
                ax.set_visible(False)
                continue
            draw(ax, spec)
    return save_figure(fig, out_dir, name)


def draw_scatter(ax: plt.Axes, spec: ScatterSpec) -> None:
    reference_values, candidate_values = paired_values(
        spec.csv_data.rows, spec.reference, spec.candidate
    )
    if len(reference_values) < 1:
        ax.set_title(f"{display_name(spec.candidate)}\n{spec.csv_data.points}p: no data")
        return

    ref = np.array(reference_values, dtype=float)
    obs = np.array(candidate_values, dtype=float)
    ax.scatter(
        ref,
        obs,
        s=8,
        alpha=0.35,
        edgecolors="none",
        color=tool_color(spec.candidate),
        rasterized=True,
    )
    low = min(float(ref.min()), float(obs.min()))
    high = max(float(ref.max()), float(obs.max()))
    pad = (high - low) * 0.03 if high > low else 1.0
    low -= pad
    high += pad
    ax.plot([low, high], [low, high], color="black", linestyle="--", linewidth=1, alpha=0.6)
    ax.set_xlim(low, high)
    ax.set_ylim(low, high)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel(f"{display_name(spec.reference)} SASA")
    ax.set_ylabel(f"{display_name(spec.candidate)} SASA")
    ax.set_title(f"{display_name(spec.candidate)}\n{spec.csv_data.points} points")

    stats = summarize_pair(spec.csv_data.rows, spec.reference, spec.candidate)
    stats_text = "\n".join(
        [
            f"n={stats.n:,}",
            f"R²={stats.r2:.6f}",
            f"mean err={stats.mean_error_percent:.4g}%",
            f"max err={stats.max_error_percent:.4g}%",
        ]
    )
    ax.text(
        0.03,
        0.97,
        stats_text,
        transform=ax.transAxes,
        va="top",
        ha="left",
        fontsize=7,
        bbox={"boxstyle": "round", "facecolor": "white", "edgecolor": "0.75", "alpha": 0.85},
    )


def collect_scatter_specs(csvs: Iterable[ResultCsv], reference: str) -> list[ScatterSpec]:
    specs: list[ScatterSpec] = []
    for csv_data in csvs:
        for candidate in candidate_columns(csv_data.rows, reference):
            specs.append(ScatterSpec(csv_data=csv_data, reference=reference, candidate=candidate))
    return specs


def collect_summary_records(
    csvs: Iterable[ResultCsv], reference: str, group: str
) -> list[SummaryRecord]:
    records: list[SummaryRecord] = []
    for csv_data in csvs:
        for candidate in candidate_columns(csv_data.rows, reference):
            records.append(
                SummaryRecord(
                    group=group,
                    points=csv_data.points,
                    candidate=candidate,
                    summary=summarize_pair(csv_data.rows, reference, candidate),
                )
            )
    return records


def plot_metric_lines(
    records: list[SummaryRecord], out_dir: Path, prefix: str, title_prefix: str
) -> list[Path]:
    outputs: list[Path] = []
    metrics: list[tuple[str, str, Callable[[PairSummary], float]]] = [
        ("r2", "R²", lambda summary: summary.r2),
        (
            "mean_relative_error",
            "mean relative error (%)",
            lambda summary: summary.mean_error_percent,
        ),
        ("max_relative_error", "max relative error (%)", lambda summary: summary.max_error_percent),
        ("mean_abs_delta", "mean absolute SASA delta", lambda summary: summary.mean_abs_delta),
    ]
    candidates = sorted({record.candidate for record in records}, key=tool_sort_key)
    all_points = sorted({record.points for record in records})
    point_positions = {point: idx for idx, point in enumerate(all_points)}
    for metric_name, ylabel, getter in metrics:
        fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
        for candidate in candidates:
            xs: list[int] = []
            values: list[float] = []
            for record in sorted(
                (item for item in records if item.candidate == candidate),
                key=lambda item: item.points,
            ):
                value = getter(record.summary)
                if math.isfinite(value):
                    xs.append(point_positions[record.points])
                    values.append(value)
            if xs:
                ax.plot(
                    xs,
                    values,
                    marker="o",
                    linewidth=1.8,
                    label=display_name(candidate),
                    color=tool_color(candidate),
                )
        ax.set_title(f"{title_prefix}: {ylabel}")
        ax.set_xlabel("point count")
        ax.set_ylabel(ylabel)
        ax.set_xticks(range(len(all_points)), [str(point) for point in all_points])
        ax.legend(loc="best")
        outputs.extend(save_figure(fig, out_dir, f"{prefix}_{metric_name}"))
    return outputs


def plot_error_boxplots(
    csvs: list[ResultCsv], reference: str, out_dir: Path, prefix: str, title: str
) -> list[Path]:
    labels: list[str] = []
    data: list[list[float]] = []
    for csv_data in csvs:
        for candidate in candidate_columns(csv_data.rows, reference):
            errors = relative_errors(csv_data.rows, reference, candidate)
            if errors:
                labels.append(f"{display_name(candidate)}\n{csv_data.points}p")
                data.append(errors)
    if not data:
        return []
    fig, ax = plt.subplots(figsize=(max(10, len(labels) * 0.45), 5.5), layout="constrained")
    ax.boxplot(data, tick_labels=labels, showfliers=False)
    ax.set_title(title)
    ax.set_ylabel("absolute relative error (%)")
    ax.tick_params(axis="x", rotation=70)
    return save_figure(fig, out_dir, f"{prefix}_relative_error_boxplots")


def plot_static_error_vs_atoms(csvs: list[ResultCsv], out_dir: Path, prefix: str) -> list[Path]:
    specs = collect_scatter_specs(csvs, "freesasa")

    def draw(ax: plt.Axes, spec: ScatterSpec) -> None:
        xs: list[float] = []
        ys: list[float] = []
        for row in spec.csv_data.rows:
            atoms = numeric_value(row.get("n_atoms"))
            ref = numeric_value(row.get(spec.reference))
            obs = numeric_value(row.get(spec.candidate))
            if atoms is None or ref is None or obs is None:
                continue
            err = relative_error_percent(obs, ref)
            if math.isfinite(err):
                xs.append(atoms)
                ys.append(err)
        if not xs:
            ax.set_title(f"{display_name(spec.candidate)} {spec.csv_data.points}p: no data")
            return
        ax.scatter(xs, ys, s=7, alpha=0.35, color=tool_color(spec.candidate), edgecolors="none")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel("atoms")
        ax.set_ylabel("absolute relative error (%)")
        ax.set_title(f"{display_name(spec.candidate)}\n{spec.csv_data.points} points")

    return make_point_grid(
        specs,
        draw,
        title="Static SR validation: error vs structure size",
        out_dir=out_dir,
        name=f"{prefix}_error_vs_atoms_grid",
        cell_width=4.2,
        cell_height=3.6,
    )


def plot_static_standard_and_bitmask_comparison(
    csvs: list[ResultCsv], out_dir: Path, points: int = 1024
) -> list[Path]:
    table = next((csv_data for csv_data in csvs if csv_data.points == points), None)
    if table is None or not table.rows:
        return []

    candidates = ["zsasa_f64", "zsasa_bitmask_f32"]
    if any(candidate not in table.rows[0] for candidate in candidates):
        return []

    fig, axes = plt.subplots(1, 2, figsize=(9, 4.5), layout="constrained")
    panel_titles = ["zsasa f64", "zsasa bitmask f32"]
    for ax, candidate, panel_title, panel_letter in zip(
        axes, candidates, panel_titles, "ab", strict=True
    ):
        reference_values, candidate_values = paired_values(table.rows, "freesasa", candidate)
        ref = np.asarray(reference_values, dtype=float)
        obs = np.asarray(candidate_values, dtype=float)
        high = max(float(ref.max()), float(obs.max())) * 1.02
        ax.plot(
            [0.0, high],
            [0.0, high],
            color="0.2",
            linestyle="--",
            linewidth=1.3,
            alpha=0.8,
            zorder=1,
        )
        ax.scatter(
            ref,
            obs,
            s=9,
            alpha=0.5,
            edgecolors="none",
            color=STATIC_STORY_COLORS[candidate],
            rasterized=True,
            zorder=2,
        )
        ax.set_xlim(0.0, high)
        ax.set_ylim(0.0, high)
        ax.set_aspect("equal", adjustable="box")
        ax.set_xlabel("FreeSASA total SASA (Å²)", fontsize=10.5)
        ax.set_ylabel(f"{display_name(candidate)} total SASA (Å²)", fontsize=10.5)
        ax.set_title(f"{panel_title} ({points:,} points)", fontsize=11)
        ax.tick_params(axis="both", labelsize=9.5, width=1.0)
        ax.grid(linewidth=0.7, alpha=0.3)
        ax.spines["left"].set_linewidth(1.1)
        ax.spines["bottom"].set_linewidth(1.1)
        add_panel_label(ax, panel_letter)
        stats = summarize_pair(table.rows, "freesasa", candidate)
        ax.text(
            0.04,
            0.96,
            "\n".join(
                [
                    rf"$n$ = {stats.n:,}",
                    rf"$R^2$ {format_r2(stats.r2)}",
                    f"mean rel. diff. = {format_percentage(stats.mean_error_percent)}",
                    f"max rel. diff. = {format_percentage(stats.max_error_percent)}",
                ]
            ),
            transform=ax.transAxes,
            va="top",
            ha="left",
            fontsize=8.5,
            linespacing=1.25,
            bbox={
                "boxstyle": "round,pad=0.3",
                "facecolor": "white",
                "edgecolor": "0.55",
                "linewidth": 0.9,
                "alpha": 0.95,
            },
        )
    return save_figure(fig, out_dir, f"static_sr_standard_and_bitmask_vs_freesasa_{points}p")


def plot_static_bitmask_error_vs_points(
    csvs: list[ResultCsv], out_dir: Path, candidate: str = "zsasa_bitmask_f32"
) -> list[Path]:
    points: list[int] = []
    medians: list[float] = []
    lower_bounds: list[float] = []
    upper_bounds: list[float] = []
    for table in sorted(csvs, key=lambda csv_data: csv_data.points):
        errors = signed_relative_errors(table.rows, "freesasa", candidate)
        if not errors:
            continue
        points.append(table.points)
        medians.append(float(np.median(errors)))
        lower_bounds.append(float(np.percentile(errors, 5)))
        upper_bounds.append(float(np.percentile(errors, 95)))

    if not points:
        return []

    positions = list(range(len(points)))
    color = STATIC_STORY_COLORS.get(candidate, tool_color(candidate))
    fig, ax = plt.subplots(figsize=(7.2, 4.6), layout="constrained")
    ax.fill_between(
        positions,
        lower_bounds,
        upper_bounds,
        color=color,
        alpha=0.3,
        linewidth=0.8,
        label="5th–95th percentile",
    )
    ax.plot(
        positions,
        medians,
        color=color,
        marker="o",
        markersize=6,
        linewidth=2.2,
        label="Median",
    )
    ax.axhline(0.0, color="0.2", linestyle=":", linewidth=1.3, alpha=0.8)
    ax.set_xticks(positions, [str(point) for point in points])
    ax.set_xlabel("Sphere-point count", fontsize=10.5)
    ax.set_ylabel("Signed relative difference (%)", fontsize=10.5)
    ax.set_title("zsasa bitmask f32 vs FreeSASA", fontsize=11)
    ax.tick_params(axis="both", labelsize=9.5, width=1.0)
    ax.grid(linewidth=0.7, alpha=0.3)
    ax.spines["left"].set_linewidth(1.1)
    ax.spines["bottom"].set_linewidth(1.1)
    ax.legend(loc="lower right", fontsize=9, frameon=False)
    return save_figure(fig, out_dir, "static_sr_bitmask_f32_error_vs_points")


def plot_static_bitmask_correction_vs_points(csvs: list[ResultCsv], out_dir: Path) -> list[Path]:
    series = [
        ("zsasa_bitmask_f32", "Raw bitmask", "o", "-"),
        ("zsasa_bitmask_corrected_f32", "Corrected bitmask", "s", "--"),
    ]
    fig, ax = plt.subplots(figsize=(7.2, 4.6), layout="constrained")
    plotted = False
    for candidate, label, marker, linestyle in series:
        points: list[int] = []
        medians: list[float] = []
        lower_bounds: list[float] = []
        upper_bounds: list[float] = []
        for table in sorted(csvs, key=lambda csv_data: csv_data.points):
            errors = signed_relative_errors(table.rows, "freesasa", candidate)
            if not errors:
                continue
            points.append(table.points)
            medians.append(float(np.median(errors)))
            lower_bounds.append(float(np.percentile(errors, 5)))
            upper_bounds.append(float(np.percentile(errors, 95)))
        if not points:
            continue

        plotted = True
        positions = list(range(len(points)))
        color = STATIC_STORY_COLORS[candidate]
        ax.fill_between(
            positions,
            lower_bounds,
            upper_bounds,
            color=color,
            alpha=0.16,
            linewidth=0.8,
        )
        ax.plot(
            positions,
            medians,
            color=color,
            marker=marker,
            markersize=6,
            linestyle=linestyle,
            linewidth=2.2,
            label=label,
        )

    if not plotted:
        plt.close(fig)
        return []

    ax.axhline(0.0, color="0.2", linestyle=":", linewidth=1.3, alpha=0.8)
    ax.set_xticks(range(len(points)), [str(point) for point in points])
    ax.set_xlabel("Sphere-point count", fontsize=10.5)
    ax.set_ylabel("Signed relative difference (%)", fontsize=10.5)
    ax.set_title("Bitmask quantization correction vs FreeSASA", fontsize=11)
    ax.tick_params(axis="both", labelsize=9.5, width=1.0)
    ax.grid(linewidth=0.7, alpha=0.3)
    ax.spines["left"].set_linewidth(1.1)
    ax.spines["bottom"].set_linewidth(1.1)
    ax.legend(
        loc="lower right",
        title="Medians with 5th–95th percentile bands",
        fontsize=9,
        title_fontsize=8.5,
        frameon=False,
    )
    return save_figure(fig, out_dir, "static_sr_bitmask_correction_vs_points")


def plot_md_error_vs_frame(csvs: list[ResultCsv], out_dir: Path, prefix: str) -> list[Path]:
    specs = collect_scatter_specs(csvs, "mdtraj")

    def draw(ax: plt.Axes, spec: ScatterSpec) -> None:
        xs: list[float] = []
        ys: list[float] = []
        for row in spec.csv_data.rows:
            frame = numeric_value(row.get("frame"))
            ref = numeric_value(row.get(spec.reference))
            obs = numeric_value(row.get(spec.candidate))
            if frame is None or ref is None or obs is None:
                continue
            err = relative_error_percent(obs, ref)
            if math.isfinite(err):
                xs.append(frame)
                ys.append(err)
        if not xs:
            ax.set_title(f"{display_name(spec.candidate)} {spec.csv_data.points}p: no data")
            return
        ax.scatter(xs, ys, s=7, alpha=0.4, color=tool_color(spec.candidate), edgecolors="none")
        ax.set_xlabel("frame")
        ax.set_ylabel("absolute relative error (%)")
        ax.set_title(f"{display_name(spec.candidate)}\n{spec.csv_data.points} points")

    return make_point_grid(
        specs,
        draw,
        title="MD validation: error vs frame",
        out_dir=out_dir,
        name=f"{prefix}_error_vs_frame_grid",
        cell_width=4.2,
        cell_height=3.6,
    )


def plot_md_standard_convergence_vs_mdtraj(csvs: list[ResultCsv], out_dir: Path) -> list[Path]:
    """Show convergence between zsasa and MDTraj as points increase."""
    candidate = "zsasa_cli_f64"
    points: list[int] = []
    medians: list[float] = []
    lower_bounds: list[float] = []
    upper_bounds: list[float] = []
    for csv_data in sorted(csvs, key=lambda item: item.points):
        errors = signed_relative_errors(csv_data.rows, "mdtraj", candidate)
        if not errors:
            continue
        points.append(csv_data.points)
        medians.append(float(np.median(errors)))
        lower_bounds.append(float(np.percentile(errors, 5)))
        upper_bounds.append(float(np.percentile(errors, 95)))

    if not points:
        return []

    positions = list(range(len(points)))
    color = MD_STORY_COLORS[candidate]
    fig, ax = plt.subplots(figsize=(7.2, 4.6), layout="constrained")
    ax.fill_between(
        positions,
        lower_bounds,
        upper_bounds,
        color=color,
        alpha=0.18,
        linewidth=0.8,
        label="5th–95th percentile",
    )
    ax.plot(
        positions,
        medians,
        color=color,
        marker="o",
        markersize=6,
        linewidth=2.2,
        label="Median",
    )
    ax.axhline(0.0, color="0.2", linestyle=":", linewidth=1.3, alpha=0.8)
    ax.set_xticks(positions, [str(point) for point in points])
    ax.set_xlabel("Sphere-point count", fontsize=10.5)
    ax.set_ylabel("Signed relative difference (%)", fontsize=10.5)
    ax.set_title("zsasa f64 vs MDTraj", fontsize=11)
    ax.tick_params(axis="both", labelsize=9.5, width=1.0)
    ax.grid(linewidth=0.7, alpha=0.3)
    ax.spines["left"].set_linewidth(1.1)
    ax.spines["bottom"].set_linewidth(1.1)
    ax.legend(
        loc="best",
        fontsize=9,
        frameon=False,
    )
    return save_figure(fig, out_dir, "md_standard_f64_convergence_vs_mdtraj")


def plot_md_bitmask_correction_vs_standard(
    csvs: list[ResultCsv], out_dir: Path, frame_points: int = 1024
) -> list[Path]:
    """Compare raw and corrected f32 bitmask results with f32 zsasa."""
    reference = "zsasa_cli_f32"
    candidates = [
        (
            "zsasa_cli_bitmask_f32_single",
            "Raw bitmask f32",
            "o",
            "-",
            1.9,
        ),
        (
            "zsasa_cli_bitmask_f32_single_corrected",
            "Corrected bitmask f32",
            "s",
            "--",
            2.4,
        ),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.6), sharey=True, layout="constrained")
    plotted = False

    point_values = sorted({csv_data.points for csv_data in csvs})
    positions = list(range(len(point_values)))
    csv_by_points = {csv_data.points: csv_data for csv_data in csvs}
    for candidate, label, marker, linestyle, linewidth in candidates:
        medians: list[float] = []
        lower_bounds: list[float] = []
        upper_bounds: list[float] = []
        valid_positions: list[int] = []
        for position, point in enumerate(point_values):
            errors = signed_relative_errors(csv_by_points[point].rows, reference, candidate)
            if not errors:
                continue
            valid_positions.append(position)
            medians.append(float(np.median(errors)))
            lower_bounds.append(float(np.percentile(errors, 5)))
            upper_bounds.append(float(np.percentile(errors, 95)))
        if not valid_positions:
            continue
        plotted = True
        color = MD_STORY_COLORS[candidate]
        line_alpha = 1.0 if candidate.endswith("_corrected") else 0.78
        band_alpha = 0.15 if candidate.endswith("_corrected") else 0.1
        axes[0].fill_between(
            valid_positions,
            lower_bounds,
            upper_bounds,
            color=color,
            alpha=band_alpha,
            linewidth=0.7,
        )
        axes[0].plot(
            valid_positions,
            medians,
            color=color,
            marker=marker,
            markersize=5.5,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=line_alpha,
            label=label,
        )

        frame_csv = csv_by_points.get(frame_points)
        if frame_csv is None:
            continue
        frames: list[float] = []
        errors: list[float] = []
        for row in frame_csv.rows:
            frame = numeric_value(row.get("frame"))
            ref = numeric_value(row.get(reference))
            obs = numeric_value(row.get(candidate))
            if frame is None or ref is None or obs is None or ref == 0.0:
                continue
            frames.append(frame)
            errors.append(100.0 * (obs - ref) / abs(ref))
        if frames:
            axes[1].plot(
                frames,
                errors,
                color=color,
                linestyle=linestyle,
                linewidth=linewidth,
                alpha=line_alpha,
                label=label,
            )

    if not plotted:
        plt.close(fig)
        return []

    for ax in axes:
        ax.tick_params(axis="both", labelsize=9.2, width=1.0)
        ax.grid(linewidth=0.7, alpha=0.3)
        ax.spines["left"].set_linewidth(1.1)
        ax.spines["bottom"].set_linewidth(1.1)
    axes[0].axhline(0.0, color="0.2", linestyle=":", linewidth=1.3, alpha=0.8)
    axes[1].axhline(0.0, color="0.2", linestyle=":", linewidth=1.3, alpha=0.8)
    axes[0].set_xticks(positions, [str(point) for point in point_values])
    axes[0].set_xlabel("Sphere-point count", fontsize=10.5)
    axes[0].set_ylabel("Signed relative difference (%)", fontsize=10.5)
    axes[0].set_title("Difference from zsasa f32", fontsize=11)
    axes[1].set_xlabel("Frame", fontsize=10.5)
    axes[1].set_title(
        f"Frame-wise difference from zsasa f32 ({frame_points:,} points)",
        fontsize=11,
    )
    axes[0].legend(
        loc="best",
        title="Medians with 5th–95th percentile bands",
        fontsize=8.7,
        title_fontsize=8.2,
        frameon=False,
    )
    add_panel_label(axes[0], "a")
    add_panel_label(axes[1], "b")
    return save_figure(fig, out_dir, "md_bitmask_correction_vs_standard")


def plot_delta_pairs(
    csvs: list[ResultCsv],
    pair_specs: list[tuple[str, str, str]],
    out_dir: Path,
    prefix: str,
    title: str,
) -> list[Path]:
    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    plotted = False
    all_points = sorted({csv_data.points for csv_data in csvs})
    point_positions = {point: idx for idx, point in enumerate(all_points)}
    for left, right, label in pair_specs:
        xs: list[int] = []
        ys: list[float] = []
        for csv_data in csvs:
            if not csv_data.rows or left not in csv_data.rows[0] or right not in csv_data.rows[0]:
                continue
            deltas = abs_deltas(csv_data.rows, left, right)
            if deltas:
                xs.append(point_positions[csv_data.points])
                ys.append(sum(deltas) / len(deltas))
        if xs:
            plotted = True
            ax.plot(xs, ys, marker="o", linewidth=1.8, label=label, color=tool_color(right))
    if not plotted:
        plt.close(fig)
        return []
    ax.set_title(title)
    ax.set_xlabel("point count")
    ax.set_ylabel("mean absolute SASA delta")
    ax.set_xticks(range(len(all_points)), [str(point) for point in all_points])
    ax.legend(loc="best")
    return save_figure(fig, out_dir, f"{prefix}_variant_deltas")


def plot_frame_series(md_csvs: list[ResultCsv], out_dir: Path, prefix: str) -> list[Path]:
    outputs: list[Path] = []
    for csv_data in md_csvs:
        if not csv_data.rows or "frame" not in csv_data.rows[0]:
            continue
        fig, ax = plt.subplots(figsize=(11, 5), layout="constrained")
        x = [numeric_value(row.get("frame")) for row in csv_data.rows]
        for column in ["mdtraj", *candidate_columns(csv_data.rows, "mdtraj")]:
            values = [numeric_value(row.get(column)) for row in csv_data.rows]
            xs = [
                frame
                for frame, value in zip(x, values, strict=True)
                if frame is not None and value is not None
            ]
            ys = [
                value
                for frame, value in zip(x, values, strict=True)
                if frame is not None and value is not None
            ]
            if xs:
                ax.plot(xs, ys, linewidth=1.2, label=display_name(column), color=tool_color(column))
        ax.set_title(f"MD validation frame series ({csv_data.points} points)")
        ax.set_xlabel("frame")
        ax.set_ylabel("total SASA")
        ax.legend(loc="best", ncol=2)
        outputs.extend(save_figure(fig, out_dir, f"{prefix}_frame_series_{csv_data.points}p"))
    return outputs


def generate_static_validation(db_path: Path, out_dir: Path) -> list[Path]:
    outputs: list[Path] = []
    sr_csvs = load_validation_tables_from_db(
        db_path,
        benchmark_kind="validation",
        reference_tool_id="freesasa_batch",
        reference_column="freesasa",
        algorithm="sr",
    )

    if sr_csvs:
        outputs.extend(plot_static_standard_and_bitmask_comparison(sr_csvs, out_dir))
        outputs.extend(plot_static_bitmask_error_vs_points(sr_csvs, out_dir))
        outputs.extend(plot_static_bitmask_correction_vs_points(sr_csvs, out_dir))
        sr_specs = collect_scatter_specs(sr_csvs, "freesasa")
        outputs.extend(
            make_point_grid(
                sr_specs,
                draw_scatter,
                title="Static SR validation vs FreeSASA",
                out_dir=out_dir,
                name="static_sr_scatter_grid",
            )
        )
        for spec in sr_specs:
            fig, ax = plt.subplots(figsize=(6.5, 6), layout="constrained")
            draw_scatter(ax, spec)
            outputs.extend(
                save_figure(
                    fig,
                    out_dir,
                    f"static_sr/scatter/{spec.csv_data.points}p_{slugify(spec.candidate)}_vs_freesasa",
                )
            )
        records = collect_summary_records(sr_csvs, "freesasa", "static_sr")
        outputs.extend(plot_metric_lines(records, out_dir, "static_sr", "Static SR validation"))
        outputs.extend(
            plot_error_boxplots(
                sr_csvs,
                "freesasa",
                out_dir,
                "static_sr",
                "Static SR validation error distributions",
            )
        )
        outputs.extend(plot_static_error_vs_atoms(sr_csvs, out_dir, "static_sr"))
        outputs.extend(
            plot_delta_pairs(
                sr_csvs,
                [
                    ("zsasa_f64", "zsasa_bitmask_f64", "zsasa f64: standard vs bitmask"),
                    ("zsasa_f32", "zsasa_bitmask_f32", "zsasa f32: standard vs bitmask"),
                    ("zsasa_f64", "zsasa_filter_f64", "zsasa f64: standard vs filter"),
                    ("zsasa_f32", "zsasa_filter_f32", "zsasa f32: standard vs filter"),
                    ("zsasa_f64", "zsasa_f32", "zsasa standard: f64 vs f32"),
                    ("zsasa_bitmask_f64", "zsasa_bitmask_f32", "zsasa bitmask: f64 vs f32"),
                    ("freesasa", "rustsasa", "FreeSASA vs RustSASA"),
                    ("freesasa", "lahuta_bitmask", "FreeSASA vs Lahuta bitmask"),
                ],
                out_dir,
                "static_sr",
                "Static SR validation variant deltas",
            )
        )

    return outputs


def generate_md_validation(db_path: Path, out_dir: Path) -> list[Path]:
    outputs: list[Path] = []
    md_csvs = load_validation_tables_from_db(
        db_path,
        benchmark_kind="trajectory_validation",
        reference_tool_id="mdtraj",
        reference_column="mdtraj",
        algorithm="sr",
    )
    if not md_csvs:
        return outputs

    outputs.extend(plot_md_standard_convergence_vs_mdtraj(md_csvs, out_dir))
    outputs.extend(plot_md_bitmask_correction_vs_standard(md_csvs, out_dir))

    primary_columns = {
        "mdtraj",
        "zsasa_cli_f64",
        "zsasa_cli_f32",
        "zsasa_cli_bitmask_f64_single_corrected",
        "zsasa_cli_bitmask_f32_single_corrected",
        "zsasa_cli_filter_f64",
        "zsasa_cli_filter_f32",
        "zsasa_mdtraj",
        "zsasa_mdanalysis",
        "zsasa_mdtraj_filter",
        "zsasa_mdanalysis_filter",
    }
    primary_csvs = select_columns(md_csvs, primary_columns)

    specs = collect_scatter_specs(primary_csvs, "mdtraj")
    outputs.extend(
        make_point_grid(
            specs,
            draw_scatter,
            title="MD validation vs MDTraj",
            out_dir=out_dir,
            name="md_scatter_grid",
        )
    )
    for spec in specs:
        fig, ax = plt.subplots(figsize=(6.5, 6), layout="constrained")
        draw_scatter(ax, spec)
        outputs.extend(
            save_figure(
                fig,
                out_dir,
                f"md/scatter/{spec.csv_data.points}p_{slugify(spec.candidate)}_vs_mdtraj",
            )
        )
    records = collect_summary_records(md_csvs, "mdtraj", "md")
    outputs.extend(plot_metric_lines(records, out_dir, "md", "MD validation"))
    outputs.extend(
        plot_error_boxplots(
            primary_csvs, "mdtraj", out_dir, "md", "MD validation error distributions"
        )
    )
    outputs.extend(plot_md_error_vs_frame(primary_csvs, out_dir, "md"))
    outputs.extend(
        plot_delta_pairs(
            md_csvs,
            [
                (
                    "zsasa_cli_f64",
                    "zsasa_cli_bitmask_f64_single_corrected",
                    "zsasa CLI f64: standard vs corrected bitmask",
                ),
                (
                    "zsasa_cli_f32",
                    "zsasa_cli_bitmask_f32_single_corrected",
                    "zsasa CLI f32: standard vs corrected bitmask",
                ),
                ("zsasa_cli_f64", "zsasa_cli_filter_f64", "zsasa CLI f64: standard vs filter"),
                ("zsasa_cli_f32", "zsasa_cli_filter_f32", "zsasa CLI f32: standard vs filter"),
                ("zsasa_cli_f64", "zsasa_cli_f32", "zsasa CLI standard: f64 vs f32"),
                (
                    "zsasa_cli_bitmask_f64_single_corrected",
                    "zsasa_cli_bitmask_f32_single_corrected",
                    "zsasa CLI corrected bitmask: f64 vs f32",
                ),
                ("zsasa_mdtraj", "zsasa_cli_f64", "zsasa MDTraj-XTC vs CLI-XTC"),
                ("mdtraj", "zsasa_mdanalysis", "MDTraj vs zsasa MDAnalysis"),
                (
                    "zsasa_cli_bitmask_f64_single",
                    "zsasa_cli_bitmask_f64_single_corrected",
                    "bitmask f64 single: raw vs corrected",
                ),
                (
                    "zsasa_cli_bitmask_f32_single",
                    "zsasa_cli_bitmask_f32_single_corrected",
                    "bitmask f32 single: raw vs corrected",
                ),
                (
                    "zsasa_cli_bitmask_f64_cycle",
                    "zsasa_cli_bitmask_f64_cycle_corrected",
                    "bitmask f64 cycle: raw vs corrected",
                ),
                (
                    "zsasa_cli_bitmask_f32_cycle",
                    "zsasa_cli_bitmask_f32_cycle_corrected",
                    "bitmask f32 cycle: raw vs corrected",
                ),
            ],
            out_dir,
            "md",
            "MD validation variant deltas",
        )
    )
    outputs.extend(plot_frame_series(primary_csvs, out_dir, "md"))
    return outputs


def write_index(out_dir: Path, outputs: list[Path]) -> Path:
    index = out_dir.joinpath("index.md")
    png_outputs = sorted(path for path in outputs if path.suffix == ".png")
    lines = [
        "# Validation figures",
        "",
        f"Generated {len(png_outputs)} figures in PNG/SVG/PDF.",
        "",
    ]
    for path in png_outputs:
        rel = path.relative_to(out_dir)
        lines.append(f"- `{rel}`")
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return index


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--skip-static", action="store_true")
    parser.add_argument("--skip-md", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    setup_style()
    outputs: list[Path] = []
    if not args.skip_static:
        outputs.extend(generate_static_validation(args.db, args.out_dir))
    if not args.skip_md:
        outputs.extend(generate_md_validation(args.db, args.out_dir))
    index = write_index(args.out_dir, outputs)
    png_count = sum(1 for path in outputs if path.suffix == ".png")
    print(f"wrote {png_count} validation figure sets in PNG/SVG/PDF under {args.out_dir}")
    print(f"wrote {index}")


if __name__ == "__main__":
    main()
