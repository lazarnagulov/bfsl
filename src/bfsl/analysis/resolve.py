"""Name and reference resolution.

Fills in the ``target`` of the references in the IR and reports names that cannot be
resolved, duplicate declarations, and keywords used as names.

Scopes:

- Top-level declarations are visible everywhere, in any order.
- In a struct or format, a field's clauses (array lengths, ``size``, ``if`` conditions,
  ``where``, ``switch``, ``while``/``until``, ``covers``) can use the fields declared before
  it, and so can a padding's size and ``if`` condition. ``validate`` and ``assert`` can use
  all fields of the declaration.
- A field visible at that point takes precedence over a top-level declaration of the same name.
- ``switch`` alternatives are looked up in the union of the field's type. A bare name used as
  a case value is resolved later by type checking, which looks in the discriminant's enum first.
- Member access (``a.b``) is resolved by type checking, since it depends on the type of ``a``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bfsl.analysis.semantics import Semantics
from bfsl.ir import (
    ArrayType,
    BitfieldDecl,
    BitfieldMember,
    BytesType,
    Checksum,
    CompositeDecl,
    ConstDecl,
    Decl,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    Name,
    NamedType,
    Node,
    Padding,
    StructDecl,
    Switch,
    TypeRef,
    UnionAlternative,
    UnionDecl,
    walk,
)

KEYWORDS = frozenset(
    {
        "const", "enum", "bitfield", "struct", "union", "format", "open", "endian", "bit_order",
        "expect", "where", "size", "switch", "while", "until", "using", "covers", "if", "default",
        "pad", "assert", "validate", "bits", "bytes", "Self",
        "u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64",
    }
)  # fmt: skip

CHECKSUM_ALGORITHMS: dict[str, IntKind] = {"crc32": IntKind.U32}
"""The checksum algorithms (language design, appendix A.5) and the type of the field that stores
each checksum."""

type _Named = Decl | Field | EnumMember | BitfieldMember | UnionAlternative


def resolve(sema: Semantics) -> None:
    _Resolver(sema).run()


def describe(decl: Node) -> str:
    """``struct 'Header'``, ``constant 'MAX'``, ``field 'length'``..."""
    kinds = {
        ConstDecl: "constant",
        EnumDecl: "enum",
        BitfieldDecl: "bitfield",
        StructDecl: "struct",
        FormatDecl: "format",
        UnionDecl: "union",
        Field: "field",
    }
    kind = kinds.get(type(decl), type(decl).__name__)
    return f"{kind} '{getattr(decl, 'name', '?')}'"


@dataclass
class _Scope:
    fields: dict[str, Field] = field(default_factory=dict)  # all fields of the struct/format
    visible: dict[str, Field] = field(default_factory=dict)  # fields that can be used here


class _Resolver:
    def __init__(self, sema: Semantics) -> None:
        self.sema = sema
        self.globals: dict[str, Decl] = {}

    def run(self) -> None:
        declarations = self.sema.module.declarations
        for decl in declarations:
            self.declare(self.globals, decl, "declaration", "")
        for decl in declarations:
            match decl:
                case ConstDecl():
                    self.type_ref(decl.type, _Scope())
                    self.expr(decl.value, _Scope())
                case EnumDecl():
                    self.enum(decl)
                case BitfieldDecl():
                    self.bitfield(decl)
                case CompositeDecl():
                    self.composite(decl)
                case UnionDecl():
                    self.union(decl)

    # --- declarations ---

    def declare(self, table: dict, node: _Named, what: str, where: str) -> None:
        name = node.name
        if name in KEYWORDS:
            self.sema.error(node, "reserved-name", f"'{name}' is a keyword and cannot be used as a name")
        if name in table:
            self.sema.error(node, "duplicate-name", f"{what} '{name}' is already declared{where}")
        else:
            table[name] = node

    def enum(self, decl: EnumDecl) -> None:
        members: dict = {}
        for member in decl.members:
            self.declare(members, member, "member", f" in enum '{decl.name}'")
            self.sema.owner[member] = decl
            self.expr(member.value, _Scope())

    def bitfield(self, decl: BitfieldDecl) -> None:
        members: dict = {}
        for member in decl.members:
            self.declare(members, member, "member", f" in bitfield '{decl.name}'")
            self.sema.owner[member] = decl
            for expr in (member.width, member.expect, member.where):
                if expr is not None:
                    self.expr(expr, _Scope())

    def union(self, decl: UnionDecl) -> None:
        alternatives: dict = {}
        for alternative in decl.alternatives:
            self.declare(alternatives, alternative, "alternative", f" in union '{decl.name}'")
            self.sema.owner[alternative] = decl
            self.type_ref(alternative.type, _Scope())

    def composite(self, decl: CompositeDecl) -> None:
        kind = "format" if isinstance(decl, FormatDecl) else "struct"
        scope = _Scope()
        for member in decl.members:
            if isinstance(member, Field):
                self.declare(scope.fields, member, "field", f" in {kind} '{decl.name}'")
                self.sema.owner[member] = decl
        for member in decl.members:
            match member:
                case Padding():
                    for expr in (member.size, member.condition):
                        if expr is not None:
                            self.expr(expr, scope)
                case Field():
                    self.field(member, scope)
                    if scope.fields.get(member.name) is member:
                        scope.visible[member.name] = member
        everything = _Scope(scope.fields, scope.fields)
        for expr in decl.validations + decl.assertions:
            self.expr(expr, everything)

    def field(self, node: Field, scope: _Scope) -> None:
        self.type_ref(node.type, scope)
        for expr in (node.size, node.expect, node.where, node.condition):
            if expr is not None:
                self.expr(expr, scope)
        if node.repeat is not None:
            self.expr(node.repeat.condition, scope)
        if node.switch is not None:
            self.switch(node, node.switch, scope)
        if node.checksum is not None:
            self.checksum(node, node.checksum, scope)

    def switch(self, node: Field, switch: Switch, scope: _Scope) -> None:
        self.expr(switch.discriminant, scope)
        for case in switch.cases:
            if isinstance(case.value, Name):
                case.value.target = self.lookup(case.value, scope, report=False)
            else:
                self.expr(case.value, scope)

        union = node.type.target if isinstance(node.type, NamedType) else None
        if not isinstance(union, UnionDecl):
            return  # a switch on a field that is not a union is reported by the semantic checks
        alternatives = {alternative.name: alternative for alternative in union.alternatives}
        refs = [case.alternative for case in switch.cases]
        if switch.default is not None:
            refs.append(switch.default)
        for ref in refs:
            ref.target = alternatives.get(ref.name)
            if ref.target is None:
                self.sema.error(ref, "unknown-name", f"union '{union.name}' has no alternative '{ref.name}'")

    def checksum(self, node: Field, checksum: Checksum, scope: _Scope) -> None:
        if checksum.algorithm not in CHECKSUM_ALGORITHMS:
            supported = ", ".join(sorted(CHECKSUM_ALGORITHMS))
            self.sema.error(
                checksum,
                "unknown-checksum",
                f"unknown checksum algorithm '{checksum.algorithm}' (supported: {supported})",
            )
        for ref in checksum.covers:
            if ref.name == node.name:
                self.sema.error(
                    ref, "checksum-covers-itself", f"checksum field '{node.name}' cannot cover itself"
                )
            elif ref.name in scope.visible:
                ref.target = scope.visible[ref.name]
            elif ref.name in scope.fields:
                self.sema.error(
                    ref,
                    "use-before-declaration",
                    f"checksum field '{node.name}' can only cover fields declared before it, "
                    f"not '{ref.name}'",
                )
            else:
                self.sema.error(ref, "unknown-name", f"unknown field '{ref.name}'")

    # --- references ---

    def type_ref(self, node: TypeRef, scope: _Scope) -> None:
        match node:
            case NamedType():
                self.named_type(node)
            case BytesType():
                self.expr(node.length, scope)
            case ArrayType():
                self.type_ref(node.element, scope)
                if node.count is not None:
                    self.expr(node.count, scope)

    def named_type(self, node: NamedType) -> None:
        match self.globals.get(node.name):
            case None:
                self.sema.error(node, "unknown-name", f"unknown type '{node.name}'")
            case FormatDecl():
                self.sema.error(node, "not-a-type", f"format '{node.name}' cannot be used as a field type")
            case EnumDecl() | BitfieldDecl() | StructDecl() | UnionDecl() as target:
                node.target = target
            case target:
                self.sema.error(node, "not-a-type", f"{describe(target)} is not a type")

    def expr(self, expr: Expr, scope: _Scope) -> None:
        for node in walk(expr):
            if isinstance(node, Name) and node.target is None:
                node.target = self.lookup(node, scope)

    def lookup(self, name: Name, scope: _Scope, report: bool = True) -> Node | None:
        if name.name in scope.visible:
            return scope.visible[name.name]
        if name.name in self.globals:
            return self.globals[name.name]
        if not report:
            return None
        if name.name in scope.fields:
            self.sema.error(
                name, "use-before-declaration", f"field '{name.name}' is used before it is declared"
            )
        else:
            self.sema.error(name, "unknown-name", f"unknown name '{name.name}'")
        return None
