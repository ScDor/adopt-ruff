"""Exercise repository lint policy and hook coverage."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class LintPolicyTests(unittest.TestCase):
    """Check the repository configuration with the pinned tools."""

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

    def test_extensionless_python_script(self) -> None:
        """Keep Python scripts and special configuration names in the full gate."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CONFIG_GLOBAL"] = os.devnull  # Ignore user-wide file exclusions.
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copy(Path(__file__).resolve().parents[1] / "hk.pkl", root)
            script = root / "example"
            script.write_text("#!/usr/bin/env python3\npass\n")
            script.chmod(0o700)
            names = ("Pipfile", "Pipfile.lock", ".yamllint", "demo.ipynb", "wscript")
            for name in names:
                (root / name).touch()
            subprocess.run(
                ["git", "init", "--quiet"],  # noqa: S607 - use Git on PATH
                cwd=root,
                env=env,
                check=True,
            )
            result = subprocess.run(
                [  # noqa: S607 - use mise's hk
                    "hk",
                    "run",
                    "check",
                    "--plan",
                    "--json",
                    "--all",
                ],
                cwd=root,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
        steps = json.loads(result.stdout)["steps"]
        counts = {s["name"]: s["fileCount"] for s in steps if s["status"] == "included"}
        # Both scripts need AST checks. Ruff also reads the JSON notebook.
        expected = {
            "ast": 2,
            "ruff": 3,
            "format": 3,
            "ty": 3,
            "json": 2,
            "toml": 1,
            "yaml": 1,
        }
        for step, count in expected.items():
            with self.subTest(step=step):
                self.assertEqual(counts.get(step), count)
