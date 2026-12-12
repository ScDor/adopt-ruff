"""Verify parsing and safe warnings for Ruff catalog entries and diagnostics."""

# ruff: noqa: PT027  # Use unittest assertions without adding pytest.
import json
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess
from unittest import TestCase
from unittest.mock import patch

from loguru import logger
from packaging.version import Version
from pydantic import ValidationError

from adopt_ruff.main import run_ruff
from adopt_ruff.models.ruff_output import Violation
from adopt_ruff.models.rule import Rule

# Reduced Ruff 0.17.7 JSON, retaining the fields consumed by adopt-ruff.
RULE = {
    "name": "undefined-name",
    "code": "F821",
    "linter": "Pyflakes",
    "summary": "Undefined name `{name}`",
    "message_formats": ["Undefined name `{name}`"],
    "fix": "Fix is not available.",
    "explanation": "Checks for uses of undefined names.",
    "preview": False,
}
UNCODED = {
    "name": "empty-percent-format-cell",
    "code": None,
    "linter": None,
    "summary": "Cell delimiter starts an empty cell",
    "message_formats": ["Cell delimiter starts an empty cell"],
    "fix": "Fix is always available.",
    "explanation": "Checks for empty cells.",
    "preview": True,
}
FINDING = {
    "cell": None,
    "code": "F821",
    "end_location": {"column": 16, "row": 1},
    "filename": "valid.py",
    "fix": None,
    "location": {"column": 7, "row": 1},
    "message": "Undefined name `undefined`",
    "noqa_row": 1,
    "url": "https://docs.astral.sh/ruff/rules/undefined-name",
}


SYNTAX = {
    "cell": None,
    "code": "invalid-syntax",
    "end_location": {"column": 5, "row": 2},
    "filename": "broken.py",
    "fix": None,
    "location": {"column": 4, "row": 2},
    "message": "Expected an expression",
    "noqa_row": None,
    "url": None,
}


class RuffOutputTest(TestCase):
    """Run the parser against controlled Ruff responses."""

    def setUp(self) -> None:
        """Capture warning text for the duration of one test."""
        self.warnings = StringIO()
        sink = logger.add(self.warnings, level="WARNING", format="{message}")
        self.addCleanup(logger.remove, sink)

    def read_output(
        self, rules: object, findings: object
    ) -> tuple[set[Rule], tuple[Violation, ...], Version]:
        """Simulate the three Ruff commands in their invocation order."""
        outputs = ["ruff 0.17.7", json.dumps(rules), json.dumps(findings)]
        responses = [CompletedProcess(["ruff"], 0, stdout=s) for s in outputs]
        with patch("subprocess.run", side_effect=responses):
            return run_ruff(Path())

    def test_warns_about_uncoded_rules_and_keeps_coded_rules(self) -> None:
        """Keep coded entries and warn about skipped catalog entries."""
        rules, findings, version = self.read_output([UNCODED, RULE], [FINDING])
        self.assertEqual({r.code for r in rules}, {"F821"})
        self.assertEqual([v.code for v in findings], ["F821"])
        self.assertEqual(str(version), "0.17.7")
        self.assertIn("empty-percent-format-cell", self.warnings.getvalue())

    def test_syntax_diagnostic_is_visible_but_not_counted_as_a_rule(self) -> None:
        """Report syntax errors separately from lint findings."""
        _, findings, _ = self.read_output(
            [RULE], [SYNTAX | {"end_location": SYNTAX["location"]}, FINDING]
        )
        self.assertEqual([v.code for v in findings], ["F821"])
        self.assertIn(
            "broken.py:2:4: invalid-syntax: Expected an expression",
            self.warnings.getvalue(),
        )

    def test_legacy_null_code_syntax_diagnostic_is_visible(self) -> None:
        """Recognize syntax errors from older Ruff versions."""
        _, findings, _ = self.read_output(
            [RULE], [SYNTAX | {"code": None, "location": {"row": 1, "column": 1}}]
        )
        self.assertEqual(findings, ())
        self.assertIn(
            "broken.py:1:1: invalid-syntax: Expected an expression",
            self.warnings.getvalue(),
        )

    def test_warnings_escape_control_characters(self) -> None:
        """Keep warnings on one line and escape Actions commands."""
        self.read_output(
            [UNCODED | {"name": "rule\rname##[warning]text"}],
            [SYNTAX | {"filename": "café\nfile.py", "message": "bad\x1b[31m input"}],
        )
        self.assertEqual(
            self.warnings.getvalue().splitlines(),
            [
                r"Skipping Ruff rule rule\rname##\x5bwarning]text"
                " without a code or linter",
                r"café\nfile.py:2:4: invalid-syntax: bad\x1b[31m input",
            ],
        )

    def test_requires_json_arrays(self) -> None:
        """Reject non-array JSON for either Ruff command."""
        with self.assertRaises(ValueError):
            self.read_output({}, [])
        with self.assertRaises(ValueError):
            self.read_output([RULE], {})

    def test_incomplete_or_malformed_catalog_rows_still_fail(self) -> None:
        """Fail on invalid catalog fields even for uncoded rules."""
        for row in (
            RULE | {"code": None},
            RULE | {"linter": None},
            {k: v for k, v in UNCODED.items() if k != "code"},
            UNCODED | {"summary": None},
            UNCODED | {"preview": "yes"},
        ):
            with self.subTest(row=row), self.assertRaises(ValidationError):
                self.read_output([row], [])

    def test_malformed_findings_still_fail(self) -> None:
        """Reject invalid diagnostic fields and reversed ranges."""
        for row in (
            FINDING | {"url": None},
            SYNTAX | {"code": "F821"},
            SYNTAX | {"location": {}},
            SYNTAX | {"location": {"row": True, "column": 4}},
            SYNTAX | {"location": {"row": 1, "column": 0}},
            SYNTAX | {"end_location": {"row": -1, "column": 1}},
            SYNTAX | {"end_location": {"row": 1, "column": 5}},
            SYNTAX | {"end_location": {"row": 2, "column": 3}},
            {k: v for k, v in SYNTAX.items() if k != "code"},
        ):
            with self.subTest(row=row), self.assertRaises(ValidationError):
                self.read_output([RULE], [row])

    def test_unknown_lint_codes_are_preserved(self) -> None:
        """Pass unrecognized codes to classification unchanged."""
        _, findings, _ = self.read_output([], [FINDING])
        self.assertEqual([v.code for v in findings], ["F821"])
