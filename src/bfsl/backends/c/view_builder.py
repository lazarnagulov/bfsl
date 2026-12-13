from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from bfsl.backends.c.steps import CheckExpectIntStep, ConditionGuardStep, ReadIntStep, SkipPaddingStep, Step
from bfsl.ir.nodes import (
    BitfieldDecl,
    ConstDecl,
    Endian,
    EnumDecl,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    Module,
    Padding,
    StructDecl,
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


def _build_constant_view(decl: ConstDecl, upper_name: str, analysis: Any = None) -> ConstantView:
    # TODO: update once semantic analysis is finished (consts and data types)
    _ = analysis
    return ConstantView(
        name=decl.name,
        macro_name=f"BFSL_{upper_name}_{decl.name.upper()}",
        c_expr=_try_int_literal(decl.value),
        raw_kind=type(decl.value).__name__,
    )


def _build_enum_view(decl: EnumDecl, module_name: str, analysis: Any = None) -> EnumView:
    # TODO: update once semantic analysis is finished (expressions)
    _ = analysis
    c_type_name = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
    c_underlying = _INT_KIND_TO_C.get(decl.underlying, "uint8_t")
    members = [
        EnumMemberView(
            name=member.name,
            c_name=f"{c_type_name.upper()}_{member.name.upper()}",
            value_expr=_try_int_literal(member.value),
        )
        for member in decl.members
    ]
    return EnumView(
        name=decl.name,
        c_type_name=c_type_name,
        c_underlying_type=c_underlying,
        is_open=decl.open,
        members=members,
    )


def _build_bitfield_view(decl: BitfieldDecl, module_name: str, analysis: Any = None) -> BitfieldView:
    # TODO: update once semantic analysis is finished (bit-offsets, width)
    _ = analysis
    c_type_name = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
    c_storage = _INT_KIND_TO_C.get(decl.storage, "uint8_t")
    bf_members = [
        BitfieldMemberView(
            name=member.name,
            c_field_name=member.name,
            width_kind=type(member.width).__name__,
            has_expect=member.expect is not None,
            has_where=member.where is not None,
        )
        for member in decl.members
    ]
    return BitfieldView(
        name=decl.name,
        c_type_name=c_type_name,
        c_storage_type=c_storage,
        bit_order=decl.bit_order.value,
        members=bf_members,
    )


def _build_composite_view(
    decl: StructDecl | FormatDecl,
    module_name: str,
    kind: CompositeKind,
    analysis: Any = None,
) -> CompositeView:
    # TODO: update once semantic analysis is finished (effective endianness, layout)
    _ = analysis
    base = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
    members: list[MemberView] = []

    for idx, item in enumerate(decl.members):
        match item:
            case Field():
                members.append(
                    MemberView(
                        name=item.name,
                        c_name=item.name,
                        kind=MemberKind.FIELD,
                        ir_type_kind=type(item.type).__name__,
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
                members.append(
                    MemberView(
                        name=f"pad_{idx}",
                        c_name=f"pad_{idx}",
                        kind=MemberKind.PADDING,
                        ir_type_kind="Padding",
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
        members=members,
        validation_count=len(decl.validations),
        assertion_count=len(decl.assertions),
    )


def _build_union_view(decl: UnionDecl, module_name: str, analysis: Any = None) -> UnionView:
    # TODO: update once semantic analysis is finished (type resolution and needs_free)
    _ = analysis
    base = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
    alternatives = [
        UnionAlternativeView(
            name=alt.name,
            c_field_name=alt.name,
            ir_type_kind=type(alt.type).__name__,
        )
        for alt in decl.alternatives
    ]
    return UnionView(
        name=decl.name,
        c_type_name=base,
        read_fn_name=f"bfsl_read_{module_name.lower()}_{decl.name.lower()}",
        free_fn_name=f"{base}_free",
        alternatives=alternatives,
    )


def _build_field_steps(member: Field, decl_endian: Endian | None, analysis: Any = None) -> list[Step]:
    _ = analysis
    if not isinstance(member.type, IntType):
        return []

    eff_endian = member.endian if member.endian is not None else decl_endian
    target = f"out->{member.name}"
    steps: list[Step] = [
        ReadIntStep(
            field_name=member.name,
            c_target_expr=target,
            cursor_helper=_cursor_helper_for(member.type.kind, eff_endian),
            c_temp_type="uint64_t",
            c_field_type=_INT_KIND_TO_C[member.type.kind],
            offset_expr="cursor.pos",
        )
    ]

    if isinstance(member.expect, IntLiteral):
        steps.append(
            CheckExpectIntStep(
                field_name=member.name,
                actual_expr=target,
                expected_literal=str(member.expect.value),
                offset_expr="cursor.pos",
            )
        )

    return steps


def build_parse_module_view(
    formats: Sequence[FormatDecl],
    module_name: str = "module",
    analysis: Any = None,
) -> ParseModuleView:
    return ParseModuleView(
        name=module_name,
        parse_functions=[build_parse_function_view(f, module_name, analysis) for f in formats],
    )


def build_parse_function_view(decl: FormatDecl, module_name: str, analysis: Any = None) -> ParseFunctionView:
    _ = analysis
    struct_c_type = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
    fn_name = f"bfsl_parse_{decl.name.lower()}"
    steps: list[Step] = []

    for idx, member in enumerate(decl.members):
        match member:
            case Padding():
                pad_name = f"pad_{idx}"
                if isinstance(member.size, IntLiteral):
                    steps.append(
                        SkipPaddingStep(
                            pad_name=pad_name,
                            length_expr=str(member.size.value),
                            raw_size_kind=type(member.size).__name__,
                        )
                    )
                else:
                    # TODO: resolve dynamic/expression padding size once semantic analysis is ready
                    continue

            case Field():
                field_steps = _build_field_steps(member, decl.endian)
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
    analysis: Any = None,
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
