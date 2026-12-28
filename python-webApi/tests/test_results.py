from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

from scipy.special import ive

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hydroiso.results import discover_runs, first_order_cylinder_eta, safe_run_directory, write_conversion_table


class ResultTests(unittest.TestCase):
    def test_conversion_is_written_as_a_table(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with (directory / "averages.csv").open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=["time_s", "n-C16H34"])
                writer.writeheader()
                writer.writerows([
                    {"time_s": 0, "n-C16H34": 10},
                    {"time_s": 1, "n-C16H34": 7.5},
                ])
            path = write_conversion_table(directory)
            with path.open(encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertAlmostEqual(float(rows[-1]["conversion_C16"]), 0.25)

    def test_cylindrical_diagnostic_matches_analytical_solution(self) -> None:
        phi = 2.0
        analytical = 2.0*ive(1, phi)/(phi*ive(0, phi))
        numerical = first_order_cylinder_eta(phi, 200)
        self.assertLess(abs(numerical-analytical)/analytical, 2.0e-5)

    def test_only_completed_loadable_runs_are_discovered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            valid = root / "valid"
            valid.mkdir()
            for name in ("profiles.csv", "averages.csv", "reaction_rates.csv"):
                (valid / name).write_text("time_s\n", encoding="utf-8")
            (valid / "run_complete.json").write_text(json.dumps({"run_mode": "demo"}), encoding="utf-8")
            (root / "incomplete").mkdir()
            self.assertEqual([item["name"] for item in discover_runs(root)], ["valid"])
            self.assertEqual(safe_run_directory(root, "valid"), valid.resolve())
            with self.assertRaises(ValueError):
                safe_run_directory(root, "../escape")


if __name__ == "__main__":
    unittest.main()
