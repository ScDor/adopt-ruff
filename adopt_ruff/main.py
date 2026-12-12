import itertools
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated

import more_itertools
import typer
from mdutils.mdutils import MdUtils
from packaging.version import Version
from pydantic import TypeAdapter, ValidationError
from tabulate import tabulate

from adopt_ruff.models.ruff_config import RuffConfig
from adopt_ruff.models.ruff_output import SyntaxDiagnostic, Violation
from adopt_ruff.models.rule import FixAvailability, Rule
from adopt_ruff.utils import ARTIFACTS_PATH, logger, output_table, search_config_file

_RUFF_ROWS = TypeAdapter(list[dict])


def _warn(message: str) -> None:
    line = "".join(c if c.isprintable() else repr(c)[1:-1] for c in message)
    # GitHub Actions recognizes legacy commands anywhere in a log line.
    logger.warning(line.replace("##[", r"##\x5b"))


def _read_rules(entries: list[dict]) -> set[Rule]:
    rules = set()
    for entry in entries:
        try:
            rules.add(Rule.model_validate(entry))
        except ValidationError as error:
            # Ruff 0.17.7 includes rules without a code or linter. Both
            # fields must be explicitly null and all other fields valid.
            if not (
                entry.get("code", "") is None
                and entry.get("linter", "") is None
                and isinstance(entry.get("preview"), bool)
                and all(e["loc"] in {("code",), ("linter",)} for e in error.errors())
            ):
                raise
            _warn(f"Skipping Ruff rule {entry['name']} without a code or linter")
    return rules


def _read_violations(entries: list[dict]) -> tuple[Violation, ...]:
    violations = []
    for entry in entries:
        if entry.get("code", "") in ("invalid-syntax", None):
            diagnostic = SyntaxDiagnostic.model_validate(entry, strict=True)
            location = diagnostic.location
            _warn(
                f"{diagnostic.filename}:{location.row}:{location.column}: "
                f"invalid-syntax: {diagnostic.message}"
            )
        else:
            violations.append(Violation.model_validate(entry))
    return tuple(violations)


def run_ruff(path: Path) -> tuple[set[Rule], tuple[Violation, ...], Version]:
    try:
        ruff_version = Version(
            subprocess.run(
                ["ruff", "--version"],
                check=True,
                text=True,
                capture_output=True,
            ).stdout.split()[1]  # ruff's output is `ruff x.y.z`
        )
        logger.debug(f"parsed {ruff_version=!s}")

    except FileNotFoundError:
        logger.error("Make sure ruff is installed (pip install ruff)")
        sys.exit(1)

    # Now when ruff is found, assume the following commands will run properly
    rules = _read_rules(
        _RUFF_ROWS.validate_json(
            subprocess.run(
                ["ruff", "rule", "--all", "--output-format=json"],
                check=True,
                text=True,
                capture_output=True,
            ).stdout
        )
    )
    logger.debug(f"read {len(rules)} rules from JSON output")

    violations = _read_violations(
        _RUFF_ROWS.validate_json(
            subprocess.run(
                [
                    "ruff",
                    "check",
                    str(path),
                    "--output-format=json",
                    "--select=ALL",
                    "--exit-zero",
                ],
                check=True,
                text=True,
                capture_output=True,
            ).stdout
        )
    )
    logger.debug(f"read {len(violations)} violations from JSON output")
    return rules, violations, ruff_version


def run(
    rules: set[Rule],
    violations: tuple[Violation, ...],
    config: RuffConfig,
    ruff_version: Version,
    include_sometimes_fixable: bool,
    include_preview: bool,
    repo_name: str | None = None,
) -> str:
    md = MdUtils("output")

    repo_name_header = f"for {repo_name} " if repo_name else ""
    md.new_header(1, f"adopt-ruff report {repo_name_header}(ruff {ruff_version!s})")

    configured_rules = config.all_rules

    if respected := sorted(
        respected_rules(
            violations,
            rules,
            configured_rules,
            include_preview,
        ),
        key=lambda rule: rule.code,
    ):
        md.new_header(2, "Respected Ruff rules")
        md.new_line(
            f"{len(respected)} Ruff rules are already respected in the repo - "
            "they can be added right away 🚀"
        )
        output_table(
            items=([r.as_dict() for r in respected]),
            path=ARTIFACTS_PATH / "respected.csv",
            md=md,
            collapsible=True,
        )

    if autofixable := sort_by_code(
        autofixable_rules(
            violations,
            rules,
            configured_rules,
            include_sometimes_fixable,
            include_preview,
        )
    ):
        md.new_header(2, "Autofixable Ruff rules")
        always_status = " (sometimes)" if include_sometimes_fixable else ""
        md.new_line(
            f"{len(autofixable)} Ruff rules are violated in the repo, but can{always_status} be auto-fixed 🪄"
        )
        output_table(
            items=([r.as_dict() for r in autofixable]),
            path=ARTIFACTS_PATH / "autofixable.csv",
            md=md,
            collapsible=True,
        )

    if violated_rule_to_violations := (
        violated_rules(
            violations,
            rules,
            excluded_rules=(
                itertools.chain.from_iterable(
                    (configured_rules, respected, autofixable)
                )
            ),
            include_preview=include_preview,
        )
    ):
        rule_to_violation_count = {
            rule: len(violations_)
            for rule, violations_ in violated_rule_to_violations.items()
        }

        applicable_rules = sorted(
            violated_rule_to_violations.keys(),
            key=lambda rule: (rule_to_violation_count[rule], rule.linter, rule.code),
        )

        md.new_header(2, "Applicable Rules")
        md.new_line(
            f"{len(applicable_rules)} other Ruff rules are not yet configured in the repository"
        )
        output_table(
            items=(
                [
                    r.as_dict() | {"Violations": rule_to_violation_count[r]}
                    for r in applicable_rules
                ]
            ),
            path=ARTIFACTS_PATH / "applicable.csv",
            md=md,
            collapsible=True,
        )

    if not any((respected, autofixable, violated_rule_to_violations)):
        md.new_line(
            f"You adopted Ruff well! 👏 {len(rules)} ruff rules are either selected or ignored."
        )
        if not include_preview:
            md.new_line(
                "You used --no-preview, ignoring rules in preview-mode.\n"
                "Consider running adopt-ruff again with the `--preview` flag: there may be more useful rules there 🔍\n"
                "Visit ⚡[Ruff's docs](https://docs.astral.sh/ruff/faq/#what-is-preview) for more information."
            )
        elif not include_sometimes_fixable:
            md.new_line(
                "Consider running adopt-ruff again with the `--sometimes-fixable flag`"
            )

    md.new_line(
        tabulate(
            [
                ["Include sometimes-fixable rules", include_sometimes_fixable],
                ["Include preview rules", include_preview],
            ],
            tablefmt="github",
            headers=["Configuration", "Value"],
        )
    )
    return md.get_md_text()


def sort_by_code(rules: Iterable[Rule]) -> list[Rule]:
    return sorted(rules, key=lambda rule: rule.code)


def respected_rules(
    violations: tuple[Violation, ...],
    rules: Iterable[Rule],
    configured_rules: set[Rule],
    include_preview: bool,
) -> set[Rule]:
    violated_codes = {v.code for v in violations}

    return {
        rule
        for rule in rules
        if (rule.code not in violated_codes)
        and (rule not in configured_rules)
        and (include_preview or (not rule.preview))
    }


def autofixable_rules(
    violations: tuple[Violation, ...],
    rules: Iterable[Rule],
    configured_rules: set[Rule],
    include_sometimes_fixable: bool = False,
    include_preview: bool = False,
) -> set[Rule]:
    violated_codes = {v.code for v in violations}

    return {
        rule
        for rule in rules
        if rule.code in violated_codes
        and rule not in configured_rules
        and rule.is_fixable
        and (not rule.preview if not include_preview else True)
        and (
            rule.fix == FixAvailability.ALWAYS
            if not include_sometimes_fixable
            else True
        )
    }


def violated_rules(
    violations: tuple[Violation, ...],
    rules: set[Rule],
    excluded_rules: Iterable[Rule],
    include_preview: bool,
) -> dict[Rule, tuple[Violation, ...]]:
    ignore_codes = {rule.code for rule in excluded_rules}
    return {
        rule: violations
        for rule, violations in map_rules_to_violations(rules, violations).items()
        if (rule.code not in ignore_codes) and (include_preview or (not rule.preview))
    }


def map_rules_to_violations(
    rules: Iterable[Rule],
    violations: Iterable[Violation],
) -> dict[Rule, tuple[Violation, ...]]:
    code_to_violations = more_itertools.bucket(violations, key=lambda v: v.code)
    code_to_rule = {rule.code: rule for rule in rules}

    return {
        code_to_rule[code]: tuple(code_to_violations[code])
        for code in code_to_violations
    }


def _main(
    code_path: Annotated[
        Path,
        typer.Option(
            help="The directory on which ruff should be run. If not provided, the current directory will be used.",
            envvar="ADOPT_RUFF_CODE_PATH",
            exists=True,
            dir_okay=True,
            file_okay=False,
        ),
    ] = Path(),
    ruff_conf_path: Annotated[
        Path | None,
        typer.Option(
            help="Path to the pyproject.toml/ruff.toml file. If not provided, adopt-ruff will attempt to locate it.",
            envvar="ADOPT_RUFF_CONFIG_FILE_PATH",
            exists=True,
            dir_okay=False,
        ),
    ] = None,
    include_sometimes_fixable: Annotated[
        bool,
        typer.Option(
            "--sometimes-fixable",
            help="consider sometimes-fixable rules as fixable",
            envvar="ADOPT_RUFF_SOMETIMES_FIXABLE",
            is_flag=True,
            rich_help_panel="Rule configurations",
        ),
    ] = False,
    include_preview: Annotated[
        bool,
        typer.Option(
            "--preview/--no-preview",
            help="include preview rules. See https://docs.astral.sh/ruff/faq/#what-is-preview",
            envvar="ADOPT_RUFF_PREVIEW",
            is_flag=True,
            rich_help_panel="Rule configurations",
        ),
    ] = True,
    repo_name: Annotated[
        str | None,
        typer.Option(
            help="The repository name for the report",
            envvar="ADOPT_RUFF_REPO_NAME",
        ),
    ] = None,
):
    logger.debug(f"{code_path.resolve()=!s}")
    logger.debug(f"{ruff_conf_path=!s}")
    logger.debug(f"{include_preview=}")
    logger.debug(f"{include_sometimes_fixable=}")
    logger.debug(f"{repo_name=}")

    rules, violations, ruff_version = run_ruff(code_path)
    config: RuffConfig = RuffConfig.from_file(
        path=ruff_conf_path or search_config_file(code_path),
        rules=rules,
    )

    result = run(
        rules=rules,
        violations=violations,
        config=config,
        ruff_version=ruff_version,
        include_preview=include_preview,
        include_sometimes_fixable=include_sometimes_fixable,
        repo_name=repo_name,
    )

    Path("result.md").write_text(result)
    logger.debug("wrote output to result.md")


def main():
    typer.run(_main)


if __name__ == "__main__":
    main()
