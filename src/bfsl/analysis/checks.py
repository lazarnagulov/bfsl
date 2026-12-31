"""Semantic checks: field constraints, enums, switch mappings, modifier combinations.

Runs after name resolution, type checking and constant evaluation, and checks the rules that
need what they found (resolved names, types and constant values). Each problem is reported
once, at the node it is about. Values that an earlier pass could not determine (because of an
error it already reported, or because they depend on parsed data) are not checked again.

Enums (language design, section 3.4)

``sema.out-of-range``
    A member value does not fit the underlying type.
``sema.duplicate-value``
    Two members have the same value, so a decoded value would have two names.

Unions and ``switch`` (section 3.5)

``sema.switch-not-union``
    A field with ``switch`` does not have a union type.
``sema.union-needs-switch``
    A union is used where no ``switch`` selects the alternative: as the type of a field without
    ``switch``, as an array element or as a union alternative.
``sema.type-mismatch``
    The discriminant is not an integer, an enum or ``bytes``.
``sema.duplicate-case``
    Two cases have the same value.
``sema.out-of-range``, ``sema.length-mismatch``
    A case value can never match the discriminant field: it does not fit its integer type or
    bitfield member, or it has a different length than its ``bytes`` type.

Field constraints and modifiers (sections 4.1, 4.2, 4.4, 4.7, 5.3 and 8)

``sema.out-of-range``, ``sema.length-mismatch``
    An ``expect`` value does not fit the field's integer type, its ``bits[N]`` width, or has a
    different length than its ``bytes`` type.
``sema.endian-not-applicable``
    ``endian`` on a ``bytes`` field: raw byte sequences have no byte order.
``sema.size-not-allowed``
    ``size`` on an enum or bitfield field, whose length is given by its type. (On integer and
    ``bytes`` fields this is the structural invariant ``ir.size-not-allowed``.)
``sema.checksum-type``
    A checksum field does not have the integer type of its algorithm (``u32`` for ``crc32``).
``sema.remaining-not-last``
    A field that consumes the remaining bytes of its region (``bytes[$remaining]``, or a type
    that ends with it) without a ``size`` is followed by another field or padding.

Bitfield member widths are checked against the storage unit by layout analysis
(``layout.bitfield-*``), which computes the bit positions.
"""

from __future__ import annotations

from bfsl.analysis.constants import int_range
from bfsl.analysis.resolve import CHECKSUM_ALGORITHMS, describe
from bfsl.analysis.semantics import BYTES, ERROR, INT, EnumType, Semantics, Value
from bfsl.ir import (
    ArrayType,
    BitfieldDecl,
    BitfieldMember,
    Builtin,
    BuiltinValue,
    BytesType,
    CompositeDecl,
    Decl,
    EnumDecl,
    Expr,
    Field,
    IntType,
    MemberAccess,
    Name,
    NamedType,
    Node,
    StructDecl,
    Switch,
    TypeRef,
    UnionDecl,
)


def check_semantics(sema: Semantics) -> None:
    _Checker(sema).run()


class _Checker:
    def __init__(self, sema: Semantics) -> None:
        self.sema = sema
        self.rest: dict[Decl, bool] = {}  # declarations that consume the remaining bytes

    def run(self) -> None:
        for decl in self.sema.module.declarations:
            match decl:
                case EnumDecl():
                    self.enum(decl)
                case BitfieldDecl():
                    self.bitfield(decl)
                case CompositeDecl():
                    self.composite(decl)
                case UnionDecl():
                    for alternative in decl.alternatives:
                        if _union_of(alternative.type) is not None:
                            self.sema.error(
                                alternative.type,
                                "union-needs-switch",
                                f"alternative '{alternative.name}' of union '{decl.name}' cannot be a union: "
                                "only a field with `switch` selects an alternative",
                            )
                        self.array_element(alternative.type, f"alternative '{alternative.name}'")

    # --- declarations ---

    def enum(self, decl: EnumDecl) -> None:
        seen: dict[int, str] = {}
        for member in decl.members:
            value = self.integer(member)
            if value is None or self.sema.types.get(member.value) != INT:
                continue  # not evaluated, or not an integer: already reported
            if value not in int_range(decl.underlying):
                self.sema.error(
                    member.value,
                    "out-of-range",
                    f"{value} does not fit in {decl.underlying.value} (member '{member.name}' of enum "
                    f"'{decl.name}')",
                )
            elif value in seen:
                self.sema.error(
                    member.value,
                    "duplicate-value",
                    f"'{member.name}' has the same value as '{seen[value]}' ({value}) in enum '{decl.name}'",
                )
            else:
                seen[value] = member.name

    def bitfield(self, decl: BitfieldDecl) -> None:
        for member in decl.members:
            if member.expect is None:
                continue
            problem = self.mismatch(member, self.sema.value_of(member.expect))
            if problem is not None:
                code, message = problem
                self.sema.error(member.expect, code, f"{message} (expected value of '{member.name}')")

    def composite(self, decl: CompositeDecl) -> None:
        for member in decl.members:
            if isinstance(member, Field):
                self.field(member)
        for index, member in enumerate(decl.members[:-1]):
            if isinstance(member, Field) and member.size is None and self.consumes_rest(member.type):
                following = decl.members[index + 1]
                after = f"field '{following.name}'" if isinstance(following, Field) else "padding"
                self.sema.error(
                    member,
                    "remaining-not-last",
                    f"field '{member.name}' consumes the remaining bytes of its region, so it must be the "
                    f"last field of '{decl.name}', but {after} follows it (give it a `size` to bound it)",
                )
                break

    # --- fields ---

    def field(self, node: Field) -> None:
        target = node.type.target if isinstance(node.type, NamedType) else None
        if node.switch is not None:
            self.switch(node, node.switch, target)
        elif isinstance(target, UnionDecl):
            self.sema.error(
                node,
                "union-needs-switch",
                f"field '{node.name}' has union type '{target.name}', so it needs a `switch` to select an "
                "alternative",
            )
        self.array_element(node.type, f"field '{node.name}'")

        if node.size is not None and isinstance(target, (EnumDecl, BitfieldDecl)):
            self.sema.error(
                node.size,
                "size-not-allowed",
                f"`size` cannot be used on field '{node.name}': the length of {describe(target)} is "
                "given by its type",
            )
        if node.endian is not None and isinstance(node.type, BytesType):
            self.sema.error(
                node,
                "endian-not-applicable",
                f"`endian` has no effect on bytes field '{node.name}': raw byte sequences have no byte order",
            )
        if node.expect is not None:
            self.expected_value(node, node.expect)
        if node.checksum is not None:
            self.checksum_type(node, node.checksum.algorithm)

    def array_element(self, type_ref: TypeRef, what: str) -> None:
        if isinstance(type_ref, ArrayType) and _union_of(type_ref.element) is not None:
            self.sema.error(
                type_ref.element,
                "union-needs-switch",
                f"the elements of {what} cannot be a union: "
                "only a field with `switch` selects an alternative",
            )

    def expected_value(self, node: Field, expect: Expr) -> None:
        value = self.sema.value_of(expect)
        problem = self.mismatch(node.type, value)
        if problem is not None:
            code, message = problem
            self.sema.error(expect, code, f"{message} (expected value of '{node.name}')")

    def checksum_type(self, node: Field, algorithm: str) -> None:
        kind = CHECKSUM_ALGORITHMS.get(algorithm)
        if kind is None:
            return  # unknown algorithm; already reported
        if not (isinstance(node.type, IntType) and node.type.kind is kind):
            self.sema.error(
                node.type,
                "checksum-type",
                f"a {algorithm} checksum is stored in a {kind.value} field, so '{node.name}' must have type "
                f"{kind.value}, not {_spelling(node.type)}",
            )

    # --- switch ---

    def switch(self, node: Field, switch: Switch, target: Node | None) -> None:
        if not isinstance(target, UnionDecl):
            if not (isinstance(node.type, NamedType) and target is None):  # unresolved: already reported
                self.sema.error(
                    node.type,
                    "switch-not-union",
                    f"`switch` selects an alternative of a union, but field '{node.name}' has type "
                    f"{_spelling(node.type)}",
                )
            return
        discriminant = self.sema.types.get(switch.discriminant, ERROR)
        if not (discriminant in (INT, BYTES, ERROR) or isinstance(discriminant, EnumType)):
            self.sema.error(
                switch.discriminant,
                "type-mismatch",
                f"a `switch` discriminant must be an integer, an enum or bytes, not {discriminant}",
            )
            return

        discriminant_type = _value_type_ref(switch.discriminant)
        seen: dict[Value, str] = {}
        for case in switch.cases:
            value = self.sema.value_of(case.value)
            if value is None:
                continue
            if value in seen:
                self.sema.error(
                    case.value,
                    "duplicate-case",
                    f"case value {_show(value)} is already selected by the case for '{seen[value]}'",
                )
                continue
            seen[value] = case.alternative.name
            problem = self.mismatch(discriminant_type, value)
            if problem is not None:
                code, message = problem
                self.sema.error(case.value, code, f"{message}, so this case can never match")

    # --- helpers ---

    def mismatch(
        self, type_ref: TypeRef | BitfieldMember | None, value: Value | None
    ) -> tuple[str, str] | None:
        """Why ``value`` can never be a value of ``type_ref``, or ``None``."""
        if value is None or isinstance(value, bool):
            return None
        match type_ref, value:
            case IntType(kind=kind), int() if value not in int_range(kind):
                return "out-of-range", f"{value} does not fit in {kind.value}"
            case BitfieldMember(), int():
                width = self.integer(type_ref.width)
                if width is not None and width > 0 and value not in range(1 << width):
                    return "out-of-range", f"{value} does not fit in bits[{width}]"
            case BytesType(length=length_expr), bytes():
                length = self.integer(length_expr)
                if length is not None and length != len(value):
                    return "length-mismatch", f"{_show(value)} has {len(value)} bytes, not {length}"
        return None

    def consumes_rest(self, type_ref: TypeRef) -> bool:
        """Whether a value of this type extends to the end of the region it is parsed in."""
        match type_ref:
            case BytesType(length=Builtin(value=BuiltinValue.REMAINING)):
                return True
            case ArrayType():
                return self.consumes_rest(type_ref.element)
            case NamedType(target=StructDecl() | UnionDecl() as decl):
                if decl not in self.rest:
                    self.rest[decl] = False  # a recursive type does not consume the rest through itself
                    self.rest[decl] = self.decl_consumes_rest(decl)
                return self.rest[decl]
        return False

    def decl_consumes_rest(self, decl: StructDecl | UnionDecl) -> bool:
        if isinstance(decl, UnionDecl):
            return any(self.consumes_rest(alternative.type) for alternative in decl.alternatives)
        return any(
            isinstance(member, Field) and member.size is None and self.consumes_rest(member.type)
            for member in decl.members
        )

    def integer(self, node: Node | None) -> int | None:
        value = self.sema.value_of(node) if node is not None else None
        return value if isinstance(value, int) and not isinstance(value, bool) else None


def _union_of(type_ref: TypeRef) -> UnionDecl | None:
    match type_ref:
        case NamedType(target=UnionDecl() as decl):
            return decl
    return None


def _value_type_ref(expr: Expr) -> TypeRef | BitfieldMember | None:
    """The declared type of the field or bitfield member that ``expr`` reads, if it reads one."""
    match expr:
        case Name(target=Field() as field):
            return field.type
        case MemberAccess(target=BitfieldMember() as member):
            return member
        case MemberAccess(target=Field() as field):
            return field.type
    return None


def _spelling(type_ref: TypeRef) -> str:
    match type_ref:
        case IntType(kind=kind):
            return kind.value
        case BytesType():
            return "bytes"
        case ArrayType():
            return f"an array of {_spelling(type_ref.element)}"
        case NamedType(target=Decl() as decl):
            return describe(decl)
        case NamedType():
            return f"'{type_ref.name}'"
    return type(type_ref).__name__


def _show(value: Value) -> str:
    if isinstance(value, bytes):
        return f'hex("{value.hex(" ").upper()}")' if value else 'hex("")'
    return str(value)
