"""Built-in functions of BFSL expressions (language design, appendix A.3).

Each built-in is described once, in :data:`FUNCTIONS`: what its parameters accept, its result
type, the phase in which its value is known and, for functions that are evaluated at compile
time, how to compute it. Type checking and constant evaluation are driven by this table, so a
new built-in, with any number of parameters, is added by adding an entry here.
"""

from __future__ import annotations

import enum
import re
from collections.abc import Callable
from dataclasses import dataclass

from bfsl.analysis.semantics import BOOL, BYTES, INT, SemType, Value


class Param(enum.Enum):
    """What a parameter of a built-in accepts. The value is used in diagnostics."""

    STRING = "a string literal"
    INTEGER = "an integer"
    TYPE = "a type name or Self"
    FIELD = "a field of the enclosing struct or format"
    SEQUENCE = "an array or bytes field"


class Phase(enum.Enum):
    """When the value of a call is known."""

    COMPILE = enum.auto()
    """When the specification is compiled; computed by constant evaluation."""
    LAYOUT = enum.auto()
    """After layout analysis; can only be used in an ``assert``."""
    RUNTIME = enum.auto()
    """When parsing; cannot be used in an ``assert``."""


class InvalidArgument(ValueError):
    """An argument that a compile-time function rejects, reported as ``sema.<code>``."""

    def __init__(self, code: str, message: str, index: int = 0) -> None:
        super().__init__(message)
        self.code = code
        self.index = index  # the argument the diagnostic points at


@dataclass(frozen=True)
class Function:
    params: tuple[Param, ...]
    result: SemType
    phase: Phase
    evaluate: Callable[..., Value] | None = None
    """For :attr:`Phase.COMPILE`: computes the value from the arguments (the text of a
    :attr:`Param.STRING` argument, the value of a :attr:`Param.INTEGER` argument). It may
    raise :class:`InvalidArgument`."""

    @property
    def arity(self) -> int:
        return len(self.params)


_HEX = re.compile(r"(?:[0-9A-Fa-f]{2})*")


def decode_hex(text: str) -> bytes:
    digits = re.sub(r"\s+", "", text)
    if not _HEX.fullmatch(digits):
        raise InvalidArgument("invalid-literal", f'hex("{text}") must contain pairs of hexadecimal digits')
    return bytes.fromhex(digits)


def decode_ascii(text: str) -> bytes:
    if not all(0x20 <= ord(char) <= 0x7E for char in text):
        raise InvalidArgument(
            "invalid-literal", f'ascii("{text}") must contain only printable ASCII characters'
        )
    return text.encode("ascii")


def zeros(count: int) -> bytes:
    if count < 0:
        raise InvalidArgument("negative-count", "zeros needs a count that is not negative")
    return bytes(count)


FUNCTIONS: dict[str, Function] = {
    "hex": Function((Param.STRING,), BYTES, Phase.COMPILE, decode_hex),
    "ascii": Function((Param.STRING,), BYTES, Phase.COMPILE, decode_ascii),
    "zeros": Function((Param.INTEGER,), BYTES, Phase.COMPILE, zeros),
    "size_of": Function((Param.TYPE,), INT, Phase.LAYOUT),
    "offset_of": Function((Param.FIELD,), INT, Phase.LAYOUT),
    "len": Function((Param.SEQUENCE,), INT, Phase.RUNTIME),
    "present": Function((Param.FIELD,), BOOL, Phase.RUNTIME),
}
