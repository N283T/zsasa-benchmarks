# zsasa-benchmarks

Release-fixed benchmark and validation harness for the `zsasa` manuscript.

Archive DOI: [10.5281/zenodo.24976548](https://doi.org/10.5281/zenodo.24976548) (`zsasa` v0.15.0; the v0.12.1 archive is [10.5281/zenodo.23898582](https://doi.org/10.5281/zenodo.23898582) (revision 3), the v0.9.0 archive is [10.5281/zenodo.23306698](https://doi.org/10.5281/zenodo.23306698) (revision 2) and the `zsasa` v0.6.0 archive is [10.5281/zenodo.20577561](https://doi.org/10.5281/zenodo.20577561))

This repository is a clean benchmark workspace for the `zsasa` manuscript. It intentionally keeps generated result files out of git and reruns benchmark evidence from pinned tool versions instead of mixing previous comparator outputs with refreshed `zsasa` runs.

## Benchmark policy

- Build all benchmark tools from pinned versions before collecting manuscript evidence.
- Treat FreeSASA comparator values as `freesasa_batch` wrapper outputs, because upstream FreeSASA has no native directory batch mode.
- Include PDBTools.jl only for single-file PDB/mmCIF SASA comparisons through the repository Julia wrapper; do not treat it as a native batch CLI.
- Capture RustSASA protein-level outputs as JSON. Do not use protein-level PDB B-factors for totals, because the PDB B-factor field cannot represent large total SASA values reliably.
- Keep the compatibility `zsasa` tool pinned to `v0.6.0` as the last completed baseline, and use `zsasa_0_15_0` for the current benchmarks (`zsasa_0_12_1` for the submitted manuscript, `zsasa_0_9_0` for the earlier refresh). The incomplete 0.7.0 benchmark attempt is retained only as superseded historical data in the database.
- Keep generated results out of git; archive final outputs separately after review.
- Store generated evidence in DuckDB when result import/export is needed.

The tables and figures under `results/` report the `zsasa` 0.15.0 rerun, which
measured `zsasa` only (with the bitmask filter mode as a third series) and kept
the comparator rows of earlier sessions; see
[`docs/v0.15.0-rerun.md`](docs/v0.15.0-rerun.md). The 0.12.1 rerun of the
submitted manuscript is recorded in [`docs/v0.12.1-rerun.md`](docs/v0.12.1-rerun.md). The earlier 0.9.0
refresh scope, scaling findings, and deliberately unadopted plans are in
[`docs/v0.9.0-refresh-summary.md`](docs/v0.9.0-refresh-summary.md).

## Benchmark system

The benchmark results were collected on this local machine:

- Model: MacBook Pro (`Mac16,1`)
- Chip: Apple M4
- CPU cores: 10 total (4 performance, 6 efficiency)
- Memory: 32 GB
- Operating system: macOS 26.2 (`25C56`)

Tool and dependency versions are pinned by the Nix development shell, project lock files,
and `config/tool-versions.toml`.

## Hyperfine timing conditions

Wall-clock benchmark timings are collected with `hyperfine` 1.20.0, as pinned in
`config/tool-versions.toml`. Native runners build commands through
`scripts/benchlib/hyperfine.py`, which uses:

```text
hyperfine --warmup <warmup> --runs <runs> --export-json <path> --command-name <name> [--prepare sync] <command>
```

Current full-rerun manifests use these timing settings:

| Benchmark suite | Manifest | Hyperfine settings | Benchmark settings |
| --- | --- | --- | --- |
| E. coli batch throughput | `manifests/batch-ecoli.toml` | 3 warmups, 3 measured runs, `--prepare sync` | 128 points; threads 1, 4, 8, and 10; `f64` and `f32` `zsasa` variants |
| Human batch throughput | `manifests/batch-human.toml` | 3 warmups, 3 measured runs, `--prepare sync` | 128 points; 10 threads; `f64` and `f32` `zsasa` variants |
| Single-file wall-clock throughput | `manifests/single-file-sample.toml` | 1 warmup, 3 measured runs, `--prepare sync` | 100 points; threads 1, 4, 8, and 10; Lahuta excluded |
| Trajectory throughput and worker scaling | `manifests/trajectory-128.toml` | 1 warmup, 3 measured runs, `--prepare sync` | 128 points; stride 1; native zsasa at 10, 20, and 40 threads; wrappers and comparators at 10 threads; `naccess` classifier; explicit hydrogens included |

Validation runs are not Hyperfine timing runs; they record output agreement for the
configured validation datasets. The single-file `timing` phase records tool component
timings directly, while the single-file `wall` phase is the Hyperfine-measured phase.

## Quick start

```bash
nix develop
python scripts/check_scaffold.py
python scripts/check_tools.py --profile minimal
python scripts/check_tools.py --profile single_file
python scripts/check_tools.py --profile single_file_pdbtools
uv run python scripts/check_tools.py --profile full
python scripts/run_validation.py --manifest manifests/validation-ecoli-smoke.toml --datasets config/datasets.toml.example --run-id smoke --dry-run
python scripts/run_validation.py --manifest manifests/validation-ecoli.toml --datasets config/datasets.toml.example --run-id v0_9_0_validation --dry-run
python scripts/run_batch.py --manifest manifests/batch-ecoli.toml --datasets config/datasets.toml.example --run-id v0_6_0_full --dry-run
python scripts/prepare_single_file_structures.py --manifest manifests/single-file-sample.toml --datasets config/datasets.toml.example --dry-run
python scripts/run_single_file.py --manifest manifests/single-file-sample.toml --datasets config/datasets.toml.example --run-id v0_6_0_full --dry-run
uv run python scripts/run_trajectory_validation.py --manifest manifests/validation-md-5wvo.toml --datasets config/datasets.toml.example --run-id v0_9_0_validation --dry-run
uv run python scripts/run_trajectory.py --manifest manifests/trajectory-128.toml --datasets config/datasets.toml.example --run-id v0_9_0_md_128 --dry-run
```

Version-refresh preparation dry-runs:

```bash
uv run python scripts/check_tools.py --profile version_refresh_batch --dry-run
uv run python scripts/check_tools.py --profile version_refresh_single --dry-run
uv run python scripts/run_batch.py --manifest manifests/batch-swissprot-version-refresh.toml --datasets config/datasets.toml.example --run-id version_refresh_20260629 --dry-run
uv run python scripts/run_single_file.py --manifest manifests/single-file-mmcif-sample.toml --datasets config/datasets.toml.example --run-id version_refresh_20260629 --dry-run
```

The native Phase 1 runner examples above are dry-runs. They print the commands and `results/full_rerun/<run_id>/...` layout without running benchmarks; do not remove `--dry-run` until a real rerun is explicitly approved. Trajectory runners now route execution through `scripts.benchlib.trajectory_tools`, including explicit hydrogens and the `naccess` trajectory classifier for `zsasa traj` CLI commands.

The `nix develop` shell provides the pinned `zsasa` CLI from `github:N283T/zsasa/v0.6.0` and exports `ZSASA_CLI` to that Nix-store binary so uv-installed Python console scripts cannot shadow the CLI benchmark target. The same shell also builds and exposes the pinned native comparator CLIs (`freesasa`, `freesasa_batch`, `rust-sasa`, and `lahuta`) from `flake.nix`; `config/tool-versions.toml` intentionally resolves those tools from `PATH` instead of the ignored `external/bin` tree. Python trajectory backends and the `zsasa` Python package are pinned in `pyproject.toml`/`uv.lock`; do not import `zsasa` from a local source checkout for manuscript reruns.

PDBTools.jl is available as the `pdbtools_jl` single-file comparator. The harness invokes `julia --threads <N> --project=scripts/julia/pdbtools_sasa scripts/benchlib/pdbtools_sasa.jl` for PDB and mmCIF inputs. For fair reporting, use Hyperfine `wall` results for full wrapper invocation cost and the Julia wrapper `timing` phase for warmed in-process parse/SASA medians. The Julia dependencies are locked in `scripts/julia/pdbtools_sasa/Manifest.toml`; before a real run in a fresh environment, instantiate/precompile them once with `nix develop -c julia --project=scripts/julia/pdbtools_sasa -e 'using Pkg; Pkg.instantiate(); Pkg.precompile()'`.

Version-refresh manifests can compare multiple `zsasa` releases in the same harness. `config/tool-versions.toml` includes versioned tool IDs such as `zsasa_0_6_0` and `zsasa_0_9_0`; their command names are kept separate from the compatibility `ZSASA_CLI` alias so dry-runs, outputs, and DB imports preserve release identity. The Nix development shell exposes the current release as `zsasa-0.9.0`.

The E. coli and Human PDB 0.9.0 refresh manifests rerun f32/f64
standard/bitmask at 10, 20, and 40 threads. Historical comparator and lower-thread
results remain associated with the completed 0.6.0 suite.

Batch `zsasa` commands generated by `scripts/run_batch.py` default to `--classifier=protor` for protein-only benchmark runs. Manifests may override this with `[full_rerun] classifier = "<name>"`. They may also set `[full_rerun] jsonl_decimals = <N>` to pass `--jsonl-decimals=N` when comparing rounded JSONL output behavior; leave it unset when measuring the default writer.

For `zsasa` 0.9.0 AlphaFold mmCIF batch runs, manifests may set `af_model_fast = true` and `input_io = "auto"`, `"mmap"`, or `"read"`. Diagnostic runs may additionally set `timing = true` and `profile_stages = true`; stage profiling is intended for diagnostics rather than primary Hyperfine comparisons.

`input_io` has no effect with `zsasa` 0.9.0 to 0.10.1, which ignore `--input-io` outside a workflow ([N283T/zsasa#478](https://github.com/N283T/zsasa/issues/478)); the `*_read` and `*_mmap` variants recorded with those versions are repeats of each parser's default. The Human mmCIF matrix was measured again with `zsasa` 0.11.0 (`manifests/batch-human-cif-zsasa-0.11.toml`), and the tables and figures report that run. `[full_rerun] disk_io_policy = "passive"` runs every command of a manifest under macOS `taskpolicy -d passive`; see [docs/benchmark-policy.md](docs/benchmark-policy.md).

Batch jobs may override those options and define a lowercase `variant` name. Variant names are included in command names, output directories, and the DuckDB `benchmark_runs.variant` column. The Human CIF manifests use this to compare the generic and AF-fast parser paths with read and mmap input at 10, 20, and 40 threads, plus Lahuta at 10 threads. They use one warmup, three measured runs, and three-decimal JSONL output.

The planned E. coli AFDB mmCIF matrix is not adopted. Human mmCIF already covers
parser/I/O/worker scaling, while E. coli PDB covers the smaller batch workload;
`manifests/batch-ecoli-cif-zsasa-0.9.toml` is retained only as a documented
unexecuted plan.

Local dataset paths are centralized in `config/datasets.local.toml` (ignored). Copy `config/datasets.toml.example` and adjust paths before real runs.

Single-file subset source files are tracked under
`datasets/single-file-large-structure-sources/`; prepared benchmark PDB inputs
are regenerated under ignored `datasets/single-file-large-structure/pdb/` and
registered as `single_file_large_structure_subset` in the dataset catalog.
Rebuild them with `scripts/prepare_single_file_structures.py`. The preparation step copies
already-clean AFDB PDB inputs where appropriate and converts NVDA `.cif.zst`
plus PDB mmCIF `.cif.gz` structures to protein-only cleaned PDB files. Ligands,
waters, hydrogens, alternative conformations, and non-L-peptide chains are
excluded from these benchmark inputs so comparator behavior remains aligned.
Run them with `scripts/run_single_file.py`, which records both hyperfine wall-clock
commands and tool `--timing` component commands for parse/SASA timing. The current
PDB manifest reruns the four zsasa 0.9.0 precision/mode variants with PDBTools.jl
at 1, 4, 8, and 10 threads; historical FreeSASA and RustSASA PDB results remain
associated with the 0.6.0 suite. The same
runner also supports `manifests/single-file-mmcif-sample.toml`, which mirrors all
eight PDB subset structures and the PDB tool/thread matrix using uncompressed
mmCIF. Materialize those ignored inputs with `uv run python
scripts/prepare_single_file_mmcif_structures.py --datasets
config/datasets.local.toml --execute`. The mmCIF matrix compares zsasa 0.9.0,
FreeSASA, RustSASA, and PDBTools.jl; Lahuta remains excluded because its file mode
requires AlphaFold-style model metadata and skips general PDB-derived assemblies.
The preparation step writes 5vyc and 9fqr as protein-only mmCIF so their zsasa
atom workloads match the cleaned PDB inputs; the other six inputs remain native.
It preserves source mmCIF metadata while filtering `_atom_site`, and removes
stale assembly-generation metadata that the pinned FreeSASA parser cannot read.
FreeSASA remains excluded for the two NVDA inputs because it aborts without
producing atomic radii. Interrupted wall-clock runs resume from existing
hyperfine JSON results unless `--replace` is supplied.

## Remaining benchmark rerun

After validation, run the remaining benchmark suites (E. coli batch, human batch, trajectory throughput, and single-file) with:

```bash
uv run python scripts/run_remaining_benchmarks.py --run-id nix_full_20260524 --execute
```

The script auto-enters `nix develop`, prepares the single-file inputs, and then invokes the existing native runners. Omit `--execute` to dry-run the full command plan first. Add `--import-db --validation-run-id nix_validation_20260524` to import a split validation/benchmark rerun into DuckDB after the remaining benchmarks finish.

## Selective reruns

Native runners accept command-record glob filters for targeted reruns:

```bash
python scripts/run_validation.py --manifest manifests/validation-ecoli.toml --datasets config/datasets.local.toml --run-id v0_6_0_full --only 'rustsasa_*' --replace --execute
python scripts/run_batch.py --manifest manifests/batch-ecoli.toml --datasets config/datasets.local.toml --run-id v0_6_0_full --only 'zsasa_batch_*_10t_*' --dry-run
python scripts/run_single_file.py --manifest manifests/single-file-sample.toml --datasets config/datasets.local.toml --run-id v0_6_0_full --only 'single_wall_zsasa_f64_*_10t_100p' --dry-run
uv run python scripts/run_trajectory_validation.py --manifest manifests/validation-md-5wvo.toml --datasets config/datasets.local.toml --run-id v0_9_0_validation --only 'zig_bitmask_*_1024p' --dry-run
```

Use `--only` and `--exclude` repeatedly to combine conditions. Use `--replace` only when
you want the selected outputs removed before execution; dry-runs print the paths that would
be removed without deleting anything.

## Repository layout

```text
config/      pinned tool/version policy
manifests/   dataset and rerun manifests; no raw data
schemas/     DuckDB schema for benchmark evidence
scripts/     benchmark orchestration, DB import/export, validation checks, and scaffold checks
docs/        benchmark policy and rerun plans
workflows/   workflow files and run records of the AFDB dimer delta-SASA runs (not benchmarks)
results/     ignored generated benchmark outputs and local DuckDB files
archives/    ignored final archive staging area
```

## DuckDB workflow

Initialize a local ignored database for newly generated benchmark evidence:

```bash
uv run python scripts/init_db.py \
  --datasets config/datasets.toml.example \
  --manifest manifests/validation-ecoli.toml \
  --manifest manifests/batch-ecoli.toml
```

Export validation summaries from the DB after result import/loading steps are available:

```bash
uv run python scripts/export_validation_summary.py
```
