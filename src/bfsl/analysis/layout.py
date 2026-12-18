"""Static layout analysis: sizes, offsets, bit positions and compile-time assertions (final pass).

Precondition: call :func:`compute_layout` only when the earlier passes reported no errors
(``not semantics.has_errors``). The pass relies on them for resolved names, types and constant
values, and stays silent about anything they already reported.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from bfsl.analysis.constants import NotConstant, evaluate_layout_expr
from bfsl.analysis.functions import FUNCTIONS, Function, Param, Phase
from bfsl.analysis.semantics import Semantics, Value
from bfsl.diagnostics import Diagnostic
from bfsl.ir import (
    ArrayType,
    BitfieldDecl,
    BitfieldMember,
    BitOrder,
    BytesType,
    Call,
    CompositeDecl,
    Decl,
    EnumDecl,
    Expr,
    Field,
    IntType,
    Module,
    Name,
    NamedType,
    Node,
    Padding,
    SelfRef,
    TypeRef,
    UnionAlternative,
    UnionDecl,
)
from bfsl.ir.nodes import RepeatKind


@dataclass(frozen=True)
class FieldLayout:
    field: Field
    offset: int | None
    size: int | None

    @property
    def is_static(self) -> bool:
        return self.offset is not None and self.size is not None


@dataclass(frozen=True)
class BitfieldMemberLayout:
    member: BitfieldMember
    bit_offset: int
    width: int


@dataclass(frozen=True)
class BitfieldLayout:
    decl: BitfieldDecl
    size: int
    members: dict[BitfieldMember, BitfieldMemberLayout] = field(default_factory=dict)


@dataclass(frozen=True)
class CompositeLayout:
    decl: CompositeDecl
    size: int | None
    fields: dict[Field, FieldLayout] = field(default_factory=dict)

    @property
    def is_fixed_size(self) -> bool:
        return self.size is not None


@dataclass(frozen=True)
class ModuleLayout:
    composites: dict[CompositeDecl, CompositeLayout] = field(default_factory=dict)
    bitfields: dict[BitfieldDecl, BitfieldLayout] = field(default_factory=dict)
    type_sizes: dict[Decl, int | None] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    _field_index: dict[Field, FieldLayout] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        index = {f: fl for layout in self.composites.values() for f, fl in layout.fields.items()}
        object.__setattr__(self, "_field_index", index)

    def field_layout(self, field: Field) -> FieldLayout | None:
        return self._field_index.get(field)


def compute_layout(module: Module, semantics: Semantics) -> ModuleLayout:
    return _LayoutAnalyzer(semantics=semantics).run(module)


def _static_int(semantics: Semantics, expr: Expr | None) -> int | None:
    if expr is None:
        return None
    value = semantics.value_of(expr)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _layout_error(node: Node, code: str, message: str) -> Diagnostic:
    return Diagnostic.error(message, node.loc, f"layout.{code}")


class _MinSizes:
    def __init__(self, semantics: Semantics) -> None:
        self._semantics = semantics
        self._cache: dict[Decl, int] = {}
        self._in_progress: set[Decl] = set()

    def of_type(self, type_ref: TypeRef) -> int:
        match type_ref:
            case IntType(kind=kind):
                return kind.size
            case BytesType(length=length):
                return self._length(length)
            case ArrayType(element=element, count=count):
                n = self._length(count)
                return n * self.of_type(element) if n else 0
            case NamedType(target=Decl() as target):
                return self.of_decl(target)
            case _:
                return 0

    def of_decl(self, decl: Decl) -> int:
        if decl in self._cache:
            return self._cache[decl]
        if decl in self._in_progress:
            return 0
        self._in_progress.add(decl)
        try:
            match decl:
                case EnumDecl(underlying=underlying):
                    size = underlying.size
                case BitfieldDecl(storage=storage):
                    size = storage.size
                case UnionDecl(alternatives=alternatives):
                    size = min((self.of_type(alt.type) for alt in alternatives), default=0)
                case CompositeDecl(members=members):
                    size = sum(self._of_member(member) for member in members)
                case _:
                    size = 0
        finally:
            self._in_progress.discard(decl)
        self._cache[decl] = size
        return size

    def _of_member(self, member: Field | Padding) -> int:
        if member.condition is not None:
            return 0
        if isinstance(member, Padding):
            return self._length(member.size)
        if member.repeat is not None:
            if member.repeat.kind == RepeatKind.UNTIL and isinstance(member.type, ArrayType):
                return self.of_type(member.type.element)
            return 0
        if member.size is not None:
            return self._length(member.size)
        return self.of_type(member.type)

    def _length(self, expr: Expr | None) -> int:
        value = _static_int(self._semantics, expr)
        return value if value is not None and value > 0 else 0


class _AssertionChecker:
    def __init__(
        self,
        semantics: Semantics,
        type_sizes: Mapping[Decl, int | None],
        composites: Mapping[CompositeDecl, CompositeLayout],
    ) -> None:
        self._semantics = semantics
        self._type_sizes = type_sizes
        self._composites = composites

    def check(self, decl: CompositeDecl) -> list[Diagnostic]:
        diagnostics: list[Diagnostic] = []
        undetermined: list[Call] = []

        def resolve_layout_call(call: Call) -> Value:
            fn = FUNCTIONS.get(call.function)
            if fn is None or fn.phase is not Phase.LAYOUT or len(call.args) != fn.arity:
                raise NotConstant
            try:
                return self._eval_layout_call(fn, call, decl)
            except NotConstant:
                undetermined.append(call)
                raise

        for assertion in decl.assertions:
            undetermined.clear()
            mark = len(self._semantics.diagnostics)
            result = evaluate_layout_expr(self._semantics, assertion, resolve_layout_call)
            diagnostics.extend(self._take_semantic_diagnostics(mark))

            if undetermined:
                call = undetermined[0]
                arguments = ", ".join(_describe_argument(arg) for arg in call.args)
                message = f"{call.function}({arguments}) cannot be determined statically in '{decl.name}'"
                diagnostics.append(_layout_error(call, "assert-undetermined", message))
            elif result is not None and not bool(result):
                message = f"assertion failed in '{decl.name}'"
                diagnostics.append(_layout_error(assertion, "assert-failed", message))
        return diagnostics

    def _take_semantic_diagnostics(self, mark: int) -> list[Diagnostic]:
        reported = self._semantics.diagnostics[mark:]
        del self._semantics.diagnostics[mark:]
        return reported

    def _eval_layout_arg(self, param: Param, arg: Expr, enclosing: CompositeDecl) -> Value:
        match param:
            case Param.TYPE:
                target = _type_argument(arg, enclosing)
                size = self._type_sizes.get(target) if target is not None else None
                if size is None:
                    raise NotConstant
                return size
            case Param.FIELD:
                if isinstance(arg, Name) and isinstance(arg.target, Field):
                    comp = self._composites.get(enclosing)
                    field_layout = comp.fields.get(arg.target) if comp is not None else None
                    if field_layout is not None and field_layout.offset is not None:
                        return field_layout.offset
                raise NotConstant
            case _:
                raise NotConstant

    def _eval_layout_call(self, fn: Function, call: Call, enclosing: CompositeDecl) -> Value:
        pairs = zip(fn.params, call.args, strict=True)
        evaluated = [self._eval_layout_arg(param, arg, enclosing) for param, arg in pairs]
        if fn.evaluate is not None:
            return fn.evaluate(*evaluated)
        if fn.params in ((Param.TYPE,), (Param.FIELD,)):
            return evaluated[0]
        raise NotImplementedError(f"layout analysis does not know how to evaluate '{call.function}'")


def _type_argument(arg: Expr, enclosing: CompositeDecl) -> Decl | None:
    if isinstance(arg, SelfRef):
        return enclosing
    if isinstance(arg, Name) and isinstance(arg.target, Decl):
        return arg.target
    return None


def _describe_argument(arg: Expr) -> str:
    match arg:
        case Name(name=name):
            return name
        case SelfRef():
            return "Self"
    return "..."


@dataclass
class _LayoutAnalyzer:
    semantics: Semantics
    type_sizes: dict[Decl, int | None] = field(default_factory=dict)
    composites: dict[CompositeDecl, CompositeLayout] = field(default_factory=dict)
    bitfields: dict[BitfieldDecl, BitfieldLayout] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    _visited: set[Decl] = field(default_factory=set, init=False, repr=False)
    _min_sizes: _MinSizes = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._min_sizes = _MinSizes(self.semantics)

    def run(self, module: Module) -> ModuleLayout:
        for decl in module.declarations:
            self._visit_decl(decl)

        checker = _AssertionChecker(self.semantics, self.type_sizes, self.composites)
        for decl in module.declarations:
            if isinstance(decl, CompositeDecl):
                self.diagnostics.extend(checker.check(decl))

        return ModuleLayout(
            composites=dict(self.composites),
            bitfields=dict(self.bitfields),
            type_sizes=dict(self.type_sizes),
            diagnostics=list(self.diagnostics),
        )

    def _error(self, node: Node, code: str, message: str) -> None:
        self.diagnostics.append(_layout_error(node, code, message))

    def _visit_decl(self, decl: Decl) -> None:
        if decl in self._visited:
            return
        self._visited.add(decl)
        match decl:
            case EnumDecl(underlying=underlying):
                self.type_sizes[decl] = underlying.size
            case BitfieldDecl():
                bitfield_layout = self._layout_bitfield(decl)
                self.bitfields[decl] = bitfield_layout
                self.type_sizes[decl] = bitfield_layout.size
            case UnionDecl(alternatives=alternatives):
                self.type_sizes[decl] = self._union_size(alternatives)
            case CompositeDecl():
                layout = self._layout_composite(decl)
                self.composites[decl] = layout
                self.type_sizes[decl] = layout.size

    def _non_negative_int(self, expr: Expr | None, what: str) -> int | None:
        if expr is None:
            return None
        value = _static_int(self.semantics, expr)
        if value is not None and value < 0:
            self._error(expr, "negative-size", f"{what} cannot be negative ({value})")
            return None
        return value

    def _layout_bitfield(self, decl: BitfieldDecl) -> BitfieldLayout:
        total_bits = decl.storage.bits
        used_bits = 0
        member_layouts: dict[BitfieldMember, BitfieldMemberLayout] = {}
        is_msb = decl.bit_order == BitOrder.MSB_FIRST
        complete = True

        for member in decl.members:
            member_layout = self._bitfield_member_layout(decl, member, total_bits, used_bits, is_msb)
            if member_layout is None:
                complete = False
                break
            member_layouts[member] = member_layout
            used_bits += member_layout.width

        if complete and used_bits != total_bits:
            self._error(
                decl,
                "bitfield-size",
                f"the members of bitfield '{decl.name}' are {used_bits} bits wide in total, "
                f"but its storage type {decl.storage.value} has {total_bits} bits",
            )
        return BitfieldLayout(decl=decl, size=decl.storage.size, members=member_layouts)

    def _bitfield_member_layout(
        self,
        decl: BitfieldDecl,
        member: BitfieldMember,
        total_bits: int,
        used_bits: int,
        is_msb: bool,
    ) -> BitfieldMemberLayout | None:
        width = self._non_negative_int(member.width, f"width of '{member.name}'")
        if width is None:
            return None
        if width == 0:
            self._error(
                member, "bitfield-zero-width", f"bitfield member '{member.name}' must be at least 1 bit wide"
            )
            return None
        if used_bits + width > total_bits:
            self._error(
                member,
                "bitfield-overflow",
                f"bitfield member '{member.name}' exceeds storage size of '{decl.name}'",
            )
            return None

        bit_offset = (total_bits - used_bits - width) if is_msb else used_bits
        return BitfieldMemberLayout(member=member, bit_offset=bit_offset, width=width)

    def _union_size(self, alternatives: Sequence[UnionAlternative]) -> int | None:
        sizes = [self._type_size(alt.type) for alt in alternatives]
        if any(size is None for size in sizes):
            return None
        return max((size for size in sizes if size is not None), default=0)

    def _named_type_size(self, target: Decl) -> int | None:
        self._visit_decl(target)
        return self.type_sizes.get(target)

    def _type_size(self, type_ref: TypeRef) -> int | None:
        match type_ref:
            case IntType(kind=kind):
                return kind.size
            case BytesType(length=length):
                return self._non_negative_int(length, "bytes length")
            case ArrayType(element=element, count=count):
                elem_size = self._type_size(element)
                if count is None:
                    return None
                elem_count = self._non_negative_int(count, "array length")
                if elem_size is None or elem_count is None:
                    return None
                return elem_size * elem_count
            case NamedType(target=Decl() as target):
                return self._named_type_size(target)
            case _:
                return None

    def _field_size(self, member: Field) -> int | None:
        type_size = self._type_size(member.type)
        if member.size is not None:
            return self._non_negative_int(member.size, f"size of field '{member.name}'")
        return type_size

    @staticmethod
    def _advance_cursor(cursor: int | None, step_size: int | None, is_dynamic: bool) -> int | None:
        if is_dynamic or cursor is None or step_size is None:
            return None
        return cursor + step_size

    def _layout_composite(self, decl: CompositeDecl) -> CompositeLayout:
        cursor: int | None = 0
        field_layouts: dict[Field, FieldLayout] = {}

        for member in decl.members:
            if isinstance(member, Padding):
                pad_size = self._non_negative_int(member.size, f"padding size in '{decl.name}'")
                cursor = self._advance_cursor(cursor, pad_size, member.condition is not None)
                continue

            is_optional = member.condition is not None
            is_dynamic = is_optional or member.repeat is not None or member.switch is not None
            field_size = self._field_size(member)
            if member.repeat is not None:
                self._check_repeated_element(member)
            if is_dynamic:
                field_size = None
            field_offset = None if is_optional else cursor
            field_layouts[member] = FieldLayout(field=member, offset=field_offset, size=field_size)
            cursor = self._advance_cursor(cursor, field_size, is_dynamic)

        return CompositeLayout(decl=decl, size=cursor, fields=field_layouts)

    def _check_repeated_element(self, member: Field) -> None:
        if isinstance(member.type, ArrayType) and self._min_sizes.of_type(member.type.element) == 0:
            self._error(
                member,
                "zero-size-element",
                f"the elements of '{member.name}' can have size zero, "
                "but every repeated element must consume at least one byte",
            )
