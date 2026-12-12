"""Check one-pass classification separately from report rendering."""

# Use standard-library assertions without depending on pytest.
# ruff: noqa: PT009
from unittest import TestCase

from adopt_ruff.main import classify_rules
from adopt_ruff.models.ruff_output import Violation
from adopt_ruff.models.rule import FixAvailability, Rule


def rule(
    code: str,
    fix: FixAvailability = FixAvailability.NOT,
    *,
    linter: str = "Pyflakes",
    preview: bool = False,
) -> Rule:
    """Create catalog metadata without parsing Ruff JSON."""
    return Rule.model_construct(
        name=code,
        code=code,
        linter=linter,
        summary="",
        message_formats=(),
        fix=fix,
        explanation="",
        preview=preview,
    )


class ClassificationTest(TestCase):
    """Exercise classification with single-use inputs."""

    def test_orders_groups_and_counts_repeated_codes(self) -> None:
        """Keep report order and counts across all groups."""
        clean, other = rule("F402"), rule("F403")
        always = rule("F541", FixAvailability.ALWAYS)
        sometimes = rule("F401", FixAvailability.SOMETIMES)
        frequent = rule("A001", linter="Builtins")
        late = rule("B001", linter="flake8-bugbear")
        missing = rule("F821")
        codes = ["A001", "B001", "F821", "F541", "F401", "A001"]

        groups = classify_rules(
            rules=iter([other, frequent, late, missing, always, clean, sometimes]),
            violations=(Violation.model_construct(code=code) for code in codes),
            configured_rules=set(),
            include_sometimes_fixable=False,
            include_preview=False,
        )

        self.assertEqual(groups.respected, [clean, other])
        self.assertEqual(groups.autofixable, [always])
        self.assertEqual(
            list(groups.applicable.items()),
            [(sometimes, 1), (missing, 1), (late, 1), (frequent, 2)],
        )

    def test_only_eligible_rules_appear_when_options_change(self) -> None:
        """Filter configured rules and apply both options independently."""
        configured = rule("F821")
        preview = rule("F999", preview=True)
        sometimes = rule("F401", FixAvailability.SOMETIMES)
        always = rule("F541", FixAvailability.ALWAYS, preview=True)
        for preview_enabled, fix_enabled in [
            (False, False),
            (True, False),
            (False, True),
            (True, True),
        ]:
            with self.subTest(preview=preview_enabled, fix=fix_enabled):
                groups = classify_rules(
                    rules=iter([always, configured, preview, sometimes]),
                    violations=(
                        Violation.model_construct(code=code)
                        for code in ["F821", "F541", "F401"]
                    ),
                    configured_rules={configured},
                    include_sometimes_fixable=fix_enabled,
                    include_preview=preview_enabled,
                )
                self.assertEqual(groups.respected, [preview] if preview_enabled else [])
                expected = [sometimes] if fix_enabled else []
                if preview_enabled:
                    expected.append(always)
                self.assertEqual(groups.autofixable, expected)
                self.assertEqual(
                    groups.applicable, {} if fix_enabled else {sometimes: 1}
                )

    def test_unknown_violation_code(self) -> None:
        """Reject diagnostics missing from the catalog."""
        with self.assertRaisesRegex(KeyError, "X999"):  # noqa: PT027 - unittest
            classify_rules(
                rules=iter([]),
                violations=iter([Violation.model_construct(code="X999")]),
                configured_rules=set(),
                include_sometimes_fixable=False,
                include_preview=False,
            )
