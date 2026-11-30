"""Command-line interface: ``bfsl check`` and ``bfsl generate``.

Placeholder: the commands are wired up but not implemented yet (see #17).
"""

import argparse
import sys

from bfsl import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bfsl",
        description="Binary Format Specification Language toolchain.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="analyze a specification and report diagnostics")
    check.add_argument("spec", help="path to a .bfsl specification")

    generate = commands.add_parser("generate", help="generate a parser from a specification")
    generate.add_argument("spec", help="path to a .bfsl specification")
    generate.add_argument("--target", choices=["c"], default="c", help="target language (default: c)")
    generate.add_argument("--output", default="build", help="output directory (default: build)")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(f"bfsl {args.command}: not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
