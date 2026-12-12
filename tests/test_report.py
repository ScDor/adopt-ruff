"""Check Markdown and CSV reports against the locked Ruff catalog."""

import csv
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from adopt_ruff.main import run, run_ruff
from adopt_ruff.models.ruff_config import RuffConfig


def read_rows(category: str) -> list[dict[str, str]]:
    """Read the rows written for one report category."""
    with (Path("artifacts") / f"{category}.csv").open(newline="") as report:
        return list(csv.DictReader(report))


class ReportTest(TestCase):
    """Exercise both fixability modes on the same findings."""

    def test_fix_availability_and_violation_counts(self) -> None:
        """Check group totals and repeated violations in both modes."""
        with TemporaryDirectory() as directory, chdir(directory):
            Path("artifacts").mkdir()
            # Keep user-level Ruff settings such as fix = true out of the fixture.
            Path("ruff.toml").touch()
            Path("example.py").write_text(
                'import os\nprint(f"hello", missing, missing)\n'
            )
            rules, violations, version = run_ruff(Path("example.py"))
            # Restrict the catalog so unrelated Ruff additions cannot alter totals.
            codes = {"F401", "F541", "F821", "F841"}
            rules = {rule for rule in rules if rule.code in codes}
            violations = tuple(v for v in violations if v.code in codes)
            config = RuffConfig(selected_rules=set(), ignored_rules=set())

            markdown = run(
                rules,
                violations,
                config,
                version,
                include_sometimes_fixable=False,
                include_preview=False,
            )

            self.assertIn("1 Ruff rules are already respected", markdown)
            self.assertIn("1 Ruff rules are violated", markdown)
            self.assertIn("2 other Ruff rules", markdown)
            self.assertEqual([r["Code"] for r in read_rows("respected")], ["F841"])
            self.assertEqual(
                [(r["Code"], r["Fixable"]) for r in read_rows("autofixable")],
                [("F541", "Always")],
            )
            self.assertEqual(
                [
                    (r["Code"], r["Fixable"], r["Violations"])
                    for r in read_rows("applicable")
                ],
                [("F401", "Sometimes", "1"), ("F821", "No", "2")],
            )

            markdown = run(
                rules,
                violations,
                config,
                version,
                include_sometimes_fixable=True,
                include_preview=False,
            )
            self.assertIn("2 Ruff rules are violated", markdown)
            self.assertIn("1 other Ruff rules", markdown)
            self.assertEqual(
                [r["Code"] for r in read_rows("autofixable")], ["F401", "F541"]
            )
            self.assertEqual(
                [(r["Code"], r["Violations"]) for r in read_rows("applicable")],
                [("F821", "2")],
            )
