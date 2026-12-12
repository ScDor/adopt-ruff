"""Check that legacy docstring exceptions stay local to existing modules."""

import subprocess
import unittest
from pathlib import Path


class LintPolicyTests(unittest.TestCase):
    """Exercise the repository configuration with the locked Ruff."""

    def test_new_module_requires_docstrings(self) -> None:
        """A new module and its public function must both be documented."""
        result = subprocess.run(
            [  # noqa: S607 - use the locked Ruff on PATH
                "ruff",
                "check",
                "--stdin-filename",
                "adopt_ruff/example.py",
                "-",
            ],
            cwd=Path(__file__).resolve().parents[1],
            input="def example() -> None:\n    pass\n",
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("D100", result.stdout)
        self.assertIn("D103", result.stdout)
