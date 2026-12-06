"""IR node classes.

The IR is the contract between the frontends (textX, UML/XMI) and the rest of the toolchain
(semantic analysis, layout analysis, code generation). It follows these rules:

- It does not depend on textX or UML classes. Adapters build it from plain values.
- It does not assume a target language. Names are kept as written, and there are no C types,
  struct packing or alignment.
- Every node has a ``loc`` (:class:`SourceLocation`) so diagnostics can point at the source.
- References are kept by name. A :class:`Ref` (and the :class:`Name` expression, which is a
  ``Ref``) has a ``target`` slot that name resolution fills in; adapters leave it ``None``.
- It is normalized: the same specification written as text or as UML gives the same IR.
  In particular, an ``if`` block is not a node: each field inside it gets the block's
  condition in :attr:`Field.condition` (UML stores conditions per field too).
- Declared endianness is kept as written (``None`` = inherit). Which byte order a field
  actually uses depends on where its declaration is used, which is decided during analysis.
- ``hex(...)``, ``ascii(...)`` and other built-in calls are kept as :class:`Call` nodes;
  constant evaluation can replace them with literals such as :class:`BytesLiteral`.

Nodes compare by identity, so passes can use them as dictionary keys. Use :func:`equivalent`
(or :func:`dump`) to compare two IRs by structure, ignoring source locations.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, fields
from typing import Any, Iterator

from bfsl.ir.location import SourceLocation

_node = dataclass(eq=False, kw_only=True)


def _link() -> Any:
    """A field that points at another node elsewhere in the tree (not a child)."""
    return field(default=None, repr=False, metadata={"link": True})


# --- Enumerations ---------------------------------------------------------------------------


class IntKind(enum.StrEnum):
    U8 = "u8"
    U16 = "u16"
    U32 = "u32"
    U64 = "u64"
    I8 = "i8"
    I16 = "i16"
    I32 = "i32"
    I64 = "i64"

    @property
    def signed(self) -> bool:
        return self.value.startswith("i")

    @property
    def bits(self) -> int:
        return int(self.value[1:])

    @property
    def size(self) -> int:
        """Size in bytes."""
        return self.bits // 8


class Endian(enum.StrEnum):
    LITTLE = "little"
    BIG = "big"


class BitOrder(enum.StrEnum):
    MSB_FIRST = "msb_first"
    LSB_FIRST = "lsb_first"


class RepeatKind(enum.StrEnum):
    WHILE = "while"
    UNTIL = "until"


class UnaryOp(enum.StrEnum):
    NOT = "!"
    BIT_NOT = "~"
    NEG = "-"


class BinaryOp(enum.StrEnum):
    MUL = "*"
    DIV = "/"
    MOD = "%"
    ADD = "+"
    SUB = "-"
    SHL = "<<"
    SHR = ">>"
    BIT_AND = "&"
    BIT_XOR = "^"
    BIT_OR = "|"
    EQ = "=="
    NE = "!="
    LT = "<"
    GT = ">"
    LE = "<="
    GE = ">="
    AND = "&&"
    OR = "||"


class BuiltinValue(enum.StrEnum):
    VALUE = "$value"
    REMAINING = "$remaining"
    LAST = "$last"


# --- Base classes ---------------------------------------------------------------------------


@_node
class Node:
    loc: SourceLocation | None = None


@_node
class Expr(Node):
    """Base class of expressions."""


@_node
class TypeRef(Node):
    """Base class of the type written for a field, constant or union alternative."""


@_node
class Decl(Node):
    """Base class of top-level declarations."""

    name: str


@_node
class Ref(Node):
    """A reference by name. ``target`` is the referenced node, filled in by name resolution."""

    name: str
    target: Node | None = _link()


# --- Expressions ----------------------------------------------------------------------------


@_node
class IntLiteral(Expr):
    value: int


@_node
class StringLiteral(Expr):
    """A string; only valid as the argument of ``hex`` or ``ascii``."""

    value: str


@_node
class BytesLiteral(Expr):
    """A constant byte sequence, for example the result of evaluating ``hex("BF 01")``."""

    value: bytes


@_node
class Name(Ref, Expr):
    """A name used in an expression: a field, constant, enum member or type."""


@_node
class MemberAccess(Expr):
    """``operand.member``, for example ``flags.ack``, ``$last.kind`` or ``OptionKind.END``."""

    operand: Expr
    member: str
    target: Node | None = _link()


@_node
class Builtin(Expr):
    """A built-in value: ``$value``, ``$remaining`` or ``$last``."""

    value: BuiltinValue


@_node
class SelfRef(Expr):
    """``Self``, the enclosing declaration, as in ``size_of(Self)``."""


@_node
class Unary(Expr):
    op: UnaryOp
    operand: Expr


@_node
class Binary(Expr):
    op: BinaryOp
    left: Expr
    right: Expr


@_node
class Call(Expr):
    """A built-in function call: ``hex``, ``ascii``, ``zeros``, ``size_of``, ``offset_of``, ``len``, ``present``."""

    function: str
    args: list[Expr] = field(default_factory=list)


# --- Types ----------------------------------------------------------------------------------


@_node
class IntType(TypeRef):
    kind: IntKind


@_node
class BytesType(TypeRef):
    """``bytes[length]``; ``bytes[$remaining]`` has a :class:`Builtin` length."""

    length: Expr


@_node
class NamedType(Ref, TypeRef):
    """A declared type used by name: an enum, bitfield, struct or union."""


@_node
class ArrayType(TypeRef):
    """``element[count]``, or ``element[]`` (``count`` is ``None``) for a field with ``while``/``until``."""

    element: TypeRef
    count: Expr | None = None


# --- Fields ---------------------------------------------------------------------------------


@_node
class SwitchCase(Node):
    value: Expr
    alternative: Ref


@_node
class Switch(Node):
    """``switch discriminant { value => alternative; ... default => alternative; }``."""

    discriminant: Expr
    cases: list[SwitchCase] = field(default_factory=list)
    default: Ref | None = None


@_node
class Repeat(Node):
    """``while condition`` or ``until condition`` on a field of type ``element[]``."""

    kind: RepeatKind
    condition: Expr


@_node
class Checksum(Node):
    """``using algorithm { covers = [...]; }``."""

    algorithm: str
    covers: list[Ref] = field(default_factory=list)


@_node
class Field(Node):
    """A field of a struct or format, with all of its clauses.

    ``condition`` is the condition of the ``if`` block the field is in, or ``None``.
    """

    name: str
    type: TypeRef
    size: Expr | None = None
    endian: Endian | None = None
    expect: Expr | None = None
    where: Expr | None = None
    switch: Switch | None = None
    repeat: Repeat | None = None
    checksum: Checksum | None = None
    condition: Expr | None = None


@_node
class Padding(Node):
    """``pad[size]``: bytes that are skipped."""

    size: Expr


# --- Declarations ---------------------------------------------------------------------------


@_node
class ConstDecl(Decl):
    type: TypeRef
    value: Expr


@_node
class EnumMember(Node):
    name: str
    value: Expr


@_node
class EnumDecl(Decl):
    underlying: IntKind
    open: bool = False
    members: list[EnumMember] = field(default_factory=list)


@_node
class BitfieldMember(Node):
    """``name: bits[width]``, optionally with ``expect`` or ``where``."""

    name: str
    width: Expr
    expect: Expr | None = None
    where: Expr | None = None


@_node
class BitfieldDecl(Decl):
    storage: IntKind
    bit_order: BitOrder
    members: list[BitfieldMember] = field(default_factory=list)


@_node
class CompositeDecl(Decl):
    """Common part of ``struct`` and ``format``.

    ``validations`` holds the expressions of the ``validate`` block, ``assertions`` the
    expressions of the ``assert`` statements, both in source order.
    """

    endian: Endian | None = None
    members: list[Field | Padding] = field(default_factory=list)
    validations: list[Expr] = field(default_factory=list)
    assertions: list[Expr] = field(default_factory=list)


@_node
class StructDecl(CompositeDecl):
    pass


@_node
class FormatDecl(CompositeDecl):
    """A top-level format: a parsing entry point. It cannot be used as a field type."""


@_node
class UnionAlternative(Node):
    name: str
    type: TypeRef


@_node
class UnionDecl(Decl):
    alternatives: list[UnionAlternative] = field(default_factory=list)


@_node
class Module(Node):
    """A whole specification: its declarations in source order."""

    declarations: list[Decl] = field(default_factory=list)


# --- Traversal and comparison ---------------------------------------------------------------


def children(node: Node) -> Iterator[Node]:
    """The direct child nodes of ``node`` in field order (``target`` links are not children)."""
    for f in fields(node):
        if f.metadata.get("link"):
            continue
        value = getattr(node, f.name)
        if isinstance(value, Node):
            yield value
        elif isinstance(value, list):
            yield from (item for item in value if isinstance(item, Node))


def walk(node: Node) -> Iterator[Node]:
    """``node`` and all of its descendants, depth-first in source order."""
    yield node
    for child in children(node):
        yield from walk(child)


def dump(value: Any) -> Any:
    """A plain-data view of an IR tree without source locations or resolved targets.

    Enum values become their source spelling. Useful for comparing IRs and in test failures.
    """
    match value:
        case Node():
            data: dict[str, Any] = {"node": type(value).__name__}
            for f in fields(value):
                if f.name != "loc" and not f.metadata.get("link"):
                    data[f.name] = dump(getattr(value, f.name))
            return data
        case list():
            return [dump(item) for item in value]
        case enum.Enum():
            return value.value
        case _:
            return value


def equivalent(a: Node, b: Node) -> bool:
    """Whether two IR trees have the same structure and values, ignoring source locations."""
    return dump(a) == dump(b)
