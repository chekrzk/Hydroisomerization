from __future__ import annotations

import argparse
import itertools
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hydroiso.config import ConfigurationError, apply_overrides, load_config
from hydroiso.runner import DEFAULT_BUILD_DIR, build_project, execute


def parse_parameter(expression: str) -> tuple[str, list[object]]:
    if "=" not in expression:
        raise ConfigurationError(f"Sweep parameter must be path=v1,v2,...: {expression}")
    path, raw = expression.split("=", 1)
    values = [yaml.safe_load(item) for item in raw.split(",")]
    if not path or not values or any(value is None for value in values):
        raise ConfigurationError(f"Invalid sweep parameter: {expression}")
    return path, values


def safe_fragment(value: object) -> str:
    return re.sub(r"[^A-Za-z0-9.-]+", "_", str(value)).strip("_.")[:24] or "value"


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a Cartesian parameter sweep for Hydroisomerization V1")
    parser.add_argument("config", type=Path)
    parser.add_argument("--parameter", action="append", required=True, metavar="PATH=V1,V2")
    parser.add_argument("--set", dest="fixed", action="append", default=[], metavar="PATH=VALUE")
    parser.add_argument("--name-prefix", default="sweep")
    parser.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD_DIR)
    parser.add_argument("--skip-build", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        base = apply_overrides(load_config(args.config.resolve()), args.fixed)
        parameters = [parse_parameter(item) for item in args.parameter]
        combinations = list(itertools.product(*(values for _, values in parameters)))
        if not args.skip_build:
            build_project(root, (root / args.build_dir).resolve())
        for index, values in enumerate(combinations, 1):
            overrides = [f"{path}={value}" for (path, _), value in zip(parameters, values)]
            suffix = "_".join(f"{path.split('.')[-2]}-{safe_fragment(value)}" for (path, _), value in zip(parameters, values))
            run_name = f"{safe_fragment(args.name_prefix)}_{index:03d}_{suffix}"[:80].rstrip("_.-")
            overrides.append(f"run_name={run_name}")
            case = apply_overrides(base, overrides)
            directory = execute(root, case, (root / args.build_dir).resolve(), skip_build=True)
            print(f"[{index}/{len(combinations)}] {directory}")
    except (ConfigurationError, RuntimeError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
