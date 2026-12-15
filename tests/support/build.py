"""Short builders for writing IR by hand in tests, until the frontends exist.

Wherever an expression is expected, an ``int`` becomes an :class:`IntLiteral`, ``bytes`` a
:class:`BytesLiteral` and a ``str`` a :class:`Name`. Wherever a type is expected, ``"u8"``
etc. become an :class:`IntType` and any other ``str`` a :class:`NamedType`.
"""

from typing import Any, cast

from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitfieldMember,
    BitOrder,
    Builtin,
    BuiltinValue,
    BytesLiteral,
    BytesType,
    Call,
    Checksum,
    ConstDecl,
    Endian,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    MemberAccess,
    Module,
    Name,
    NamedType,
    Node,
    Padding,
    Ref,
    Repeat,
    RepeatKind,
    SelfRef,
    SourceLocation,
    StringLiteral,
    StructDecl,
    Switch,
    SwitchCase,
    TypeRef,
    Unary,
    UnaryOp,
    UnionAlternative,
    UnionDecl,
    walk,
)

_INT_KINDS = {kind.value: kind for kind in IntKind}


def located(root: Node, file: str = "test.bfsl") -> Node:
    """Give every node without a location a distinct one (line = position in walk order)."""
    for line, node in enumerate(walk(root), start=1):
        if node.loc is None:
            node.loc = SourceLocation(file, line, 1)
    return root


# --- expressions ---


def ex(value) -> Expr:
    if isinstance(value, Expr):
        return value
    if isinstance(value, bool):
        raise TypeError("use a comparison, BFSL has no boolean literals")
    if isinstance(value, int):
        return IntLiteral(value=value)
    if isinstance(value, bytes):
        return BytesLiteral(value=value)
    if isinstance(value, str):
        return Name(name=value)
    raise TypeError(f"cannot turn {value!r} into an expression")


def op(left, symbol: str, right) -> Binary:
    return Binary(op=BinaryOp(symbol), left=ex(left), right=ex(right))


def unary(symbol: str, operand) -> Unary:
    return Unary(op=UnaryOp(symbol), operand=ex(operand))


def dot(operand, member: str) -> MemberAccess:
    return MemberAccess(operand=ex(operand), member=member)


def call(function: str, *args) -> Call:
    return Call(function=function, args=[ex(arg) for arg in args])


def string(text: str) -> StringLiteral:
    return StringLiteral(value=text)


def hex_(text: str) -> Call:
    return call("hex", string(text))


def ascii_(text: str) -> Call:
    return call("ascii", string(text))


def value() -> Builtin:
    return Builtin(value=BuiltinValue.VALUE)


def remaining() -> Builtin:
    return Builtin(value=BuiltinValue.REMAINING)


def last() -> Builtin:
    return Builtin(value=BuiltinValue.LAST)


def self_() -> SelfRef:
    return SelfRef()


# --- types ---


def ty(spec) -> TypeRef:
    if isinstance(spec, TypeRef):
        return spec
    if spec in _INT_KINDS:
        return IntType(kind=_INT_KINDS[spec])
    return NamedType(name=spec)


def bytes_(length) -> BytesType:
    return BytesType(length=ex(length))


def array(element, count=None) -> ArrayType:
    return ArrayType(element=ty(element), count=None if count is None else ex(count))


# --- fields ---


def field(name: str, type_, *, size=None, endian=None, expect=None, where=None, if_=None, **clauses) -> Field:
    return Field(
        name=name,
        type=ty(type_),
        size=None if size is None else ex(size),
        endian=None if endian is None else Endian(endian),
        expect=None if expect is None else ex(expect),
        where=None if where is None else ex(where),
        condition=None if if_ is None else ex(if_),
        **clauses,
    )


def switch(discriminant, cases: list[tuple], default: str | None = None) -> Switch:
    return Switch(
        discriminant=ex(discriminant),
        cases=[SwitchCase(value=ex(case), alternative=Ref(name=alternative)) for case, alternative in cases],
        default=None if default is None else Ref(name=default),
    )


def while_(condition) -> Repeat:
    return Repeat(kind=RepeatKind.WHILE, condition=ex(condition))


def until(condition) -> Repeat:
    return Repeat(kind=RepeatKind.UNTIL, condition=ex(condition))


def using(algorithm: str, *covers: str) -> Checksum:
    return Checksum(algorithm=algorithm, covers=[Ref(name=name) for name in covers])


def pad(size, if_=None) -> Padding:
    return Padding(size=ex(size), condition=None if if_ is None else ex(if_))


# --- declarations ---


def const(name: str, type_, value_) -> ConstDecl:
    return ConstDecl(name=name, type=ty(type_), value=ex(value_))


def enum(name: str, underlying: str, members: dict, open: bool = False) -> EnumDecl:
    return EnumDecl(
        name=name,
        underlying=_INT_KINDS[underlying],
        open=open,
        members=[EnumMember(name=key, value=ex(v)) for key, v in members.items()],
    )


def bit(name: str, width, expect=None, where=None) -> BitfieldMember:
    return BitfieldMember(
        name=name,
        width=ex(width),
        expect=None if expect is None else ex(expect),
        where=None if where is None else ex(where),
    )


def bitfield(name: str, storage: str, *members: BitfieldMember, order: str = "msb_first") -> BitfieldDecl:
    return BitfieldDecl(
        name=name, storage=_INT_KINDS[storage], bit_order=BitOrder(order), members=list(members)
    )


def struct(name: str, *members, endian=None, validate=(), asserts=()) -> StructDecl:
    return StructDecl(
        name=name,
        endian=None if endian is None else Endian(endian),
        members=list(members),
        validations=[ex(e) for e in validate],
        assertions=[ex(e) for e in asserts],
    )


def format_(name: str, *members, endian=None, validate=(), asserts=()) -> FormatDecl:
    return FormatDecl(
        name=name,
        endian=None if endian is None else Endian(endian),
        members=list(members),
        validations=[ex(e) for e in validate],
        assertions=[ex(e) for e in asserts],
    )


def union(name: str, **alternatives) -> UnionDecl:
    return UnionDecl(
        name=name,
        alternatives=[UnionAlternative(name=key, type=ty(spec)) for key, spec in alternatives.items()],
    )


def module(*declarations, file: str = "test.bfsl") -> Module:
    return cast(Module, located(Module(declarations=list(declarations)), file))


def decls(m: Module) -> list[Any]:
    """The declarations of ``m``, loosely typed so tests can reach into them without casts."""
    return list(m.declarations)
