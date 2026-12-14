"""Structural invariants of the IR.

Every frontend adapter must produce IR that satisfies these rules; the pipeline checks them
before running semantic analysis, so the analysis passes can rely on them. They cover what
the textual grammar already guarantees, so a violation from the text frontend is a bug in
the adapter. The UML frontend can hand in models that break them, and gets diagnostics.

``ir.node-type``
    Every attribute holds a value of its annotated type: ``StructDecl.members`` only holds
    ``Field`` and ``Padding`` nodes, ``Field.type`` is a ``TypeRef``, operators are
    ``BinaryOp``/``UnaryOp`` values, and so on. The root is a ``Module``.
``ir.missing-location``
    Every node has a source location.
``ir.shared-node``
    The IR is a tree: a node is the child of exactly one parent. (``target`` links of
    resolved references are not children.)
``ir.invalid-name``
    Declared and referenced names are identifiers: letters, digits and underscores, not
    starting with a digit (so never with ``$``).
``ir.modifier-conflict``
    A field does not combine clauses that the language does not allow together (language
    design, sections 4.2, 5.3 and 8): ``expect`` with ``where``; ``while``/``until`` with
    ``expect``, ``where``, ``switch`` or ``using``; ``switch`` with ``expect``, ``where`` or
    ``using``; ``using`` with ``expect``, ``where`` or ``size``. A bitfield member does not
    combine ``expect`` with ``where``.
``ir.size-not-allowed``
    ``size`` is not used on an integer or ``bytes`` field, whose length is already given by
    its type (section 4.7). Enum and bitfield fields are checked by semantic analysis, which
    knows what a named type refers to.
``ir.empty-switch``
    A ``switch`` has at least one case; ``default`` alone does not select anything.
``ir.empty-covers``
    A checksum covers at least one field.
``ir.repeat-array``
    A field has ``while``/``until`` exactly when its type is an array without a count
    (``T[]``), and an array without a count appears nowhere else.
``ir.array-element``
    Array elements are an integer type or a named type (no arrays of arrays or of ``bytes``).
``ir.string-literal``
    A string literal only appears as an argument of ``hex`` or ``ascii``.
``ir.format-endian``
    A ``format`` declares its endianness: it is parsed on its own, so there is no enclosing
    context to inherit the byte order from.
``ir.const-type``
    A constant has a primitive type, an integer or ``bytes``: there are no compile-time
    arrays or structs.
``ir.bitfield-storage``
    The storage of a bitfield is an unsigned integer type (section 3.6).

Rules that need name lookup or types (unresolved names, duplicates, type compatibility,
bitfield widths, ``size`` on an enum or bitfield field, ``switch`` on a non-union field, where
``$remaining`` may appear, ...) belong to semantic analysis, not to these invariants.
"""

from __future__ import annotations

import functools
import re
import types
import typing
from dataclasses import fields
from typing import Any

from bfsl.diagnostics import Diagnostic
from bfsl.ir.location import SourceLocation
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BitfieldMember,
    BytesType,
    Call,
    Checksum,
    ConstDecl,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    Module,
    NamedType,
    Node,
    StringLiteral,
    Switch,
    TypeRef,
    children,
)

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

_STRING_FUNCTIONS = ("hex", "ascii")

# Field clauses that cannot be combined, by attribute name, with the keyword shown to users.
_CLAUSE_KEYWORDS = {
    "expect": "expect",
    "where": "where",
    "size": "size",
    "switch": "switch",
    "repeat": "while/until",
    "checksum": "using",
}
_FIELD_CONFLICTS = [
    ("expect", "where"),
    ("repeat", "expect"),
    ("repeat", "where"),
    ("repeat", "switch"),
    ("repeat", "checksum"),
    ("switch", "expect"),
    ("switch", "where"),
    ("switch", "checksum"),
    ("checksum", "expect"),
    ("checksum", "where"),
    ("checksum", "size"),
]


def check_invariants(module: Module) -> list[Diagnostic]:
    """Check the structural invariants of an IR tree; return one diagnostic per violation."""
    checker = _Checker()
    if not isinstance(module, Module):
        checker.report(None, "ir.node-type", f"the IR root must be a Module, got {type(module).__name__}")
    else:
        checker.visit(module, None, None)
    return checker.diagnostics


class _Checker:
    def __init__(self) -> None:
        self.diagnostics: list[Diagnostic] = []
        self.seen: set[int] = set()

    def report(self, location: SourceLocation | None, code: str, message: str) -> None:
        self.diagnostics.append(Diagnostic.error(message, location, code))

    def visit(self, node: Node, parent: Node | None, inherited: SourceLocation | None) -> None:
        kind = type(node).__name__
        location = node.loc if isinstance(node.loc, SourceLocation) else inherited

        if id(node) in self.seen:
            self.report(location, "ir.shared-node", f"{kind} node is a child of more than one parent")
            return
        self.seen.add(id(node))

        if node.loc is None:
            self.report(location, "ir.missing-location", f"{kind} node has no source location")

        hints = _type_hints(type(node))
        for f in fields(node):
            value = getattr(node, f.name)
            hint = hints[f.name]
            if not _matches(value, hint):
                self.report(
                    location,
                    "ir.node-type",
                    f"{kind}.{f.name} must be {_describe(hint)}, got {_describe_value(value)}",
                )

        for attribute in ("name", "function", "member"):
            name = getattr(node, attribute, None)
            if isinstance(name, str) and not _IDENTIFIER.fullmatch(name):
                self.report(location, "ir.invalid-name", f"{kind}.{attribute} {name!r} is not a valid name")

        match node:
            case Field():
                self.check_field(node, location)
            case BitfieldMember(expect=Node(), where=Node()):
                self.report(
                    location,
                    "ir.modifier-conflict",
                    f"bitfield member '{node.name}' cannot combine `expect` and `where`",
                )
            case ArrayType():
                self.check_array(node, parent, location)
            case StringLiteral() if not (isinstance(parent, Call) and parent.function in _STRING_FUNCTIONS):
                self.report(
                    location,
                    "ir.string-literal",
                    "a string literal is only allowed as the argument of hex or ascii",
                )
            case Switch(cases=[]):
                self.report(location, "ir.empty-switch", "a `switch` needs at least one case")
            case Checksum(covers=[]):
                self.report(location, "ir.empty-covers", "a checksum must cover at least one field")
            case FormatDecl(endian=None):
                self.report(location, "ir.format-endian", f"format '{node.name}' must declare `endian`")
            case ConstDecl(type=TypeRef() as const_type) if not isinstance(const_type, (IntType, BytesType)):
                self.report(
                    location, "ir.const-type", f"constant '{node.name}' must have an integer or `bytes` type"
                )
            case BitfieldDecl(storage=IntKind() as storage) if storage.signed:
                self.report(
                    location, "ir.bitfield-storage", f"bitfield '{node.name}' must have unsigned storage"
                )

        for child in children(node):
            self.visit(child, node, location)

    def check_field(self, node: Field, location: SourceLocation | None) -> None:
        for a, b in _FIELD_CONFLICTS:
            if getattr(node, a) is not None and getattr(node, b) is not None:
                self.report(
                    location,
                    "ir.modifier-conflict",
                    f"field '{node.name}' cannot combine `{_CLAUSE_KEYWORDS[a]}` and `{_CLAUSE_KEYWORDS[b]}`",
                )
        if node.size is not None and isinstance(node.type, (IntType, BytesType)):
            kind = "an integer" if isinstance(node.type, IntType) else "a `bytes`"
            self.report(
                location,
                "ir.size-not-allowed",
                f"field '{node.name}' cannot have `size`: the length of {kind} field is given by its type",
            )
        open_array = isinstance(node.type, ArrayType) and node.type.count is None
        if node.repeat is not None and not open_array:
            self.report(
                location,
                "ir.repeat-array",
                f"field '{node.name}' uses `while`/`until`, so its type must be an array without a count",
            )
        if open_array and node.repeat is None:
            self.report(
                location,
                "ir.repeat-array",
                f"field '{node.name}' is an array without a count, so it needs `while` or `until`",
            )

    def check_array(self, node: ArrayType, parent: Node | None, location: SourceLocation | None) -> None:
        if node.count is None and not (isinstance(parent, Field) and parent.type is node):
            self.report(
                location, "ir.repeat-array", "an array without a count is only allowed as the type of a field"
            )
        # A non-TypeRef element is already reported as ir.node-type.
        if isinstance(node.element, TypeRef) and not isinstance(node.element, (IntType, NamedType)):
            self.report(
                location, "ir.array-element", "array elements must be an integer type or a named type"
            )


@functools.cache
def _type_hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _matches(value: Any, hint: Any) -> bool:
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        return any(_matches(value, option) for option in typing.get_args(hint))
    if origin is list:
        (item,) = typing.get_args(hint)
        return isinstance(value, list) and all(_matches(element, item) for element in value)
    if hint is type(None):
        return value is None
    if hint is Any:
        return True
    if hint is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, hint)


def _describe(hint: Any) -> str:
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        return " | ".join(_describe(option) for option in typing.get_args(hint))
    if origin is list:
        return f"list[{_describe(typing.get_args(hint)[0])}]"
    if hint is type(None):
        return "None"
    return getattr(hint, "__name__", str(hint))


def _describe_value(value: Any) -> str:
    if isinstance(value, list):
        wrong = sorted({type(item).__name__ for item in value})
        return f"a list containing {', '.join(wrong)}"
    return "None" if value is None else type(value).__name__
