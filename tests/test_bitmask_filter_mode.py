"""The zsasa bitmask filter mode (`--bitmask=filter`) in the runners and the importer."""

from __future__ import annotations

from pathlib import Path

import pytest
from scripts.benchlib.commands import (
    BITMASK_FILTER_MODE,
    batch_command,
    zsasa_bitmask_flags,
    zsasa_bitmask_mode,
    zsasa_calc_command,
)
from scripts.benchlib.trajectory_tools import SUPPORTED_TOOLS, build_zsasa_traj_command
from scripts.import_full_rerun import (
    parse_batch_record_name,
    parse_single_tool_label,
    parse_trajectory_record_name,
    parse_trajectory_validation_parts,
    parse_validation_zsasa_name,
    trajectory_tool_mode,
)
from scripts.run_single_file import parse_tool_plan


def test_manifest_modes_map_to_flags() -> None:
    assert zsasa_bitmask_mode("standard") is None
    assert zsasa_bitmask_mode("bitmask") is None
    assert zsasa_bitmask_mode(BITMASK_FILTER_MODE) == "filter"
    assert zsasa_bitmask_flags(bitmask=False, bitmask_mode=None) == []
    # The table mode keeps the spelling every zsasa release accepts.
    assert zsasa_bitmask_flags(bitmask=True, bitmask_mode=None) == ["--use-bitmask"]
    assert zsasa_bitmask_flags(bitmask=False, bitmask_mode="filter") == ["--bitmask=filter"]
    with pytest.raises(ValueError):
        zsasa_bitmask_flags(bitmask=True, bitmask_mode="filter")


def test_batch_and_calc_commands_take_the_filter_mode() -> None:
    batch = batch_command(
        binary=Path("zsasa-0.15.0"),
        input_dir=Path("in"),
        output_jsonl=Path("out.jsonl"),
        precision="f32",
        n_points=128,
        threads=10,
        bitmask=False,
        bitmask_mode="filter",
    )
    assert "--bitmask=filter" in batch
    assert "--use-bitmask" not in batch

    table = batch_command(
        binary=Path("zsasa-0.15.0"),
        input_dir=Path("in"),
        output_jsonl=Path("out.jsonl"),
        precision="f32",
        n_points=128,
        threads=10,
        bitmask=True,
    )
    assert "--use-bitmask" in table
    assert not any(arg.startswith("--bitmask=") for arg in table)

    calc = zsasa_calc_command(
        binary=Path("zsasa-0.15.0"),
        input_path=Path("in.pdb"),
        output_path=Path("out.json"),
        algorithm="sr",
        precision="f64",
        n_points=100,
        threads=1,
        bitmask=False,
        bitmask_mode="filter",
    )
    # Options come before the positional input and output paths.
    assert calc.index("--bitmask=filter") < calc.index("in.pdb")


def test_single_file_tool_labels() -> None:
    plain = parse_tool_plan("zsasa_0_15_0_f64")
    assert (plain.bitmask, plain.bitmask_mode) == (False, None)
    table = parse_tool_plan("zsasa_0_15_0_f32_bitmask")
    assert (table.tool_id, table.precision, table.bitmask, table.bitmask_mode) == (
        "zsasa_0_15_0",
        "f32",
        True,
        None,
    )
    filt = parse_tool_plan("zsasa_0_15_0_f32_bitmask_filter")
    assert (filt.tool_id, filt.precision, filt.bitmask, filt.bitmask_mode) == (
        "zsasa_0_15_0",
        "f32",
        False,
        "filter",
    )
    assert parse_tool_plan("zsasa_f64_bitmask").bitmask is True
    with pytest.raises(ValueError):
        parse_tool_plan("zsasa_f16")

    assert parse_single_tool_label("zsasa_0_15_0_f32_bitmask_filter")["mode"] == "bitmask_filter"
    assert parse_single_tool_label("zsasa_0_15_0_f32_bitmask")["mode"] == "bitmask"
    assert parse_single_tool_label("zsasa_0_15_0_f32")["mode"] == "standard"


def test_trajectory_command_and_labels() -> None:
    assert {"zig_filter", "zsasa_mdtraj_filter", "zsasa_mdanalysis_filter"} <= SUPPORTED_TOOLS
    common = {
        "binary": Path("zsasa-0.15.0"),
        "xtc": Path("t.xtc"),
        "pdb": Path("t.pdb"),
        "output_csv": Path("out.csv"),
        "n_points": 128,
        "stride": 1,
        "threads": 10,
        "precision": "f32",
        "include_hydrogens": True,
        "classifier": "naccess",
    }
    cmd = build_zsasa_traj_command(use_bitmask=False, bitmask_mode="filter", **common)
    assert "--bitmask=filter" in cmd
    assert "--use-bitmask" not in cmd
    assert cmd[-3:] == ["-o", "out.csv", "-q"]
    with pytest.raises(ValueError):
        build_zsasa_traj_command(use_bitmask=True, bitmask_mode="filter", **common)

    assert trajectory_tool_mode("zig") == "standard"
    assert trajectory_tool_mode("zig_bitmask") == "bitmask"
    assert trajectory_tool_mode("zig_filter") == "bitmask_filter"
    assert trajectory_tool_mode("zsasa_mdanalysis_filter") == "bitmask_filter"

    cli = parse_trajectory_record_name("6sup_A_analysis_zig_filter_f32_20t_128p")
    assert (cli["tool_id"], cli["mode"], cli["precision"], cli["threads"]) == (
        "zig_filter",
        "bitmask_filter",
        "f32",
        20,
    )
    wrapper = parse_trajectory_record_name("5wvo_C_analysis_zsasa_mdtraj_filter_10t_128p")
    assert (wrapper["tool_id"], wrapper["mode"], wrapper["threads"]) == (
        "zsasa_mdtraj_filter",
        "bitmask_filter",
        10,
    )
    assert (
        parse_trajectory_record_name("5wvo_C_analysis_zsasa_mdtraj_bitmask_10t_128p")["mode"]
        == "bitmask"
    )

    parts = parse_trajectory_validation_parts(("zig_filter", "f64", "128p", "results.json"))
    assert (parts["tool_id"], parts["mode"], parts["n_points"]) == (
        "zig_filter",
        "bitmask_filter",
        128,
    )
    wrapper_parts = parse_trajectory_validation_parts(
        ("zsasa_mdanalysis_filter", "256p", "results.json")
    )
    assert (wrapper_parts["mode"], wrapper_parts["threads"]) == ("bitmask_filter", 10)


def test_batch_and_validation_names() -> None:
    parsed = parse_batch_record_name("zsasa_0_15_0_batch_f32_bitmask_filter_10t_128p")
    assert (parsed["tool_id"], parsed["mode"], parsed["threads"]) == (
        "zsasa_0_15_0",
        "bitmask_filter",
        10,
    )
    assert "variant" not in parsed
    variant = parse_batch_record_name("zsasa_0_15_0_af_fast_read_batch_f32_bitmask_filter_20t_128p")
    assert (variant["variant"], variant["mode"]) == ("af_fast_read", "bitmask_filter")
    assert parse_batch_record_name("zsasa_0_15_0_batch_f32_bitmask_10t_128p")["mode"] == "bitmask"

    filt = parse_validation_zsasa_name("sr_f32_bitmask_filter_128.jsonl")
    assert (filt["mode"], filt["variant"], filt["n_points"]) == ("bitmask_filter", None, 128)
    corrected = parse_validation_zsasa_name("sr_f64_bitmask_corrected_256.jsonl")
    assert (corrected["mode"], corrected["variant"]) == ("bitmask", "corrected")
    assert parse_validation_zsasa_name("sr_f64_bitmask_64.jsonl")["mode"] == "bitmask"
