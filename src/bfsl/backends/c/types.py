from __future__ import annotations

from collections.abc import Callable

from bfsl.analysis.layout import FieldLayout
from bfsl.analysis.order import CyclicDependencyError, sort_by_value_dependencies
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr_context import const_int, const_int_expr
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.steps import Step
from bfsl.backends.c.view_models import (
    BitfieldMemberView,
    BitfieldView,
    CompositeKind,
    CompositeView,
    ConstantView,
    EnumMemberView,
    EnumView,
    MemberView,
    ModuleView,
    TypeDefKind,
    TypeDefView,
    UnionAlternativeView,
    UnionView,
)
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    ConstDecl,
    Decl,
    Endian,
    EnumDecl,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    Module,
    NamedType,
    Padding,
    StructDecl,
    TypeRef,
    UnionAlternative,
    UnionDecl,
)

CompositeStepsBuilder = Callable[
    [StructDecl | FormatDecl, str, AnalysisContext | None, NameFormatter],
    list[Step],
]

INT_KIND_TO_C: dict[IntKind, str] = {
    IntKind.U8: "uint8_t",
    IntKind.U16: "uint16_t",
    IntKind.U32: "uint32_t",
    IntKind.U64: "uint64_t",
    IntKind.I8: "int8_t",
    IntKind.I16: "int16_t",
    IntKind.I32: "int32_t",
    IntKind.I64: "int64_t",
}

DECL_KIND_TAGS: dict[type[Decl], str] = {
    EnumDecl: "enum",
    BitfieldDecl: "bitfield",
    UnionDecl: "union",
    StructDecl: "struct",
    FormatDecl: "format",
    ConstDecl: "const",
}


def decl_kind_tag(target: Decl) -> str | None:
    return DECL_KIND_TAGS.get(type(target))


def cursor_helper_for(kind: IntKind, endian: Endian | None) -> str:
    if kind.size == 1:
        return f"bfsl_cursor_read_{kind.value}"
    return f"bfsl_cursor_read_{kind.value}_{'be' if endian == Endian.BIG else 'le'}"


def c_type_for_bits(bits: int) -> str:
    if bits <= 8:
        return "uint8_t"
    if bits <= 16:
        return "uint16_t"
    if bits <= 32:
        return "uint32_t"
    return "uint64_t"


def named_c_type(module_name: str, target: Decl, formatter: NameFormatter) -> str:
    kind = decl_kind_tag(target)
    if kind is not None:
        return formatter.type_name(kind, module_name, target.name)
    return f"{formatter.prefix}{module_name.lower()}_{target.name.lower()}{formatter.type_suffix}"


def c_type_for_ref(type_ref: TypeRef, module_name: str, formatter: NameFormatter) -> str:
    match type_ref:
        case IntType(kind=kind):
            return INT_KIND_TO_C.get(kind, "uint8_t")
        case BytesType() | ArrayType():
            return "bfsl_vec"
        case NamedType(target=Decl() as target):
            return named_c_type(module_name, target, formatter)
        case _:
            return "uint8_t"


def field_c_type_and_suffix(
    type_ref: TypeRef,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
) -> tuple[str, str | None, str]:
    if isinstance(type_ref, BytesType):
        const_len = const_int(type_ref.length, analysis)
        if const_len is not None and const_len >= 0:
            suffix = f"[{const_len}]" if const_len > 0 else "[1]"
            return "uint8_t", suffix, "inline"
        return "bfsl_vec", None, "vec"

    if isinstance(type_ref, ArrayType):
        const_count = const_int(type_ref.count, analysis)
        if const_count is not None and const_count > 0:
            elem_type, elem_suffix, elem_storage = field_c_type_and_suffix(
                type_ref.element, module_name, formatter, analysis
            )
            if elem_storage == "inline":
                return elem_type, f"[{const_count}]{elem_suffix or ''}", "inline"
        return "bfsl_vec", None, "vec"

    return c_type_for_ref(type_ref, module_name, formatter), None, "inline"


def _alternative_size(alt: UnionAlternative, analysis: AnalysisContext | None) -> int | None:
    if analysis is not None and isinstance(alt.type, NamedType) and isinstance(alt.type.target, Decl):
        return analysis.layout.type_sizes.get(alt.type.target)
    if isinstance(alt.type, IntType):
        return alt.type.kind.size
    if isinstance(alt.type, BytesType):
        return const_int(alt.type.length, analysis)
    return None


def _collect_named_value_deps(type_ref: TypeRef, analysis: AnalysisContext | None) -> list[Decl]:
    match type_ref:
        case NamedType(target=Decl() as target):
            return [target]
        case ArrayType(element=element, count=count):
            n = const_int(count, analysis)
            if n is not None and n > 0:
                return _collect_named_value_deps(element, analysis)
            return []
        case _:
            return []


def _decl_value_deps(decl: Decl, analysis: AnalysisContext | None) -> list[Decl]:
    match decl:
        case UnionDecl(alternatives=alternatives):
            deps: list[Decl] = []
            for alt in alternatives:
                deps.extend(_collect_named_value_deps(alt.type, analysis))
            return deps
        case StructDecl(members=members) | FormatDecl(members=members):
            deps = []
            for member in members:
                if isinstance(member, Field):
                    deps.extend(_collect_named_value_deps(member.type, analysis))
            return deps
        case _:
            return []


def _build_constant_view(
    decl: ConstDecl,
    upper_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> ConstantView:
    c_expr = const_int_expr(decl, decl.value, analysis)
    return ConstantView.from_decl(
        decl,
        upper_name,
        c_expr,
        macro_name=formatter.const_macro_name(upper_name, decl.name),
    )


def _build_enum_view(
    decl: EnumDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> EnumView:
    c_type = formatter.type_name("enum", module_name, decl.name)
    c_underlying = INT_KIND_TO_C.get(decl.underlying, "uint8_t")
    members = [
        EnumMemberView.from_member(
            member,
            c_type,
            const_int_expr(member, member.value, analysis),
            c_name=formatter.enum_member_name(c_type, member.name),
        )
        for member in decl.members
    ]
    return EnumView.from_decl(decl, c_type, c_underlying, members)


def _build_bitfield_view(
    decl: BitfieldDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> BitfieldView:
    c_type_name = formatter.type_name("bitfield", module_name, decl.name)
    c_storage = INT_KIND_TO_C.get(decl.storage, "uint8_t")
    bf_layout = analysis.layout.bitfields.get(decl) if analysis is not None else None
    byte_size = bf_layout.size if bf_layout is not None else None

    members: list[BitfieldMemberView] = []
    for member in decl.members:
        width_bits = const_int(member.width, analysis)
        c_type = c_type_for_bits(width_bits) if width_bits is not None and width_bits > 0 else c_storage
        member_layout = bf_layout.members.get(member) if bf_layout is not None else None
        bit_offset = member_layout.bit_offset if member_layout is not None else 0
        members.append(BitfieldMemberView.from_member(member, c_type, bit_offset, width_bits))

    read_fn_name = formatter.read_fn_name("bitfield", module_name, decl.name)
    from .step_builders import bitfield_cursor_helper

    return BitfieldView.from_decl(
        decl,
        c_type_name,
        read_fn_name,
        c_storage,
        byte_size,
        members,
        cursor_helper=bitfield_cursor_helper(decl, analysis),
    )


def _build_composite_view(
    decl: StructDecl | FormatDecl,
    module_name: str,
    kind: CompositeKind,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
    steps_builder: CompositeStepsBuilder | None = None,
) -> CompositeView:
    base = formatter.type_name(kind.value, module_name, decl.name)
    comp_layout = analysis.layout.composites.get(decl) if analysis is not None else None
    byte_size = comp_layout.size if comp_layout is not None else None

    members: list[MemberView] = []
    for idx, item in enumerate(decl.members):
        match item:
            case Field():
                fl: FieldLayout | None = comp_layout.fields.get(item) if comp_layout is not None else None
                c_type, array_suffix, _ = field_c_type_and_suffix(item.type, module_name, formatter, analysis)
                tag_c_name = f"{item.name}_alternative" if item.switch is not None else None
                members.append(
                    MemberView.from_field(item, c_type, fl, array_suffix=array_suffix, tag_c_name=tag_c_name)
                )
            case Padding():
                pad_size = const_int(item.size, analysis)
                members.append(MemberView.from_padding(idx, pad_size))

    steps = steps_builder(decl, module_name, analysis, formatter) if steps_builder is not None else []
    from .step_builders import build_free_steps

    return CompositeView.from_decl(
        decl,
        kind,
        base,
        byte_size,
        members,
        module_name,
        read_fn_name=formatter.read_fn_name(kind.value, module_name, decl.name),
        free_fn_name=formatter.free_fn_name(base),
        parse_fn_name=formatter.parse_fn_name(decl.name) if kind == CompositeKind.FORMAT else None,
        steps=steps,
        free_steps=build_free_steps(decl, module_name, analysis, formatter),
    )


def _build_union_view(
    decl: UnionDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> UnionView:
    base = formatter.type_name("union", module_name, decl.name)
    byte_size = analysis.layout.type_sizes.get(decl) if analysis is not None else None
    alternatives: list[UnionAlternativeView] = []
    for alt in decl.alternatives:
        c_type, array_suffix, _ = field_c_type_and_suffix(alt.type, module_name, formatter, analysis)
        alternatives.append(
            UnionAlternativeView.from_alternative(
                alt,
                _alternative_size(alt, analysis),
                c_type,
                array_suffix=array_suffix,
                tag_name=formatter.enum_member_name(base, alt.name),
            )
        )
    read_fn_name = formatter.read_fn_name("union", module_name, decl.name)
    return UnionView.from_decl(decl, byte_size, base, read_fn_name, alternatives)


def _default_composite_steps_builder(
    decl: StructDecl | FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None,
    formatter: NameFormatter,
) -> list[Step]:
    from .step_builders import build_composite_steps

    return build_composite_steps(
        decl,
        module_name,
        analysis,
        formatter,
        include_validations=True,
        include_cleanup=False,
    )


def build_module_view(
    module: Module,
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
    steps_builder: CompositeStepsBuilder | None = _default_composite_steps_builder,
) -> ModuleView:
    fmt = formatter or NameFormatter()
    upper_name = module_name.upper()
    constants: list[ConstantView] = []
    enums: list[EnumView] = []
    bitfields: list[BitfieldView] = []
    type_entries: list[tuple[Decl, TypeDefView]] = []

    for decl in module.declarations:
        match decl:
            case ConstDecl():
                constants.append(_build_constant_view(decl, upper_name, fmt, analysis))
            case EnumDecl():
                enums.append(_build_enum_view(decl, module_name, fmt, analysis))
            case BitfieldDecl():
                bitfields.append(_build_bitfield_view(decl, module_name, fmt, analysis))
            case StructDecl():
                comp = _build_composite_view(
                    decl, module_name, CompositeKind.STRUCT, fmt, analysis, steps_builder
                )
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.STRUCT, view=comp)))
            case FormatDecl():
                comp = _build_composite_view(
                    decl, module_name, CompositeKind.FORMAT, fmt, analysis, steps_builder
                )
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.FORMAT, view=comp)))
            case UnionDecl():
                union = _build_union_view(decl, module_name, fmt, analysis)
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.UNION, view=union)))

    try:
        sorted_entries = sort_by_value_dependencies(
            type_entries,
            key_fn=lambda entry: str(id(entry[0])),
            value_deps_fn=lambda entry: [str(id(dep)) for dep in _decl_value_deps(entry[0], analysis)],
        )
        ordered_type_defs = [td for _, td in sorted_entries]
    except CyclicDependencyError as exc:
        names_by_key = {str(id(decl)): td.view.name for decl, td in type_entries}
        names = ", ".join(names_by_key.get(key, key) for key in exc.cycle)
        raise ValueError(
            f"Cannot generate C header for module '{module_name}': cyclic dependency among {names}"
        ) from exc

    return ModuleView.from_decls(module_name, constants, enums, bitfields, ordered_type_defs)
