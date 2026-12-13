import os

from textx import language, metamodel_from_file

__version__ = "0.1.0.dev"

_EXPRESSION_LEVELS = (
    "Or",
    "And",
    "Comparison",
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


def _plain_operand(access):
    """Replace a member access without members with its operand."""
    if not access.members:
        return access.operand
    return None


def _integer(text):
    return int(text, 16) if text[:2].lower() == "0x" else int(text)


def _string(text):
    return text[1:-1]


@language("bfsl", "*.bfsl")
def bfsl_language():
    "BFSL (Binary Format Specification Language)"
    current_dir = os.path.dirname(__file__)
    mm = metamodel_from_file(os.path.join(current_dir, "bfsl.tx"), autokwd=True)
    mm.register_obj_processors(
        {
            **dict.fromkeys(_EXPRESSION_LEVELS, _single_operand),
            "MemberAccess": _plain_operand,
            "Integer": _integer,
            "String": _string,
        }
    )
    return mm
