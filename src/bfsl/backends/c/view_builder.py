from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from bfsl.analysis.layout import ModuleLayout
from bfsl.analysis.semantics import Semantics, Value
from bfsl.backends.c.steps import CheckExpectIntStep, ConditionGuardStep, ReadIntStep, SkipPaddingStep, Step
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    ConstDecl,
    Decl,
    Endian,
    EnumDecl,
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
    MemberKind,
    MemberView,
    ModuleView,
    ParseFunctionView,
    ParseModuleView,
    UnionAlternativeView,
    UnionView,
)


@dataclass(frozen=True)
class AnalysisContext:
    module: Module
    semantics: Semantics
    layout: ModuleLayout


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


def _c_type_for_bits(bits: int) -> str:
    if bits <= 8:
        return "uint8_t"
    if bits <= 16:
        return "uint16_t"
    if bits <= 32:
        return "uint32_t"
    return "uint64_t"


def _named_c_type(module_name: str, target: Decl) -> str:
    return f"bfsl_{module_name.lower()}_{target.name.lower()}"


def _c_type_for_ref(type_ref: TypeRef, module_name: str) -> str:
    match type_ref:
        case IntType(kind=kind):
            return _INT_KIND_TO_C.get(kind, "uint8_t")
        case BytesType() | ArrayType():
            return "bfsl_vec"
        case NamedType(target=target) if isinstance(target, Decl):
            return _named_c_type(module_name, target)
        case _:
            return "uint8_t"


def _build_constant_view(
    decl: ConstDecl,
    upper_name: str,
    analysis: AnalysisContext | None = None,
) -> ConstantView:
    c_expr: str | None = None
    if analysis is not None:
        val = analysis.semantics.value_of(decl)
        if isinstance(val, int) and not isinstance(val, bool):
            c_expr = str(val)
    if c_expr is None:
        c_expr = _try_int_literal(decl.value)

    return ConstantView(
        name=decl.name,
        macro_name=f"BFSL_{upper_name}_{decl.name.upper()}",
        c_expr=c_expr,
        raw_kind=type(decl.value).__name__,
    )


def _build_enum_view(
    decl: EnumDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
) -> EnumView:
    c_type_name = _named_c_type(module_name, decl)
    c_underlying = _INT_KIND_TO_C.get(decl.underlying, "uint8_t")
    members: list[EnumMemberView] = []

    for member in decl.members:
        value_expr: str | None = None
        if analysis is not None:
            val = analysis.semantics.value_of(member)
            if isinstance(val, int) and not isinstance(val, bool):
                value_expr = str(val)
        if value_expr is None:
            value_expr = _try_int_literal(member.value)

        members.append(
            EnumMemberView(
                name=member.name,
                c_name=f"{c_type_name.upper()}_{member.name.upper()}",
                value_expr=value_expr,
            )
        )

    return EnumView(
        name=decl.name,
        c_type_name=c_type_name,
        c_underlying_type=c_underlying,
        is_open=decl.open,
        members=members,
    )


def _build_bitfield_view(
    decl: BitfieldDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
) -> BitfieldView:
    c_type_name = _named_c_type(module_name, decl)
    c_storage = _INT_KIND_TO_C.get(decl.storage, "uint8_t")
    byte_size = analysis.layout.type_sizes.get(decl) if analysis is not None else None

    bf_members: list[BitfieldMemberView] = []
    for member in decl.members:
        width_bits = _const_int(member.width, analysis)
        c_type = _c_type_for_bits(width_bits) if width_bits is not None and width_bits > 0 else "uint64_t"
        bf_members.append(
            BitfieldMemberView(
                name=member.name,
                c_field_name=member.name,
                width_kind=type(member.width).__name__,
                c_type=c_type,
                width_bits=width_bits,
                has_expect=member.expect is not None,
                has_where=member.where is not None,
            )
        )

    return BitfieldView(
        name=decl.name,
        c_type_name=c_type_name,
        c_storage_type=c_storage,
        bit_order=decl.bit_order.value,
        byte_size=byte_size,
        members=bf_members,
    )


def _build_composite_view(
    decl: StructDecl | FormatDecl,
    module_name: str,
    kind: CompositeKind,
    analysis: AnalysisContext | None = None,
) -> CompositeView:
    base = _named_c_type(module_name, decl)
    comp_layout = analysis.layout.composites.get(decl) if analysis is not None else None
    byte_size = comp_layout.size if comp_layout is not None else None
    if byte_size is None and analysis is not None:
        byte_size = analysis.layout.type_sizes.get(decl)

    members: list[MemberView] = []
    for idx, item in enumerate(decl.members):
        match item:
            case Field():
                fl = comp_layout.fields.get(item) if comp_layout is not None else None
                members.append(
                    MemberView(
                        name=item.name,
                        c_name=item.name,
                        kind=MemberKind.FIELD,
                        ir_type_kind=type(item.type).__name__,
                        c_type=_c_type_for_ref(item.type, module_name),
                        offset=fl.offset if fl is not None else None,
                        size=fl.size if fl is not None else None,
                        declared_endian=item.endian.value if item.endian is not None else None,
                        has_condition=item.condition is not None,
                        has_repeat=item.repeat is not None,
                        has_switch=item.switch is not None,
                        has_checksum=item.checksum is not None,
                        has_expect=item.expect is not None,
                        has_where=item.where is not None,
                    )
                )
            case Padding():
                pad_size = _const_int(item.size, analysis)
                members.append(
                    MemberView(
                        name=f"pad_{idx}",
                        c_name=f"pad_{idx}",
                        kind=MemberKind.PADDING,
                        ir_type_kind="Padding",
                        c_type="uint8_t",
                        size=pad_size,
                    )
                )

    return CompositeView(
        name=decl.name,
        c_type_name=base,
        read_fn_name=f"bfsl_read_{module_name.lower()}_{decl.name.lower()}",
        free_fn_name=f"{base}_free",
        kind=kind,
        parse_fn_name=f"bfsl_parse_{decl.name.lower()}" if kind == CompositeKind.FORMAT else None,
        declared_endian=decl.endian.value if decl.endian is not None else None,
        byte_size=byte_size,
        members=members,
        validation_count=len(decl.validations),
        assertion_count=len(decl.assertions),
    )


def _build_union_view(
    decl: UnionDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
) -> UnionView:
    base = _named_c_type(module_name, decl)
    byte_size = analysis.layout.type_sizes.get(decl) if analysis is not None else None

    alternatives: list[UnionAlternativeView] = []
    for alt in decl.alternatives:
        alt_size: int | None = None
        if analysis is not None and isinstance(alt.type, NamedType) and isinstance(alt.type.target, Decl):
            alt_size = analysis.layout.type_sizes.get(alt.type.target)
        elif isinstance(alt.type, IntType):
            alt_size = alt.type.kind.size
        elif isinstance(alt.type, BytesType):
            alt_size = _const_int(alt.type.length, analysis)

        alternatives.append(
            UnionAlternativeView(
                name=alt.name,
                c_field_name=alt.name,
                ir_type_kind=type(alt.type).__name__,
                c_type=_c_type_for_ref(alt.type, module_name),
                size=alt_size,
            )
        )

    return UnionView(
        name=decl.name,
        c_type_name=base,
        read_fn_name=f"bfsl_read_{module_name.lower()}_{decl.name.lower()}",
        free_fn_name=f"{base}_free",
        byte_size=byte_size,
        alternatives=alternatives,
    )


def _build_field_steps(
    member: Field,
    decl_endian: Endian | None,
    analysis: AnalysisContext | None = None,
) -> list[Step]:
    if not isinstance(member.type, IntType):
        return []

    eff_endian = member.endian if member.endian is not None else decl_endian
    target = f"out->{member.name}"
    offset_expr = "cursor.pos"
    if analysis is not None:
        fl = analysis.layout.field_layout(member)
        if fl is not None and fl.offset is not None:
            offset_expr = str(fl.offset)

    steps: list[Step] = [
        ReadIntStep(
            field_name=member.name,
            c_target_expr=target,
            cursor_helper=_cursor_helper_for(member.type.kind, eff_endian),
            c_temp_type="uint64_t",
            c_field_type=_INT_KIND_TO_C[member.type.kind],
            offset_expr=offset_expr,
        )
    ]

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

    return steps


def build_parse_module_view(
    formats: Sequence[FormatDecl],
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
) -> ParseModuleView:
    return ParseModuleView(
        name=module_name,
        parse_functions=[build_parse_function_view(f, module_name, analysis) for f in formats],
    )


def build_parse_function_view(
    decl: FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
) -> ParseFunctionView:
    struct_c_type = _named_c_type(module_name, decl)
    fn_name = f"bfsl_parse_{decl.name.lower()}"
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
                    # TODO: resolve dynamic/expression padding size once semantic analysis is ready
                    continue

            case Field():
                field_steps = _build_field_steps(member, decl.endian, analysis)
                if not field_steps:
                    # TODO: implement other clauses/types once semantic analysis is implemented
                    continue

                if member.condition is not None:
                    steps.append(
                        ConditionGuardStep(
                            field_name=member.name,
                            # TODO: translate condition once semantic analysis is ready
                            c_condition_expr=None,
                            raw_cond_kind=type(member.condition).__name__,
                            body_steps=field_steps,
                        )
                    )
                else:
                    steps.extend(field_steps)

            case _:
                continue

    return ParseFunctionView(
        fn_name=fn_name,
        struct_c_type=struct_c_type,
        steps=steps,
    )


def build_module_view(
    module: Module,
    module_name: str = "module",
    analysis: AnalysisContext | None = None,
) -> ModuleView:
    upper_name = module_name.upper()
    constants: list[ConstantView] = []
    enums: list[EnumView] = []
    bitfields: list[BitfieldView] = []
    structs: list[CompositeView] = []
    formats: list[CompositeView] = []
    unions: list[UnionView] = []

    for decl in module.declarations:
        match decl:
            case ConstDecl():
                constants.append(_build_constant_view(decl, upper_name, analysis))
            case EnumDecl():
                enums.append(_build_enum_view(decl, module_name, analysis))
            case BitfieldDecl():
                bitfields.append(_build_bitfield_view(decl, module_name, analysis))
            case StructDecl():
                structs.append(_build_composite_view(decl, module_name, CompositeKind.STRUCT, analysis))
            case FormatDecl():
                formats.append(_build_composite_view(decl, module_name, CompositeKind.FORMAT, analysis))
            case UnionDecl():
                unions.append(_build_union_view(decl, module_name, analysis))

    return ModuleView(
        name=module_name,
        upper_name=upper_name,
        constants=constants,
        enums=enums,
        bitfields=bitfields,
        structs=structs,
        formats=formats,
        unions=unions,
    )
