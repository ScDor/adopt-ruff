"""Check the installed command with isolated project configuration."""

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class ConfigurationTests(unittest.TestCase):
    """Cover configuration discovery and action inputs using the locked Ruff."""

    def setUp(self) -> None:
        """Keep logs and report files outside the checkout."""
        self.root = Path(self.enterContext(TemporaryDirectory()))
        (self.root / "example.py").write_text("import os\n")

    def run_cli(self, *args: str, **options: str) -> subprocess.CompletedProcess[str]:
        """Run the same entry point as the composite action."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("ADOPT_RUFF_")}
        return subprocess.run(  # noqa: S603 - fixed test arguments
            ["adopt-ruff", *args],  # noqa: S607 - exercise the installed console script
            cwd=self.root,
            env=env | options,
            check=False,
            capture_output=True,
            text=True,
        )

    def test_discovered_config(self) -> None:
        """A project selecting every rule has no remaining suggestions."""
        (self.root / "ruff.toml").write_text('[lint]\nselect = ["ALL"]\n')
        result = self.run_cli("--no-preview", ADOPT_RUFF_REPO_NAME="example/project")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.root / "result.md").read_text()
        self.assertIn("report for example/project", report)
        self.assertIn("You adopted Ruff well!", report)
        self.assertIn("You used --no-preview", report)
        self.assertFalse(list((self.root / "artifacts").glob("*.csv")))

    def test_no_config_uses_defaults(self) -> None:
        """Exclude default Pyflakes rules while suggesting other rules."""
        result = self.run_cli("--no-preview", XDG_CONFIG_HOME=str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = (self.root / "result.md").read_text()
        self.assertIn("| D100 ", report)
        self.assertNotIn("| F401 ", report)

    def test_missing_config(self) -> None:
        """Reject an explicit missing configuration before writing a report."""
        result = self.run_cli(ADOPT_RUFF_CONFIG_FILE_PATH="missing.toml")
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing.toml", result.stderr)
        self.assertFalse((self.root / "result.md").exists())
