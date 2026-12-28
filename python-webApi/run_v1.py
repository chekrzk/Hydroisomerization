from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hydroiso.config import ConfigurationError, apply_overrides, load_config
from hydroiso.runner import DEFAULT_BUILD_DIR, execute, execute_grid_convergence


def main() -> int:
    parser = argparse.ArgumentParser(description="Run hydroisomerization pellet model V1")
    parser.add_argument("config", type=Path, help="User YAML configuration")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="PATH=VALUE")
    parser.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD_DIR)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--grid-convergence", action="store_true")
    parser.add_argument("--run-name")
    parser.add_argument("--temperature-c", type=float)
    parser.add_argument("--pressure-mpa", type=float)
    parser.add_argument("--radius-mm", type=float)
    parser.add_argument("--porosity", type=float)
    parser.add_argument("--tortuosity", type=float)
    parser.add_argument("--radial-cells", type=int)
    parser.add_argument("--t-end", type=float)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--output-interval", type=float, help="Interval between saved time rows, seconds")
    output.add_argument("--output-points", type=int, help="Number of saved time points including both endpoints")
    parser.add_argument("--max-step", type=float)
    parser.add_argument("--y-c16", type=float)
    parser.add_argument("--y-h2", type=float)
    parser.add_argument("--diffusion-model", choices=("liquid_molecular", "knudsen"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        data = load_config(args.config.resolve())
        data = apply_overrides(data, cli_overrides(args, data)+args.overrides)
        run_directory = execute(root, data, (root / args.build_dir).resolve(), args.skip_build)
        if args.grid_convergence or data["validation"]["grid_convergence"]["enabled"]:
            table = execute_grid_convergence(root, data, (root / args.build_dir).resolve(), run_directory)
            print(f"Grid convergence: {table}")
    except (ConfigurationError, RuntimeError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"Completed: {run_directory}")
    if data["run_mode"] == "demo":
        print("WARNING: RESULTS ARE NOT EXPERIMENTALLY VALIDATED")
    return 0


def cli_overrides(args: argparse.Namespace, base: dict) -> list[str]:
    mapping = {
        "run_name": ("run_name", args.run_name),
        "conditions.temperature.value": ("temperature", None if args.temperature_c is None else args.temperature_c+273.15),
        "conditions.pressure.value": ("pressure", None if args.pressure_mpa is None else args.pressure_mpa*1e6),
        "pellet.radius.value": ("radius", None if args.radius_mm is None else args.radius_mm/1e3),
        "pellet.porosity.value": ("porosity", args.porosity),
        "pellet.tortuosity.value": ("tortuosity", args.tortuosity),
        "numerics.spatial.radial_cells": ("radial cells", args.radial_cells),
        "numerics.time.end_time.value": ("end time", args.t_end),
        "numerics.solver.max_step.value": ("max step", args.max_step),
        "bulk.mole_fractions.C1": ("C16 fraction", args.y_c16),
        "bulk.mole_fractions.C4": ("H2 fraction", args.y_h2),
    }
    result = [f"{path}={value}" for path, (_, value) in mapping.items() if value is not None]
    if args.porosity is not None:
        result.append("pellet.porosity.mode=user_defined")
    if (args.y_c16 is None) != (args.y_h2 is None):
        raise ConfigurationError("--y-c16 and --y-h2 must be specified together.")
    if args.y_c16 is not None and abs(args.y_c16+args.y_h2-1.0) > 1e-10:
        raise ConfigurationError("--y-c16 and --y-h2 must sum to one.")
    if args.diffusion_model is not None:
        result.extend([
            f"diffusion.model={args.diffusion_model}",
            "conditions.pellet_phase_model.value=" + (
                "gas" if args.diffusion_model == "knudsen" else "liquid_filled_pores"
            ),
        ])
    if args.output_interval is not None:
        result.append(f"numerics.time.output_interval.value={args.output_interval}")
    elif args.output_points is not None:
        if args.output_points < 2:
            raise ConfigurationError("--output-points must be at least 2.")
        start = float(base["numerics"]["time"]["start_time"]["value"])
        end = float(args.t_end) if args.t_end is not None else float(base["numerics"]["time"]["end_time"]["value"])
        result.append(f"numerics.time.output_interval.value={(end-start)/(args.output_points-1)}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
