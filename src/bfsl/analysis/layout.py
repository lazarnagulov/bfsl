"""Physical layout analysis in bytes for BFSL modules."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from bfsl.analysis.semantics import Semantics
from bfsl.diagnostics import Diagnostic
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    CompositeDecl,
    Decl,
    EnumDecl,
    Expr,
    Field,
    IntType,
    Module,
    NamedType,
    Padding,
    StructDecl,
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
    type_sizes: dict[Decl, int | None] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)

    def field_layout(self, field: Field) -> FieldLayout | None:
        for layout in self.composites.values():
            if field in layout.fields:
                return layout.fields[field]
        return None


@dataclass
class _LayoutAnalyzer:
    semantics: Semantics
    type_sizes: dict[Decl, int | None] = field(default_factory=dict)
    composites: dict[CompositeDecl, CompositeLayout] = field(default_factory=dict)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    _resolving: set[Decl] = field(default_factory=set)

    def run(self, module: Module) -> ModuleLayout:
        for decl in module.declarations:
            self._visit_decl(decl)

        return ModuleLayout(
            composites=dict(self.composites),
            type_sizes=dict(self.type_sizes),
            diagnostics=list(self.diagnostics),
        )

    def _visit_decl(self, decl: Decl) -> None:
        match decl:
            case EnumDecl(underlying=underlying):
                self.type_sizes[decl] = underlying.size
            case BitfieldDecl(storage=storage):
                self.type_sizes[decl] = storage.size
            case StructDecl():
                layout = self._layout_composite(decl)
                self.composites[decl] = layout
                self.type_sizes[decl] = layout.size
            case UnionDecl(alternatives=alternatives):
                self.type_sizes[decl] = self._union_size(decl, alternatives)
            case CompositeDecl():
                self.composites[decl] = self._layout_composite(decl)

    def _union_size(self, decl: UnionDecl, alternatives: Sequence[UnionAlternative]) -> int | None:
        if not alternatives:
            return 0
        sizes: list[int | None] = []
        for alt in alternatives:
            alt_size = self._type_size(alt.type)
            if alt_size is not None and alt_size < 0:
                self.diagnostics.append(
                    Diagnostic.error(
                        f"negative size in alternative '{alt.name}' of union '{decl.name}'",
                        alt.loc,
                        "layout.invalid-size",
                    )
                )
                return None
            sizes.append(alt_size)

        if any(size is None for size in sizes):
            return None
        return max(size for size in sizes if size is not None)

    def _const_non_negative_int(self, expr: Expr | None, what: str) -> int | None:
        if expr is None:
            return None
        val = self.semantics.value_of(expr)
        if val is None or isinstance(val, bool) or not isinstance(val, int):
            return None
        if val < 0:
            self.diagnostics.append(
                Diagnostic.error(
                    f"{what} cannot be negative ({val})",
                    expr.loc,
                    "layout.negative-size",
                )
            )
            return None
        return val

    def _type_size(self, type_ref: TypeRef) -> int | None:
        match type_ref:
            case IntType(kind=kind):
                return kind.size
            case BytesType(length=length):
                return self._const_non_negative_int(length, "bytes length")
            case ArrayType(element=element, count=count):
                if count is None:
                    return None
                elem_size = self._type_size(element)
                elem_count = self._const_non_negative_int(count, "array length")
                if elem_size is None or elem_count is None:
                    return None
                return elem_size * elem_count
            case NamedType(target=target):
                if not isinstance(target, Decl):
                    return None
                if target not in self.type_sizes and target not in self._resolving:
                    self._resolving.add(target)
                    try:
                        self._visit_decl(target)
                    finally:
                        self._resolving.discard(target)
                return self.type_sizes.get(target)
            case _:
                return None

    def _field_size(self, member: Field, is_dynamic: bool) -> int | None:
        if is_dynamic:
            return None
        if member.size is not None:
            return self._const_non_negative_int(member.size, f"size of field '{member.name}'")
        return self._type_size(member.type)

    def _layout_composite(self, decl: CompositeDecl) -> CompositeLayout:
        cursor: int | None = 0
        field_layouts: dict[Field, FieldLayout] = {}

        for member in decl.members:
            if isinstance(member, Padding):
                pad_size = self._const_non_negative_int(member.size, f"padding size in '{decl.name}'")
                if cursor is not None and pad_size is not None:
                    cursor += pad_size
                else:
                    cursor = None
                continue

            is_dynamic = (
                member.condition is not None or member.repeat is not None or member.switch is not None
            )
            field_size = self._field_size(member, is_dynamic)
            field_offset = cursor if not is_dynamic else None

            field_layouts[member] = FieldLayout(
                field=member,
                offset=field_offset,
                size=field_size,
            )

            if cursor is None or field_size is None or is_dynamic:
                cursor = None
            else:
                cursor += field_size

        return CompositeLayout(
            decl=decl,
            size=cursor,
            fields=field_layouts,
        )


def compute_layout(module: Module, semantics: Semantics) -> ModuleLayout:
    return _LayoutAnalyzer(semantics=semantics).run(module)
