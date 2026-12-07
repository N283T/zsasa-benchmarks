"""Command builders for native benchmark runners."""

from __future__ import annotations

import sys
from pathlib import Path

BITMASK_FILTER_MODE = "bitmask_filter"


def zsasa_bitmask_mode(mode: str) -> str | None:
    """Map a manifest mode to the value of `--bitmask=`; None for the modes without it.

    `bitmask` keeps its `--use-bitmask` spelling (the table mode in every zsasa
    release), so earlier manifests plan the same commands. `bitmask_filter` is
    the filter mode, which exists from zsasa 0.15.0 on.
    """
    return "filter" if mode == BITMASK_FILTER_MODE else None


def zsasa_bitmask_flags(*, bitmask: bool, bitmask_mode: str | None) -> list[str]:
    if bitmask_mode is not None:
        if bitmask:
            raise ValueError("pass bitmask (table mode) or bitmask_mode, not both")
        return [f"--bitmask={bitmask_mode}"]
    return ["--use-bitmask"] if bitmask else []


def zsasa_calc_command(
    *,
    binary: Path,
    input_path: Path,
    output_path: Path,
    algorithm: str,
    precision: str,
    n_points: int | None,
    threads: int,
    bitmask: bool,
    timing: bool = False,
    n_slices: int | None = None,
    bitmask_mode: str | None = None,
) -> list[str]:
    cmd = [
        str(binary),
        "calc",
        f"--algorithm={algorithm}",
        f"--threads={threads}",
        f"--precision={precision}",
    ]
    if n_points is not None:
        cmd.append(f"--n-points={n_points}")
    if n_slices is not None:
        cmd.append(f"--n-slices={n_slices}")
    cmd.extend(zsasa_bitmask_flags(bitmask=bitmask, bitmask_mode=bitmask_mode))
    if timing:
        cmd.append("--timing")
    cmd.extend([str(input_path), str(output_path)])
    return cmd


DISK_IO_POLICIES = frozenset({"default", "standard", "important", "passive", "utility", "throttle"})


def with_disk_io_policy(cmd: list[str], policy: str | None) -> list[str]:
    """Run a command under macOS `taskpolicy -d <policy>`; None leaves it unchanged.

    `passive` keeps the tool's disk I/O priority but stops it from throttling
    lower-priority I/O, which on this machine is the on-access file scanner
    that every first `open()` of an input waits for.
    """
    if policy is None:
        return cmd
    if policy not in DISK_IO_POLICIES:
        raise ValueError(f"unsupported disk I/O policy: {policy}")
    return ["taskpolicy", "-d", policy, *cmd]


def batch_command(
    *,
    binary: Path,
    input_dir: Path,
    output_jsonl: Path,
    precision: str,
    n_points: int,
    threads: int,
    bitmask: bool,
    bitmask_correction: bool = False,
    classifier: str | None = None,
    jsonl_decimals: int | None = None,
    af_model_fast: bool = False,
    input_io: str | None = None,
    timing: bool = False,
    profile_stages: bool = False,
    bitmask_mode: str | None = None,
) -> list[str]:
    cmd = [
        str(binary),
        "batch",
        str(input_dir),
        "--format=jsonl",
        "-o",
        str(output_jsonl),
        f"--threads={threads}",
        f"--precision={precision}",
        f"--n-points={n_points}",
    ]
    if classifier is not None:
        cmd.append(f"--classifier={classifier}")
    if jsonl_decimals is not None:
        cmd.append(f"--jsonl-decimals={jsonl_decimals}")
    if af_model_fast:
        cmd.append("--af-model-fast")
    if input_io is not None:
        cmd.append(f"--input-io={input_io}")
    if timing or profile_stages:
        cmd.append("--timing")
    if profile_stages:
        cmd.append("--profile-stages")
    cmd.extend(zsasa_bitmask_flags(bitmask=bitmask, bitmask_mode=bitmask_mode))
    if bitmask_correction:
        cmd.append("--bitmask-correction")
    return cmd


def freesasa_batch_command(
    *,
    binary: Path,
    input_dir: Path,
    output_dir: Path,
    n_points: int,
    threads: int,
    lee_richards: bool = False,
) -> list[str]:
    cmd = [
        str(binary),
        str(input_dir),
        str(output_dir),
        f"--n-threads={threads}",
        f"--n-points={n_points}",
    ]
    if lee_richards:
        # The wrapper reads --n-points as the slice count for Lee-Richards.
        cmd.append("--algorithm=lr")
    return cmd


def freesasa_single_command(
    *,
    binary: Path,
    input_path: Path,
    n_points: int,
    threads: int,
    timing: bool = False,
) -> list[str]:
    cmd = [
        str(binary),
        "--shrake-rupley",
        f"--resolution={n_points}",
        f"--n-threads={threads}",
    ]
    input_name = input_path.name.lower()
    if input_name.endswith((".cif", ".mmcif", ".cif.gz", ".mmcif.gz")):
        cmd.append("--cif")
    if timing:
        cmd.append("--timing")
    cmd.append(str(input_path))
    return cmd


def rustsasa_single_command(
    *,
    binary: Path,
    input_path: Path,
    output_path: Path,
    n_points: int,
    threads: int,
    timing: bool = False,
) -> list[str]:
    cmd = [
        str(binary),
        str(input_path),
        str(output_path),
        "-n",
        str(n_points),
        "-f",
        "json",
        "-t",
        str(threads),
        "-o",
        "protein",
        "--allow-vdw-fallback",
    ]
    if timing:
        cmd.append("--timing")
    return cmd


def pdbtools_single_command(
    *,
    binary: Path,
    input_path: Path,
    output_path: Path,
    n_points: int,
    threads: int,
    timing: bool = False,
    timing_repeats: int = 3,
) -> list[str]:
    cmd = [
        str(binary),
        "--threads",
        str(threads),
        "--project=scripts/julia/pdbtools_sasa",
        "scripts/benchlib/pdbtools_sasa.jl",
        "--input",
        str(input_path),
        "--output",
        str(output_path),
        "--n-dots",
        str(n_points),
        "--timing-repeats",
        str(timing_repeats),
    ]
    if timing:
        cmd.append("--timing")
    return cmd


def lahuta_batch_command(
    *,
    binary: Path,
    input_dir: Path,
    output_dir: Path,
    n_points: int,
    threads: int,
    bitmask: bool,
) -> list[str]:
    cmd = [
        str(binary),
        "sasa-sr",
        "-d",
        str(input_dir),
        "--is_af2_model",
        "--points",
        str(n_points),
        "-t",
        str(threads),
        "--output",
        str(output_dir),
        "--progress",
        "0",
    ]
    if bitmask:
        cmd.append("--use-bitmask")
    return cmd


def mdtraj_runner_command(
    *,
    tool: str,
    xtc: Path,
    pdb: Path,
    n_points: int,
    stride: int,
    python: Path | str | None = None,
    output: Path | None = None,
    threads: int | None = None,
    precision: str | None = None,
    classifier: str | None = None,
    include_hydrogens: bool | None = None,
    zsasa_binary: Path | None = None,
    bitmask_lut_mode: str | None = None,
    bitmask_correction: bool = False,
    mdtraj_per_frame: bool = False,
) -> list[str]:
    cmd = [
        str(python or sys.executable),
        "-m",
        "scripts.benchlib.trajectory_tools",
        "--tool",
        tool,
        "--xtc",
        str(xtc),
        "--pdb",
        str(pdb),
        "--n-points",
        str(n_points),
        "--stride",
        str(stride),
    ]
    if threads is not None:
        cmd.extend(["--threads", str(threads)])
    if precision is not None:
        cmd.extend(["--precision", precision])
    if classifier is not None:
        cmd.extend(["--classifier", classifier])
    if include_hydrogens is not None:
        cmd.append("--include-hydrogens" if include_hydrogens else "--no-hydrogens")
    if zsasa_binary is not None:
        cmd.extend(["--zsasa-binary", str(zsasa_binary)])
    if bitmask_lut_mode is not None:
        cmd.extend(["--bitmask-lut-mode", bitmask_lut_mode])
    if bitmask_correction:
        cmd.append("--bitmask-correction")
    if mdtraj_per_frame:
        cmd.append("--mdtraj-per-frame")
    if output is not None:
        cmd.extend(["--output", str(output)])
    return cmd
