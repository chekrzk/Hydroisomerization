from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.linalg import solve_banded
from scipy.special import ive


CORE_TABLES = (
    "profiles.csv",
    "averages.csv",
    "reaction_rates.csv",
    "surface_fluxes.csv",
    "average_sources.csv",
    "balance_residuals.csv",
    "effective_diffusivities.csv",
    "solver_statistics.csv",
    "conversion.csv",
)


def ensure_derived_tables(run_directory: Path, config: dict[str, Any]) -> list[Path]:
    """Create reproducible tabular diagnostics without producing image files."""
    created = [write_conversion_table(run_directory)]
    if config.get("plots", {}).get("thiele_test_diagnostic", False):
        created.append(write_thiele_diagnostic_table(run_directory))
    return created


def write_conversion_table(run_directory: Path) -> Path:
    averages_path = run_directory / "averages.csv"
    output_path = run_directory / "conversion.csv"
    with averages_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise RuntimeError(f"No concentration rows in {averages_path}")
    initial = float(rows[0]["n-C16H34"])
    if initial <= 0.0:
        raise RuntimeError("Initial n-C16H34 concentration must be positive.")
    with output_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["time_s", "conversion_C16"])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "time_s": row["time_s"],
                "conversion_C16": 1.0-float(row["n-C16H34"])/initial,
            })
    return output_path


def write_thiele_diagnostic_table(run_directory: Path) -> Path:
    output_path = run_directory / "thiele_diagnostic.csv"
    phi = np.logspace(-3, 2, 80)
    analytical = 2.0*ive(1, phi)/(phi*ive(0, phi))
    numerical = np.array([first_order_cylinder_eta(value, 200) for value in phi])
    relative_error = np.abs(numerical-analytical)/np.maximum(np.abs(analytical), 1.0e-15)
    with output_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["phi", "eta_analytical", "eta_fvm_200", "relative_error"])
        writer.writerows(zip(phi, analytical, numerical, relative_error))
    return output_path


def first_order_cylinder_eta(phi: float, cells: int) -> float:
    dr = 1.0/cells
    faces = np.arange(cells+1, dtype=float)*dr
    areas = 2.0*np.pi*faces
    volumes = np.pi*(faces[1:]**2-faces[:-1]**2)
    banded = np.zeros((3, cells))
    rhs = np.zeros(cells)
    for j in range(cells):
        g_left = 0.0 if j == 0 else areas[j]/dr
        g_right = areas[j+1]/dr if j < cells-1 else areas[j+1]/(0.5*dr)
        banded[1, j] = -(g_left+g_right+phi*phi*volumes[j])
        if j > 0:
            banded[2, j-1] = g_left
        if j < cells-1:
            banded[0, j+1] = g_right
        else:
            rhs[j] = -g_right
    concentration = solve_banded((1, 1), banded, rhs)
    return float(np.sum(concentration*volumes)/np.sum(volumes))


def discover_runs(results_root: Path) -> list[dict[str, Any]]:
    """Return completed, loadable result directories newest first."""
    if not results_root.exists():
        return []
    runs: list[dict[str, Any]] = []
    for directory in results_root.iterdir():
        if not directory.is_dir() or not (directory / "run_complete.json").exists():
            continue
        if not all((directory / name).exists() for name in ("profiles.csv", "averages.csv", "reaction_rates.csv")):
            continue
        try:
            metadata = json.loads((directory / "run_complete.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            metadata = {}
        runs.append({
            "name": directory.name,
            "path": directory,
            "modified": directory.stat().st_mtime,
            "mode": metadata.get("run_mode", "unknown"),
            "warning": metadata.get("warning"),
            "elapsed_seconds": metadata.get("elapsed_seconds"),
        })
    return sorted(runs, key=lambda item: item["modified"], reverse=True)


def safe_run_directory(results_root: Path, run_name: str) -> Path:
    """Resolve a selected result directory without allowing traversal."""
    candidate = (results_root / run_name).resolve()
    root = results_root.resolve()
    if candidate.parent != root or not candidate.is_dir():
        raise ValueError(f"Unknown result directory: {run_name}")
    return candidate
