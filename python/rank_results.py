from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd
import yaml


INTERMEDIATES = [
    "n-C16H32", "n-C16H33+", "mono-iso-C16H33+", "multi-iso-C16H33+",
    "C2H4-C5H10", "C6H13-C14H29+", "mono-iso-C16H32",
    "multi-iso-C16H32", "C6H12-C14H28",
]


def metrics(directory: Path) -> dict[str, float | str]:
    config = yaml.safe_load((directory / "normalized_config.yaml").read_text(encoding="utf-8"))
    averages = pd.read_csv(directory / "averages.csv")
    profiles = pd.read_csv(directory / "profiles.csv")
    conversion = pd.read_csv(directory / "conversion.csv")
    rates = pd.read_csv(directory / "reaction_rates.csv")
    initial = float(averages.iloc[0]["n-C16H34"])
    final = averages.iloc[-1]
    final_profile = profiles[profiles.time_s == profiles.time_s.max()].sort_values("cell")
    center, surface = final_profile.iloc[0], final_profile.iloc[-1]
    desired = float(final["mono-iso-C16H34"] + final["multi-iso-C16H34"]) / initial
    cracking = float(final["C2H6-C5H12"] + final["C6H14-C14H30"]) / initial
    intermediates = float(final[INTERMEDIATES].sum()) / initial
    # Normalize gradients by the initial feed concentration. Product bulk values
    # are zero in V1, so a surface-relative product gradient would be singular
    # and would incorrectly punish every productive case.
    gradient_c16 = abs(float(center["n-C16H34"])-float(surface["n-C16H34"]))/initial
    center_iso = float(center["mono-iso-C16H34"]+center["multi-iso-C16H34"])
    surface_iso = float(surface["mono-iso-C16H34"]+surface["multi-iso-C16H34"])
    gradient_iso = abs(center_iso-surface_iso)/initial
    # Engineering screening score: reward target isomer yield, strongly penalize
    # cracking, and moderately penalize reactive accumulation and radial gradients.
    # The weights are explicit assumptions, not an experimentally fitted objective.
    score = desired-2.0*cracking-0.5*intermediates-0.15*(gradient_c16+gradient_iso)
    return {
        "name": directory.name,
        "R_mm": float(config["pellet"]["radius"]["value"])*1.0e3,
        "T_C": float(config["conditions"]["temperature"]["value"])-273.15,
        "conversion": float(conversion.iloc[-1]["conversion_C16"]),
        "desired_yield": desired,
        "cracking": cracking,
        "intermediates": intermediates,
        "gradient_C16": gradient_c16,
        "gradient_iso": gradient_iso,
        "eta_R1": float(rates.iloc[-1]["eta_R1"]),
        "score": score,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Rank completed Hydroisomerization result directories")
    parser.add_argument("results", type=Path, nargs="?", default=Path("results"))
    parser.add_argument("--top", type=int, default=10)
    parser.add_argument("--min-conversion", type=float, default=0.0)
    parser.add_argument("--max-cracking", type=float, default=float("inf"))
    parser.add_argument(
        "--sort", choices=("score", "conversion", "eta_R1", "cracking", "gradient_total"),
        default="score",
    )
    args = parser.parse_args()
    rows = [metrics(path) for path in args.results.iterdir() if (path / "run_complete.json").exists()]
    frame = pd.DataFrame(rows)
    frame["gradient_total"] = frame["gradient_C16"]+frame["gradient_iso"]
    frame = frame[
        (frame["conversion"] >= args.min_conversion)
        & (frame["cracking"] <= args.max_cracking)
    ]
    frame = frame.sort_values(args.sort, ascending=args.sort in {"cracking", "gradient_total"})
    print(frame.head(args.top).to_string(index=False, float_format=lambda value: f"{value:.6g}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
