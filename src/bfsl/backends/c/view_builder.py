from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from bfsl.analysis.order import CyclicDependencyError, sort_by_value_dependencies
from bfsl.analysis.semantics import Value
from bfsl.backends import AnalysisContext
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.steps import (
    CheckExpectIntStep,
    ChecksumStep,
    CheckValidateStep,
    CheckWhereStep,
    ConditionGuardStep,
    InitVecStep,
    ReadArrayStep,
    ReadBytesStep,
    ReadIntStep,
    SkipPaddingStep,
    Step,
    SwitchCase,
    SwitchStep,
)
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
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
    Module,
    NamedType,
    Padding,
    StructDecl,
    TypeRef,
    UnionAlternative,
    UnionDecl,
)

from .view_models import (
    BitfieldMemberView,
    BitfieldView,
    CompositeKind,
    CompositeView,
    ConstantView,
    EnumMemberView,
    EnumView,
    MemberView,
    ModuleView,
    ParseFunctionView,
    ParseModuleView,
    TypeDefKind,
    TypeDefView,
    UnionAlternativeView,
    UnionView,
)

_INT_KIND_TO_C: dict[IntKind, str] = {
    IntKind.U8: "uint8_t",
    IntKind.U16: "uint16_t",
    IntKind.U32: "uint32_t",
    IntKind.U64: "uint64_t",
    IntKind.I8: "int8_t",
    IntKind.I16: "int16_t",
    IntKind.I32: "int32_t",
    IntKind.I64: "int64_t",
}

_DECL_KIND_TAGS: dict[type[Decl], str] = {
    EnumDecl: "enum",
    BitfieldDecl: "bitfield",
    UnionDecl: "union",
    StructDecl: "struct",
    FormatDecl: "format",
    ConstDecl: "const",
}


def _cursor_helper_for(kind: IntKind, endian: Endian | None) -> str:
    if kind.size == 1:
        return f"bfsl_cursor_read_{kind.value}"
    return f"bfsl_cursor_read_{kind.value}_{'be' if endian == Endian.BIG else 'le'}"


def _try_int_literal(expr: Any) -> str | None:
    if isinstance(expr, IntLiteral):
        return str(expr.value)
    return None


def _const_int(expr: Expr | None, analysis: AnalysisContext | None) -> int | None:
    if expr is None:
        return None
    if analysis is not None:
        val: Value | None = analysis.semantics.value_of(expr)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    if isinstance(expr, IntLiteral):
        return expr.value
    return None


def _const_int_expr(
    node: ConstDecl | EnumMember,
    fallback_expr: Expr | None,
    analysis: AnalysisContext | None,
) -> str | None:
    if analysis is not None:
        val = analysis.semantics.value_of(node)
        if isinstance(val, int) and not isinstance(val, bool):
            return str(val)
    return _try_int_literal(fallback_expr)


def _c_type_for_bits(bits: int) -> str:
    if bits <= 8:
        return "uint8_t"
    if bits <= 16:
        return "uint16_t"
    if bits <= 32:
        return "uint32_t"
    return "uint64_t"


def _decl_kind_tag(target: Decl) -> str | None:
    for decl_type, tag in _DECL_KIND_TAGS.items():
        if isinstance(target, decl_type):
            return tag
    return None


def _named_c_type(
    module_name: str,
    target: Decl,
    formatter: NameFormatter,
) -> str:
    kind = _decl_kind_tag(target)
    if kind is not None:
        return formatter.type_name(kind, module_name, target.name)
    return f"{formatter.prefix}{module_name.lower()}_{target.name.lower()}{formatter.type_suffix}"


def _c_type_for_ref(
    type_ref: TypeRef,
    module_name: str,
    formatter: NameFormatter,
) -> str:
    match type_ref:
        case IntType(kind=kind):
            return _INT_KIND_TO_C.get(kind, "uint8_t")
        case BytesType() | ArrayType():
            return "bfsl_vec"
        case NamedType(target=target) if isinstance(target, Decl):
            return _named_c_type(module_name, target, formatter)
        case _:
            return "uint8_t"


def _field_c_type_and_suffix(
    type_ref: TypeRef,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
) -> tuple[str, str | None]:
    if isinstance(type_ref, BytesType):
        raw_len = type_ref.length if type_ref.length is not None else getattr(type_ref, "size", None)
        const_len = _const_int(raw_len, analysis)
        if const_len is not None and const_len >= 0:
            return "uint8_t", f"[{const_len}]" if const_len > 0 else "[1]"
        return "bfsl_vec", None

    if isinstance(type_ref, ArrayType):
        const_count = _const_int(type_ref.count, analysis)
        if const_count is not None and const_count > 0:
            elem_type, elem_suffix = _field_c_type_and_suffix(
                type_ref.element, module_name, formatter, analysis
            )
            suffix = f"[{const_count}]{elem_suffix or ''}"
            return elem_type, suffix
        return "bfsl_vec", None

    return _c_type_for_ref(type_ref, module_name, formatter), None


def _alternative_size(alt: UnionAlternative, analysis: AnalysisContext | None) -> int | None:
    if analysis is not None and isinstance(alt.type, NamedType) and isinstance(alt.type.target, Decl):
        return analysis.layout.type_sizes.get(alt.type.target)
    if isinstance(alt.type, IntType):
        return alt.type.kind.size
    if isinstance(alt.type, BytesType):
        length_expr = getattr(alt.type, "length", None) or getattr(alt.type, "size", None)
        return _const_int(length_expr, analysis)
    return None


def _collect_named_value_deps(type_ref: TypeRef, analysis: AnalysisContext | None) -> list[Decl]:
    match type_ref:
        case NamedType(target=Decl() as target):
            return [target]
        case ArrayType(element=element, count=count):
            n = _const_int(count, analysis)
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
    c_expr = _const_int_expr(decl, decl.value, analysis)
    view = ConstantView.from_decl(decl, upper_name, c_expr)
    return ConstantView(
        name=view.name,
        macro_name=formatter.const_macro_name(upper_name, decl.name),
        c_expr=view.c_expr,
        raw_kind=view.raw_kind,
    )


def _build_enum_view(
    decl: EnumDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> EnumView:
    c_type = formatter.type_name("enum", module_name, decl.name)
    c_underlying = _INT_KIND_TO_C.get(decl.underlying, "uint8_t")
    members = [
        EnumMemberView.from_member(
            member,
            c_type,
            _const_int_expr(member, member.value, analysis),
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
    c_storage = _INT_KIND_TO_C.get(decl.storage, "uint8_t")
    bf_layout = analysis.layout.bitfields.get(decl) if analysis is not None else None
    byte_size = (
        bf_layout.size
        if bf_layout is not None
        else (analysis.layout.type_sizes.get(decl) if analysis is not None else None)
    )

    members: list[BitfieldMemberView] = []
    for member in decl.members:
        width_bits = _const_int(member.width, analysis)
        c_type = _c_type_for_bits(width_bits) if width_bits is not None and width_bits > 0 else c_storage
        member_layout = bf_layout.members.get(member) if bf_layout is not None else None
        bit_offset = member_layout.bit_offset if member_layout is not None else 0
        members.append(BitfieldMemberView.from_member(member, c_type, bit_offset, width_bits))

    read_fn_name = formatter.read_fn_name("bitfield", module_name, decl.name)
    return BitfieldView.from_decl(decl, c_type_name, read_fn_name, c_storage, byte_size, members)


def _build_composite_view(
    decl: StructDecl | FormatDecl,
    module_name: str,
    kind: CompositeKind,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> CompositeView:
    base = formatter.type_name(kind.value, module_name, decl.name)
    comp_layout = analysis.layout.composites.get(decl) if analysis is not None else None
    byte_size = comp_layout.size if comp_layout is not None else None
    if byte_size is None and analysis is not None:
        byte_size = analysis.layout.type_sizes.get(decl)

    members: list[MemberView] = []
    for idx, item in enumerate(decl.members):
        match item:
            case Field():
                fl = comp_layout.fields.get(item) if comp_layout is not None else None
                c_type, array_suffix = _field_c_type_and_suffix(item.type, module_name, formatter, analysis)
                members.append(MemberView.from_field(item, c_type, fl, array_suffix=array_suffix))
            case Padding():
                pad_size = _const_int(item.size, analysis)
                members.append(MemberView.from_padding(idx, pad_size))

    read_fn_name = formatter.read_fn_name(kind.value, module_name, decl.name)
    free_fn_name = formatter.free_fn_name(base)
    parse_fn_name = formatter.parse_fn_name(decl.name) if kind == CompositeKind.FORMAT else None

    return CompositeView.from_decl(
        decl,
        kind,
        base,
        byte_size,
        members,
        module_name,
        read_fn_name=read_fn_name,
        free_fn_name=free_fn_name,
        parse_fn_name=parse_fn_name,
    )


def _build_union_view(
    decl: UnionDecl,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None = None,
) -> UnionView:
    base = formatter.type_name("union", module_name, decl.name)
    byte_size = analysis.layout.type_sizes.get(decl) if analysis is not None else None

    alternatives = [
        UnionAlternativeView.from_alternative(
            alt,
            _alternative_size(alt, analysis),
            _c_type_for_ref(alt.type, module_name, formatter),
        )
        for alt in decl.alternatives
    ]

    read_fn_name = formatter.read_fn_name("union", module_name, decl.name)
    return UnionView.from_decl(decl, byte_size, base, read_fn_name, alternatives)


def _field_offset_expr(member: Field, analysis: AnalysisContext | None) -> str:
    if analysis is not None:
        fl = analysis.layout.field_layout(member)
        if fl is not None and fl.offset is not None:
            return str(fl.offset)
    return "cursor.pos"


def _build_elem_steps(elem_type: TypeRef, decl_endian: Endian | None) -> tuple[str, list[Step]]:
    if isinstance(elem_type, IntType):
        elem_c_type = _INT_KIND_TO_C.get(elem_type.kind, "uint8_t")
        eff_endian = decl_endian
        return elem_c_type, [
            ReadIntStep(
                field_name="elem",
                c_target_expr="elem",
                cursor_helper=_cursor_helper_for(elem_type.kind, eff_endian),
                c_temp_type="uint64_t",
                c_field_type=elem_c_type,
                offset_expr="cursor.pos",
            )
        ]
    return "uint8_t", []


def _build_field_steps(
    member: Field,
    decl_endian: Endian | None,
    module_name: str,
    analysis: AnalysisContext | None = None,
) -> list[Step]:
    target = f"out->{member.name}"
    offset_expr = _field_offset_expr(member, analysis)
    steps: list[Step] = []

    match member.type:
        case IntType(kind=kind):
            eff_endian = member.endian if member.endian is not None else decl_endian
            c_field_type = _INT_KIND_TO_C.get(kind, "uint8_t")
            steps.append(
                ReadIntStep(
                    field_name=member.name,
                    c_target_expr=target,
                    cursor_helper=_cursor_helper_for(kind, eff_endian),
                    c_temp_type="uint64_t",
                    c_field_type=c_field_type,
                    offset_expr=offset_expr,
                )
            )
            expected_val = _const_int(member.expect, analysis)
            if expected_val is not None:
                steps.append(
                    CheckExpectIntStep(
                        field_name=member.name,
                        actual_expr=target,
                        expected_literal=str(expected_val),
                        offset_expr=offset_expr,
                    )
                )

        case BytesType() as btype:
            raw_len = getattr(btype, "length", None) or getattr(btype, "size", None)
            const_len = _const_int(raw_len, analysis)
            steps.append(
                InitVecStep(
                    field_name=member.name,
                    vec_expr=target,
                    elem_size_expr="sizeof(uint8_t)",
                    reserve_expr=str(const_len) if const_len is not None and const_len >= 0 else None,
                )
            )
            steps.append(
                ReadBytesStep(
                    field_name=member.name,
                    vec_expr=target,
                    length_expr=str(const_len) if const_len is not None and const_len >= 0 else None,
                    raw_length_kind=type(raw_len).__name__ if raw_len is not None else "None",
                    offset_expr=offset_expr,
                )
            )

        case ArrayType() as atype:
            elem_type = (
                getattr(atype, "element", None)
                or getattr(atype, "elem_type", None)
                or getattr(atype, "item_type", None)
            )
            raw_count = (
                getattr(atype, "count", None)
                or getattr(atype, "length", None)
                or getattr(atype, "size", None)
            )
            const_count = _const_int(raw_count, analysis)
            elem_c_type, elem_steps = (
                _build_elem_steps(elem_type, member.endian or decl_endian)
                if isinstance(elem_type, TypeRef)
                else ("uint8_t", [])
            )
            steps.append(
                InitVecStep(
                    field_name=member.name,
                    vec_expr=target,
                    elem_size_expr=f"sizeof({elem_c_type})",
                    reserve_expr=str(const_count) if const_count is not None and const_count >= 0 else None,
                )
            )
            steps.append(
                ReadArrayStep(
                    field_name=member.name,
                    vec_expr=target,
                    elem_c_type=elem_c_type,
                    count_expr=str(const_count) if const_count is not None and const_count >= 0 else None,
                    raw_count_kind=type(raw_count).__name__ if raw_count is not None else "None",
                    elem_steps=elem_steps,
                    elem_var_expr="elem",
                    offset_expr=offset_expr,
                )
            )

        case _:
            return []

    if member.where is not None:
        steps.append(
            CheckWhereStep(
                field_name=member.name,
                c_cond_expr=None,
                raw_cond_kind=type(member.where).__name__,
                offset_expr=offset_expr,
            )
        )

    if member.switch is not None:
        raw_selector = (
            getattr(member.switch, "expr", None) or getattr(member.switch, "selector", None) or member.switch
        )
        raw_cases = getattr(member.switch, "cases", None) or []
        raw_default = getattr(member.switch, "default", None)
        cases: list[SwitchCase] = []
        for c in raw_cases:
            c_val = getattr(c, "value", None) or getattr(c, "expr", None)
            c_int = _const_int(c_val, analysis)
            cases.append(
                SwitchCase(
                    c_case_expr=str(c_int) if c_int is not None else None,
                    raw_case_kind=type(c_val).__name__ if c_val is not None else type(c).__name__,
                    steps=[],
                )
            )
        default_steps: list[Step] = []
        if raw_default is not None:
            default_steps = []
        steps.append(
            SwitchStep(
                field_name=member.name,
                c_selector_expr=None,
                raw_selector_kind=type(raw_selector).__name__,
                cases=cases,
                default_steps=default_steps,
                offset_expr=offset_expr,
            )
        )

    if member.checksum is not None:
        cs = member.checksum
        cs_offset = _const_int(getattr(cs, "offset", None), analysis)
        cs_length = _const_int(getattr(cs, "length", None), analysis)
        cs_expected = _const_int(getattr(cs, "expected", None) or getattr(cs, "value", None), analysis)
        steps.append(
            ChecksumStep(
                field_name=member.name,
                offset_expr=str(cs_offset) if cs_offset is not None else "0",
                length_expr=str(cs_length) if cs_length is not None else None,
                expected_expr=str(cs_expected) if cs_expected is not None else None,
                raw_spec_kind=type(cs).__name__,
            )
        )

    return steps


def build_parse_module_view(
    formats: Sequence[FormatDecl],
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> ParseModuleView:
    fmt = formatter or NameFormatter()
    return ParseModuleView(
        name=module_name,
        parse_functions=[build_parse_function_view(f, module_name, analysis, fmt) for f in formats],
    )


def build_parse_function_view(
    decl: FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> ParseFunctionView:
    fmt = formatter or NameFormatter()
    struct_c_type = fmt.type_name("format", module_name, decl.name)
    fn_name = fmt.parse_fn_name(decl.name)
    steps: list[Step] = []

    for idx, member in enumerate(decl.members):
        match member:
            case Padding():
                pad_name = f"pad_{idx}"
                pad_len = _const_int(member.size, analysis)
                if pad_len is not None and pad_len >= 0:
                    steps.append(
                        SkipPaddingStep(
                            pad_name=pad_name,
                            length_expr=str(pad_len),
                            raw_size_kind=type(member.size).__name__,
                        )
                    )
                else:
                    continue

            case Field():
                field_steps = _build_field_steps(member, decl.endian, module_name, analysis)
                if not field_steps:
                    continue

                if member.condition is not None:
                    steps.append(
                        ConditionGuardStep(
                            field_name=member.name,
                            c_condition_expr=None,
                            raw_cond_kind=type(member.condition).__name__,
                            body_steps=field_steps,
                        )
                    )
                else:
                    steps.extend(field_steps)

            case _:
                continue

    for v_idx, validation in enumerate(decl.validations):
        cond_expr = getattr(validation, "expr", None) or getattr(validation, "condition", None) or validation
        steps.append(
            CheckValidateStep(
                name=f"validation_{v_idx}",
                c_cond_expr=None,
                raw_cond_kind=type(cond_expr).__name__,
                offset_expr="cursor.pos",
            )
        )

    return ParseFunctionView(
        fn_name=fn_name,
        struct_c_type=struct_c_type,
        steps=steps,
    )


def build_module_view(
    module: Module,
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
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
                comp = _build_composite_view(decl, module_name, CompositeKind.STRUCT, fmt, analysis)
                type_entries.append((decl, TypeDefView(kind=TypeDefKind.STRUCT, view=comp)))
            case FormatDecl():
                comp = _build_composite_view(decl, module_name, CompositeKind.FORMAT, fmt, analysis)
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
