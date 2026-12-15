"""Static layout analysis: sizes, offsets, bit positions and compile-time assertions (final pass).

Precondition: call :func:`compute_layout` only when the earlier passes reported no errors
(``not semantics.has_errors``). The pass relies on them for resolved names, types and constant
values, and stays silent about anything they already reported.
"""

from __future__ import annotations

from collections.abc import Sequence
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


@dataclass
class _LayoutAnalyzer:
    semantics: Semantics
    type_sizes: dict[Decl, int | None] = field(default_factory=dict)
    composites: dict[CompositeDecl, CompositeLayout] = field(default_factory=dict)
    bitfields: dict[BitfieldDecl, BitfieldLayout] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    _visited: set[Decl] = field(default_factory=set)
    _min_sizes: dict[Decl, int] = field(default_factory=dict)
    _min_in_progress: set[Decl] = field(default_factory=set)

    def run(self, module: Module) -> ModuleLayout:
        for decl in module.declarations:
            self._visit_decl(decl)

        for decl in module.declarations:
            if isinstance(decl, CompositeDecl):
                self._check_assertions(decl)

        return ModuleLayout(
            composites=dict(self.composites),
            bitfields=dict(self.bitfields),
            type_sizes=dict(self.type_sizes),
            diagnostics=list(self.diagnostics),
        )

    def _error(self, node: Node, code: str, message: str) -> None:
        self.diagnostics.append(Diagnostic.error(message, node.loc, f"layout.{code}"))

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

    def _static_int(self, expr: Expr | None) -> int | None:
        if expr is None:
            return None
        value = self.semantics.value_of(expr)
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    def _non_negative_int(self, expr: Expr | None, what: str) -> int | None:
        if expr is None:
            return None
        value = self._static_int(expr)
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

            is_dynamic = (
                member.condition is not None or member.repeat is not None or member.switch is not None
            )
            field_size = self._field_size(member)
            if member.repeat is not None:
                self._check_repeated_element(member)
            if is_dynamic:
                field_size = None
            field_offset = cursor if not is_dynamic else None
            field_layouts[member] = FieldLayout(field=member, offset=field_offset, size=field_size)
            cursor = self._advance_cursor(cursor, field_size, is_dynamic)

        return CompositeLayout(decl=decl, size=cursor, fields=field_layouts)

    def _check_repeated_element(self, member: Field) -> None:
        if isinstance(member.type, ArrayType) and self._min_type_size(member.type.element) == 0:
            self._error(
                member,
                "zero-size-element",
                f"the elements of '{member.name}' can have size zero, "
                "but every repeated element must consume at least one byte",
            )

    def _min_length(self, expr: Expr | None) -> int:
        value = self._static_int(expr)
        return value if value is not None and value > 0 else 0

    def _min_type_size(self, type_ref: TypeRef) -> int:
        match type_ref:
            case IntType(kind=kind):
                return kind.size
            case BytesType(length=length):
                return self._min_length(length)
            case ArrayType(element=element, count=count):
                n = self._min_length(count)
                return n * self._min_type_size(element) if n else 0
            case NamedType(target=Decl() as target):
                return self._min_decl_size(target)
            case _:
                return 0

    def _min_decl_size(self, decl: Decl) -> int:
        if decl in self._min_sizes:
            return self._min_sizes[decl]
        if decl in self._min_in_progress:
            return 0
        self._min_in_progress.add(decl)
        try:
            match decl:
                case EnumDecl(underlying=underlying):
                    size = underlying.size
                case BitfieldDecl(storage=storage):
                    size = storage.size
                case UnionDecl(alternatives=alternatives):
                    size = min((self._min_type_size(alt.type) for alt in alternatives), default=0)
                case CompositeDecl(members=members):
                    size = sum(self._min_member_size(member) for member in members)
                case _:
                    size = 0
        finally:
            self._min_in_progress.discard(decl)
        self._min_sizes[decl] = size
        return size

    def _min_member_size(self, member: Field | Padding) -> int:
        if member.condition is not None:
            return 0
        if isinstance(member, Padding):
            return self._min_length(member.size)
        if member.repeat is not None:
            return 0
        if member.size is not None:
            return self._min_length(member.size)
        return self._min_type_size(member.type)

    def _check_assertions(self, decl: CompositeDecl) -> None:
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
            mark = len(self.semantics.diagnostics)
            result = evaluate_layout_expr(self.semantics, assertion, resolve_layout_call)
            self._adopt_semantic_diagnostics(mark)

            if undetermined:
                call = undetermined[0]
                arguments = ", ".join(_describe_argument(arg) for arg in call.args)
                self._error(
                    call,
                    "assert-undetermined",
                    f"{call.function}({arguments}) cannot be determined statically in '{decl.name}'",
                )
            elif result is not None and not bool(result):
                self._error(assertion, "assert-failed", f"assertion failed in '{decl.name}'")

    def _adopt_semantic_diagnostics(self, mark: int) -> None:
        reported = self.semantics.diagnostics[mark:]
        del self.semantics.diagnostics[mark:]
        self.diagnostics.extend(reported)

    def _type_argument(self, arg: Expr, enclosing: CompositeDecl) -> Decl | None:
        if isinstance(arg, SelfRef):
            return enclosing
        if isinstance(arg, Name) and isinstance(arg.target, Decl):
            return arg.target
        return None

    def _eval_layout_arg(self, param: Param, arg: Expr, enclosing: CompositeDecl) -> Value:
        match param:
            case Param.TYPE:
                target = self._type_argument(arg, enclosing)
                size = self.type_sizes.get(target) if target is not None else None
                if size is None:
                    raise NotConstant
                return size
            case Param.FIELD:
                if isinstance(arg, Name) and isinstance(arg.target, Field):
                    comp = self.composites.get(enclosing)
                    fl = comp.fields.get(arg.target) if comp is not None else None
                    if fl is not None and fl.offset is not None:
                        return fl.offset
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


def _describe_argument(arg: Expr) -> str:
    match arg:
        case Name(name=name):
            return name
        case SelfRef():
            return "Self"
    return "..."
