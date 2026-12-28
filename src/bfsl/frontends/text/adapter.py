from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from textx import TextXSemanticError, TextXSyntaxError

from bfsl.diagnostics import Diagnostic
from bfsl.frontends.text.language import metamodel
from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitfieldMember,
    BitOrder,
    Builtin,
    BuiltinValue,
    BytesType,
    Call,
    Checksum,
    ConstDecl,
    Decl,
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
)

# Expression levels that keep a list of operands joined by a list of operators (expressions.tx).
_OPERATOR_CHAINS = ("Or", "And", "BitOr", "BitXor", "BitAnd", "Shift", "Additive", "Multiplicative")


@dataclass
class TextResult:
    """The translated module and the problems found while translating it."""

    module: Module
    diagnostics: list[Diagnostic] = field(default_factory=list)


def load_text(path: str | Path) -> TextResult:
    """Read a ``.bfsl`` file and translate it to IR."""
    path = Path(path)
    return translate_text(path.read_text(encoding="utf-8"), file=str(path))


def translate_text(text: str, file: str | None = None) -> TextResult:
    """Translate the text of a ``.bfsl`` document to IR."""
    try:
        model = metamodel().model_from_str(text, file_name=file)
    except TextXSyntaxError as error:
        return _failed(error, file, "text.syntax")
    except TextXSemanticError as error:
        return _failed(error, file, "text.semantic")
    if isinstance(model, str):  # what textX returns when there are no declarations
        return TextResult(Module(loc=SourceLocation(file)))
    return TextResult(_Translator(model, file).module(model))


def _failed(error: TextXSyntaxError | TextXSemanticError, file: str | None, code: str) -> TextResult:
    location = SourceLocation(file, error.line, error.col)
    return TextResult(Module(loc=SourceLocation(file)), [Diagnostic.error(error.message, location, code)])


def _rule(obj: Any) -> str:
    """Name of the grammar rule that produced a textX object."""
    return type(obj).__name__


class _Translator:
    def __init__(self, model: Any, file: str | None) -> None:
        self.file = file
        self.pos_to_linecol = model._tx_parser.pos_to_linecol

    # --- locations -------------------------------------------------------------------------

    def location(self, start: int, end: int) -> SourceLocation:
        line, column = self.pos_to_linecol(start)
        end_line, end_column = self.pos_to_linecol(end)
        return SourceLocation(self.file, line, column, end_line, end_column)

    def located[N: Node](self, node: N, obj: Any) -> N:
        """Give ``node`` the location of the text of the textX object ``obj``."""
        node.loc = self.location(obj._tx_position, obj._tx_position_end)
        return node

    # --- declarations ----------------------------------------------------------------------

    def module(self, model: Any) -> Module:
        declarations = [self.declaration(obj) for obj in model.declarations]
        return self.located(Module(declarations=declarations), model)

    def declaration(self, obj: Any) -> Decl:
        decl: Decl
        match _rule(obj):
            case "ConstDecl":
                decl = ConstDecl(name=obj.name, type=self.type_ref(obj.type), value=self.expr(obj.value))
            case "EnumDecl":
                members = [
                    self.located(EnumMember(name=member.name, value=self.expr(member.value)), member)
                    for member in obj.members
                ]
                decl = EnumDecl(
                    name=obj.name, underlying=IntKind(obj.underlying), open=obj.open, members=members
                )
            case "BitfieldDecl":
                decl = BitfieldDecl(
                    name=obj.name,
                    storage=IntKind(obj.storage),
                    bit_order=BitOrder(obj.bit_order),
                    members=[self.bitfield_member(member) for member in obj.members],
                )
            case "StructDecl" | "FormatDecl":
                cls = FormatDecl if _rule(obj) == "FormatDecl" else StructDecl
                decl = cls(
                    name=obj.name,
                    endian=Endian(obj.endian) if obj.endian else None,
                    members=self.members(obj.members),
                    validations=[self.expr(expr) for expr in obj.validations],
                    assertions=[self.expr(expr) for expr in obj.assertions],
                )
            case "UnionDecl":
                alternatives = [
                    self.located(UnionAlternative(name=alt.name, type=self.type_ref(alt.type)), alt)
                    for alt in obj.alternatives
                ]
                decl = UnionDecl(name=obj.name, alternatives=alternatives)
            case rule:
                raise ValueError(f"unexpected declaration rule {rule}")
        return self.located(decl, obj)

    def bitfield_member(self, obj: Any) -> BitfieldMember:
        member = BitfieldMember(
            name=obj.name,
            width=self.expr(obj.width),
            expect=self.optional_expr(obj.expect),
            where=self.optional_expr(obj.where),
        )
        return self.located(member, obj)

    # --- members ---------------------------------------------------------------------------

    def members(self, objs: list[Any], condition: Any = None) -> list[Field | Padding]:
        """Fields and padding in source order; the members of an ``if`` block get its condition."""
        members: list[Field | Padding] = []
        for obj in objs:
            match _rule(obj):
                case "Conditional":
                    members.extend(self.members(obj.members, obj.condition))
                case "Padding":
                    padding = Padding(size=self.expr(obj.size), condition=self.optional_expr(condition))
                    members.append(self.located(padding, obj))
                case _:
                    members.append(self.field(obj, condition))
        return members

    def field(self, obj: Any, condition: Any) -> Field:
        node = Field(
            name=obj.name,
            type=self.type_ref(obj.type),
            size=self.optional_expr(obj.size),
            endian=Endian(obj.endian) if obj.endian else None,
            expect=self.optional_expr(obj.expect),
            where=self.optional_expr(obj.where),
            switch=self.switch(obj.switch) if obj.switch else None,
            repeat=self.repeat(obj.repeat) if obj.repeat else None,
            checksum=self.checksum(obj.checksum) if obj.checksum else None,
            condition=self.optional_expr(condition),
        )
        return self.located(node, obj)

    def switch(self, obj: Any) -> Switch:
        cases = [
            self.located(
                SwitchCase(value=self.expr(case.value), alternative=self.name_ref(case.alternative)),
                case,
            )
            for case in obj.cases
        ]
        default = self.name_ref(obj.default) if obj.default else None
        return self.located(
            Switch(discriminant=self.expr(obj.discriminant), cases=cases, default=default), obj
        )

    def repeat(self, obj: Any) -> Repeat:
        return self.located(Repeat(kind=RepeatKind(obj.kind), condition=self.expr(obj.condition)), obj)

    def checksum(self, obj: Any) -> Checksum:
        covers = [self.name_ref(name) for name in obj.covers]
        return self.located(Checksum(algorithm=obj.algorithm, covers=covers), obj)

    def name_ref(self, obj: Any) -> Ref:
        return self.located(Ref(name=obj.name), obj)

    # --- types -----------------------------------------------------------------------------

    def type_ref(self, obj: Any) -> TypeRef:
        node: TypeRef
        match _rule(obj):
            case "IntType":
                node = IntType(kind=IntKind(obj.kind))
            case "BytesType":
                node = BytesType(length=self.expr(obj.length))
            case "NamedType":
                node = NamedType(name=obj.ref.name)
            case "ArrayType":
                node = ArrayType(element=self.type_ref(obj.element), count=self.optional_expr(obj.count))
            case rule:
                raise ValueError(f"unexpected type rule {rule}")
        return self.located(node, obj)

    # --- expressions -----------------------------------------------------------------------

    def optional_expr(self, obj: Any) -> Expr | None:
        return None if obj is None else self.expr(obj)

    def expr(self, obj: Any) -> Expr:
        node: Expr
        match _rule(obj):
            case rule if rule in _OPERATOR_CHAINS:
                return self.operator_chain(obj)
            case "Comparison":
                node = Binary(op=BinaryOp(obj.operator), left=self.expr(obj.left), right=self.expr(obj.right))
            case "Unary":
                node = Unary(op=UnaryOp(obj.operator), operand=self.expr(obj.operand))
            case "Parenthesized":
                node = self.expr(obj.expression)
                return self.located(node, obj)  # the location includes the parentheses
            case "MemberAccess":
                node = self.expr(obj.operand)
                for member in obj.members:
                    node = MemberAccess(operand=node, member=member.name)
                    node.loc = self.location(obj._tx_position, member._tx_position_end)
                return node
            case "Call":
                node = Call(function=obj.function, args=[self.expr(arg) for arg in obj.arguments])
            case "IntLiteral":
                node = IntLiteral(value=obj.value)
            case "StringLiteral":
                node = StringLiteral(value=obj.value)
            case "Builtin":
                node = Builtin(value=BuiltinValue(obj.value))
            case "SelfRef":
                node = SelfRef()
            case "Name":
                node = Name(name=obj.name)
            case rule:
                raise ValueError(f"unexpected expression rule {rule}")
        return self.located(node, obj)

    def operator_chain(self, obj: Any) -> Expr:
        """``a - b - c`` as ``(a - b) - c``: the operators of one level are left-associative."""
        first = obj.operands[0]
        node = self.expr(first)
        for operator, operand in zip(obj.operators, obj.operands[1:], strict=True):
            node = Binary(op=BinaryOp(operator), left=node, right=self.expr(operand))
            node.loc = self.location(first._tx_position, operand._tx_position_end)
        return node
