"""The BFSL textX language: the metamodel built from the grammar and its registration with textX."""

import functools
from pathlib import Path

from textx import language, metamodel_from_file
from textx.metamodel import TextXMetaModel

# Expression levels that keep their operands and operators in lists (see expressions.tx).
_EXPRESSION_LEVELS = (
    "Or",
    "And",
    "BitOr",
    "BitXor",
    "BitAnd",
    "Shift",
    "Additive",
    "Multiplicative",
)


def _single_operand(level):
    """Replace an expression level that has no operator with its only operand."""
    if not level.operators:
        return level.operands[0]
    return None


def _single_comparison(comparison):
    """Replace a comparison without an operator with its left operand."""
    if comparison.operator is None:
        return comparison.left
    return None


def _plain_operand(access):
    """Replace a member access without members with its operand."""
    if not access.members:
        return access.operand
    return None


def _integer(text):
    """Convert a decimal or hexadecimal literal to an int."""
    return int(text, 16) if text[:2].lower() == "0x" else int(text)


def _string(text):
    """Remove the quotes around a string literal."""
    return text[1:-1]


@functools.cache
def metamodel() -> TextXMetaModel:
    """The BFSL metamodel. It is built once and shared, since building it parses the grammar."""
    mm = metamodel_from_file(Path(__file__).with_name("bfsl.tx"), autokwd=True)
    mm.register_obj_processors(
        {
            **dict.fromkeys(_EXPRESSION_LEVELS, _single_operand),
            "Comparison": _single_comparison,
            "MemberAccess": _plain_operand,
            "Integer": _integer,
            "String": _string,
        }
    )
    return mm


@language("bfsl", "*.bfsl")
def bfsl_language():
    """BFSL (Binary Format Specification Language)"""
    return metamodel()
