"""Command-line interface: ``bfsl check`` and ``bfsl generate``.

Both commands run the shared pipeline (:mod:`bfsl.pipeline`) and print its diagnostics to
standard error, one per line in source order, as ``file:line:column: severity: message [code]``.

Exit status: 0 when the specification has no errors (warnings are allowed), 1 when it has
errors or code generation failed, 2 for invalid command-line arguments or settings.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from bfsl import __version__, pipeline
from bfsl.config import ConfigError
from bfsl.diagnostics import Diagnostic, Severity

EXIT_OK = 0
EXIT_ERRORS = 1
EXIT_USAGE = 2

DEFAULT_OUTPUT = Path("build")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bfsl",
        description="Binary Format Specification Language toolchain.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    spec_help = f"path to a specification ({', '.join(sorted(pipeline.FRONTENDS))})"
    check = commands.add_parser("check", help="analyze a specification and report diagnostics")
    check.add_argument("spec", help=spec_help)

    generate = commands.add_parser("generate", help="generate a parser from a specification")
    generate.add_argument("spec", help=spec_help)
    generate.add_argument(
        "--target", choices=sorted(pipeline.BACKENDS), default="c", help="target language (default: c)"
    )
    generate.add_argument(
        "--output",
        type=Path,
        help=f"output directory (default: `output_dir` from the configuration, else {DEFAULT_OUTPUT})",
    )
    generate.add_argument(
        "--module-name", help="name of the generated module (default: from the configuration)"
    )
    generate.add_argument(
        "--config", type=Path, help="configuration file (default: bfsl.toml or pyproject.toml [tool.bfsl])"
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        return check(args.spec)
    return generate(args.spec, args.target, args.output, args.module_name, args.config)


def check(spec: str) -> int:
    analysis = pipeline.analyze_file(spec)
    _report(analysis.diagnostics)
    if analysis.has_errors:
        return EXIT_ERRORS
    print(f"{spec}: {_summary(analysis.diagnostics) or 'no problems found'}")
    return EXIT_OK


def generate(
    spec: str, target: str, output: Path | None, module_name: str | None, config: Path | None
) -> int:
    analysis = pipeline.analyze_file(spec)
    _report(analysis.diagnostics)
    if analysis.has_errors:
        print(f"{spec}: {_summary(analysis.diagnostics)}; no code generated", file=sys.stderr)
        return EXIT_ERRORS

    overrides = {
        # an explicit --output is relative to the working directory, not to the configuration file
        "output_dir": output.resolve() if output is not None else None,
        "module_name": module_name,
    }
    try:
        written = pipeline.generate(
            analysis, DEFAULT_OUTPUT, target=target, spec_path=spec, config_path=config, overrides=overrides
        )
    except ConfigError as error:
        print(f"bfsl: error: {error}", file=sys.stderr)
        return EXIT_USAGE
    except OSError as error:
        print(f"bfsl: error: cannot write the generated code: {error}", file=sys.stderr)
        return EXIT_ERRORS
    print(f"{spec}: generated {target} code in {written}")
    return EXIT_OK


def _report(diagnostics: list[Diagnostic]) -> None:
    """Print the diagnostics in source order (the pipeline gives them in the order it found them)."""
    for diagnostic in sorted(diagnostics, key=_position):
        print(diagnostic, file=sys.stderr)


def _position(diagnostic: Diagnostic) -> tuple[str, int, int]:
    loc = diagnostic.location
    if loc is None:
        return "", 0, 0
    return loc.file or "", loc.line or 0, loc.column or 0


def _summary(diagnostics: list[Diagnostic]) -> str:
    """``2 errors, 1 warning``; empty when there are none."""
    parts = []
    for severity in (Severity.ERROR, Severity.WARNING):
        count = sum(d.severity is severity for d in diagnostics)
        if count:
            parts.append(f"{count} {severity.value}{'' if count == 1 else 's'}")
    return ", ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
