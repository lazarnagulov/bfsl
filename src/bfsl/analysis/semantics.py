"""Results of semantic analysis, shared by the analysis passes and the code generator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from bfsl.diagnostics import Diagnostic, Severity
from bfsl.ir import Expr, Module, Node

if TYPE_CHECKING:
    from bfsl.analysis.types import SemType

Value = int | bool | bytes
"""A compile-time value: an integer (also for enum values), a boolean or a byte sequence."""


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
