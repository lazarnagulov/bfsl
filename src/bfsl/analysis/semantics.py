"""Results of semantic analysis, shared by the analysis passes and the code generator."""

from __future__ import annotations

from dataclasses import dataclass, field

from bfsl.diagnostics import Diagnostic, Severity
from bfsl.ir import BitfieldDecl, Decl, EnumDecl, Expr, Module, Node, StructDecl, UnionDecl

Value = int | bool | bytes
"""A compile-time value: an integer (also for enum values), a boolean or a byte sequence."""


# --- Semantic types -------------------------------------------------------------------------


class SemType:
    """The type of a value in an expression."""


@dataclass(frozen=True)
class _Simple(SemType):
    label: str

    def __str__(self) -> str:
        return self.label


INT = _Simple("integer")
BOOL = _Simple("boolean")
BYTES = _Simple("bytes")
ERROR = _Simple("<error>")
"""The type of an expression that already has an error; it is compatible with everything, so
one mistake does not cause a cascade of diagnostics."""


@dataclass(frozen=True)
class DeclType(SemType):
    """A value of a declared type."""

    decl: Decl

    def __str__(self) -> str:
        kind = {EnumDecl: "enum", BitfieldDecl: "bitfield", StructDecl: "struct", UnionDecl: "union"}
        return f"{kind.get(type(self.decl), 'type')} {self.decl.name}"


@dataclass(frozen=True)
class EnumType(DeclType):
    decl: EnumDecl


@dataclass(frozen=True)
class BitfieldType(DeclType):
    decl: BitfieldDecl


@dataclass(frozen=True)
class StructType(DeclType):
    decl: StructDecl


@dataclass(frozen=True)
class UnionType(DeclType):
    decl: UnionDecl


@dataclass(frozen=True)
class TypeName(SemType):
    """A type name used in an expression, as in ``size_of(Header)`` or ``OptionKind.END``."""

    decl: Decl

    def __str__(self) -> str:
        return f"type name '{self.decl.name}'"


@dataclass(frozen=True)
class ArrayOf(SemType):
    element: SemType

    def __str__(self) -> str:
        return f"array of {self.element}"


# --- Analysis results -----------------------------------------------------------------------


@dataclass(eq=False)
class Semantics:
    """What the analysis passes know about a module.

    Name resolution also fills in the ``target`` of every reference in the IR itself.

    - ``owner`` maps a field, enum member, bitfield member or union alternative to the
      declaration that contains it.
    - ``types`` maps every checked expression to its semantic type.
    - ``values`` maps constants, enum members and constant expressions to their value.
    """

    module: Module
    diagnostics: list[Diagnostic] = field(default_factory=list)
    owner: dict[Node, Node] = field(default_factory=dict)
    types: dict[Expr, SemType] = field(default_factory=dict)
    values: dict[Node, Value] = field(default_factory=dict)

    def error(self, node: Node, code: str, message: str) -> None:
        self.diagnostics.append(Diagnostic.error(message, node.loc, f"sema.{code}"))

    def value_of(self, node: Node) -> Value | None:
        """The value of a constant, enum member or constant expression, or ``None``."""
        return self.values.get(node)

    @property
    def has_errors(self) -> bool:
        return any(d.severity is Severity.ERROR for d in self.diagnostics)
