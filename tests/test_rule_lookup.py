"""Check selector resolution through RuffConfig.from_file."""

# Use standard-library assertions without depending on pytest.
# ruff: noqa: PT009
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from adopt_ruff.models.ruff_config import RuffConfig
from adopt_ruff.models.rule import FixAvailability, Rule


def rule(code: str) -> Rule:
    """Build a rule for a small, independent catalog."""
    return Rule(
        name=code,
        code=code,
        linter="test",
        summary="",
        message_formats=(),
        fix=FixAvailability.NOT,
        explanation="",
        preview=False,
    )


class CountingRules(set[Rule]):
    """Count passes over the catalog supplied by the caller."""

    passes = 0

    def __iter__(self) -> Iterator[Rule]:
        """Record each traversal of the supplied rules."""
        self.passes += 1
        return super().__iter__()


class RuleLookupTests(TestCase):
    """Check selected and ignored rules against the same catalog."""

    def setUp(self) -> None:
        """Isolate each configuration file."""
        self.path = Path(self.enterContext(TemporaryDirectory())) / "ruff.toml"

    def test_select_and_ignore_share_one_pass_over_rules(self) -> None:
        """Resolve exact codes and categories without matching longer prefixes."""
        e401, f401, f402, exe001 = map(rule, ("E401", "F401", "F402", "EXE001"))
        rules = CountingRules({e401, f401, f402, exe001})
        self.path.write_text('[lint]\nselect = ["E", "F401"]\nignore = ["F", "E401"]')
        config = RuffConfig.from_file(self.path, rules)

        self.assertEqual(config.selected_rules, {e401, f401})
        self.assertEqual(config.ignored_rules, {e401, f401, f402})
        self.assertEqual(rules.passes, 1)

    def test_all_takes_precedence_over_unknown_codes(self) -> None:
        """Return the whole catalog when ALL appears alongside an unknown code."""
        rules = {rule("E401"), rule("B001")}
        self.path.write_text('select = ["ALL", "Z999"]\nignore = ["Z"]')
        config = RuffConfig.from_file(self.path, rules)
        self.assertEqual(config.selected_rules, rules)
        self.assertEqual(config.ignored_rules, set())

    def test_unknown_exact_code(self) -> None:
        """Keep reporting unknown exact codes as lookup errors."""
        self.path.write_text('ignore = ["Z999"]')
        with self.assertRaisesRegex(KeyError, "Z999"):  # noqa: PT027 - unittest
            RuffConfig.from_file(self.path, {rule("E401")})

    def test_defaults(self) -> None:
        """Select just E and F when no configuration path is supplied."""
        e401, f401, b001 = map(rule, ("E401", "F401", "B001"))
        config = RuffConfig.from_file(None, {e401, f401, b001})
        self.assertEqual(config.selected_rules, {e401, f401})
        self.assertEqual(config.ignored_rules, set())
