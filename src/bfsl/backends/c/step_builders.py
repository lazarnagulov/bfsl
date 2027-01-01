from __future__ import annotations

from collections.abc import Sequence

from bfsl.analysis.functions import FUNCTIONS, Function
from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import EmitError, ExprContext, ExprEmitter
from bfsl.backends.c.expr_context import (
    bind_bitfield_accesses,
    const_int,
    decl_kind_tag,
    emit_expr,
    emit_length_expr,
    make_layout_resolvers,
)
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.steps import (
    CheckExpectIntStep,
    ChecksumStep,
    CheckValidateStep,
    CheckWhereStep,
    CleanupStep,
    ConditionGuardStep,
    InitVecStep,
    ReadArrayStep,
    ReadBitfieldStep,
    ReadBytesStep,
    ReadCompositeStep,
    ReadFixedArrayStep,
    ReadFixedBytesStep,
    ReadIntStep,
    ReadRepeatArrayStep,
    SkipPaddingStep,
    Step,
    SwitchStep,
)
from bfsl.backends.c.steps import (
    SwitchCase as StepSwitchCase,
)
from bfsl.backends.c.view_models import ParseFunctionView, ParseModuleView
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    Call,
    Checksum,
    Decl,
    Endian,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    NamedType,
    Padding,
    Ref,
    Repeat,
    StructDecl,
    Switch,
    TypeRef,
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


def _named_c_type(module_name: str, target: Decl, formatter: NameFormatter) -> str:
    kind = decl_kind_tag(target)
    if kind is not None:
        return formatter.type_name(kind, module_name, target.name)
    return f"{formatter.prefix}{module_name.lower()}_{target.name.lower()}{formatter.type_suffix}"


def _field_offset_expr(member: Field, analysis: AnalysisContext | None) -> str:
    if analysis is not None:
        fl = analysis.layout.field_layout(member)
        if fl is not None and fl.offset is not None:
            return str(fl.offset)
    return "cursor.pos"


def _named_type_steps(
    target_expr: str,
    field_name: str,
    target: Decl,
    module_name: str,
    formatter: NameFormatter,
    offset_expr: str,
) -> tuple[str, list[Step]]:
    c_type = _named_c_type(module_name, target, formatter)
    kind_tag = decl_kind_tag(target)
    if kind_tag is None:
        return c_type, []
    read_fn = formatter.read_fn_name(kind_tag, module_name, target.name)
    if isinstance(target, BitfieldDecl):
        return c_type, [ReadBitfieldStep.from_target(field_name, target_expr, read_fn, offset_expr)]
    return c_type, [
        ReadCompositeStep.from_target(
            field_name, target_expr, read_fn, formatter.free_fn_name(c_type), offset_expr
        )
    ]


def _build_elem_steps(
    elem_type: TypeRef,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
) -> tuple[str, list[Step]]:
    match elem_type:
        case IntType(kind=kind):
            elem_c_type = _INT_KIND_TO_C.get(kind, "uint8_t")
            return elem_c_type, [ReadIntStep.for_element(_cursor_helper_for(kind, decl_endian))]
        case NamedType(target=Decl() as target):
            return _named_type_steps("elem", "elem", target, module_name, formatter, "cursor.pos")
        case _:
            return "uint8_t", []


def _build_type_read_steps(
    target_expr: str,
    field_name: str,
    type_ref: TypeRef,
    decl_endian: Endian | None,
    member_endian: Endian | None,
    expect_expr: Expr | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
    repeat: Repeat | None = None,
) -> list[Step]:
    match type_ref:
        case IntType(kind=kind):
            eff_endian = member_endian if member_endian is not None else decl_endian
            steps: list[Step] = [
                ReadIntStep.from_target(
                    field_name, target_expr, _cursor_helper_for(kind, eff_endian), offset_expr
                )
            ]
            expected_val = const_int(expect_expr, analysis)
            if expected_val is not None:
                steps.append(
                    CheckExpectIntStep.from_value(field_name, target_expr, expected_val, offset_expr)
                )
            return steps

        case BytesType(length=length_expr):
            const_len = const_int(length_expr, analysis)
            if const_len is not None and const_len >= 0:
                return [ReadFixedBytesStep.from_length(field_name, target_expr, const_len, offset_expr)]
            length_c = emit_length_expr(length_expr, analysis, emitter, ctx)
            return [
                InitVecStep.for_bytes(field_name, target_expr),
                ReadBytesStep.from_length(field_name, target_expr, length_expr, length_c, offset_expr),
            ]

        case ArrayType(element=element, count=count_expr):
            elem_c_type, elem_steps = _build_elem_steps(
                element, member_endian or decl_endian, module_name, formatter
            )
            const_count = const_int(count_expr, analysis)
            if const_count is not None and const_count > 0 and isinstance(element, (IntType, NamedType)):
                return [
                    ReadFixedArrayStep.from_elements(
                        field_name, target_expr, elem_c_type, const_count, elem_steps, offset_expr
                    )
                ]

            if count_expr is None:
                if repeat is None:
                    raise ValueError(f"Array field '{field_name}' has neither count nor repeat clause")
                repeat_ctx = ctx.for_element()
                cond_c = emit_expr(emitter, repeat.condition, repeat_ctx)
                return [
                    InitVecStep.for_elements(field_name, target_expr, elem_c_type),
                    ReadRepeatArrayStep.from_repeat(
                        field_name, target_expr, elem_c_type, repeat, cond_c, elem_steps, offset_expr
                    ),
                ]

            count_c = emit_length_expr(count_expr, analysis, emitter, ctx)
            return [
                InitVecStep.for_elements(field_name, target_expr, elem_c_type),
                ReadArrayStep.from_count(
                    field_name, target_expr, elem_c_type, count_expr, count_c, elem_steps, offset_expr
                ),
            ]

        case NamedType(target=Decl() as target):
            _, named_steps = _named_type_steps(
                target_expr, field_name, target, module_name, formatter, offset_expr
            )
            return named_steps

        case _:
            raise ValueError(f"Unsupported field type {type(type_ref).__name__} for '{field_name}'")


def _alternative_steps(
    alt: Ref | None,
    target_expr: str,
    field_name: str,
    module_name: str,
    formatter: NameFormatter,
    offset_expr: str,
) -> list[Step]:
    if alt is None or not isinstance(alt.target, Decl):
        return []
    _, steps = _named_type_steps(target_expr, field_name, alt.target, module_name, formatter, offset_expr)
    return steps


def _build_switch_step(
    switch: Switch,
    target_expr: str,
    field_name: str,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
) -> SwitchStep:
    cases: list[StepSwitchCase] = []
    for case in switch.cases:
        c_int = const_int(case.value, analysis)
        if c_int is None:
            raise ValueError(f"Switch case value for '{field_name}' must be a constant integer")
        cases.append(
            StepSwitchCase.from_value(
                case.value,
                c_int,
                _alternative_steps(
                    case.alternative, target_expr, field_name, module_name, formatter, offset_expr
                ),
            )
        )
    default_steps = _alternative_steps(
        switch.default, target_expr, field_name, module_name, formatter, offset_expr
    )
    selector_c = emit_expr(emitter, switch.discriminant, ctx)
    return SwitchStep.from_switch(switch, field_name, selector_c, cases, default_steps, offset_expr)


def _build_checksum_step(
    checksum: Checksum,
    field_name: str,
    offset_expr: str,
    analysis: AnalysisContext | None = None,
) -> ChecksumStep:
    length_expr: str | None = None
    effective_offset = offset_expr

    if analysis is not None and checksum.covers:
        offsets: list[int] = []
        ends: list[int] = []
        for ref in checksum.covers:
            target = ref.target
            if isinstance(target, Field):
                fl = analysis.layout.field_layout(target)
                if fl is not None and fl.offset is not None and fl.size is not None:
                    offsets.append(fl.offset)
                    ends.append(fl.offset + fl.size)
        if offsets and ends:
            start = min(offsets)
            effective_offset = str(start)
            length_expr = str(max(ends) - start)

    return ChecksumStep.from_checksum(checksum, field_name, effective_offset, length_expr)


def _build_field_steps(
    member: Field,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[Step]:
    target = f"out->{member.name}"
    offset_expr = _field_offset_expr(member, analysis)
    size_expr: Expr | None = None
    if isinstance(member.type, BytesType):
        size_expr = member.type.length
    elif isinstance(member.type, ArrayType):
        size_expr = member.type.count

    field_ctx, _ = bind_bitfield_accesses(size_expr, base_ctx, module_name, formatter, analysis)
    steps = _build_type_read_steps(
        target_expr=target,
        field_name=member.name,
        type_ref=member.type,
        decl_endian=decl_endian,
        member_endian=member.endian,
        expect_expr=member.expect,
        module_name=module_name,
        formatter=formatter,
        analysis=analysis,
        emitter=emitter,
        ctx=field_ctx,
        offset_expr=offset_expr,
        repeat=member.repeat,
    )
    if not steps:
        return []

    if member.where is not None:
        where_ctx = field_ctx.with_value(target)
        steps.append(
            CheckWhereStep.from_field(member, emit_expr(emitter, member.where, where_ctx), offset_expr)
        )

    if member.switch is not None:
        steps.append(
            _build_switch_step(
                member.switch,
                target,
                member.name,
                module_name,
                formatter,
                analysis,
                emitter,
                field_ctx,
                offset_expr,
            )
        )

    if member.checksum is not None:
        steps.append(_build_checksum_step(member.checksum, member.name, offset_expr, analysis))
    return steps


def _build_member_step(
    idx: int,
    member: Field | Padding,
    decl_endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[Step]:
    if isinstance(member, Padding):
        pad_len = const_int(member.size, analysis)
        if pad_len is None or pad_len < 0:
            raise ValueError(f"Padding 'pad_{idx}' has invalid or non-constant size")
        body_steps: list[Step] = [SkipPaddingStep.from_padding(idx, member, pad_len)]
        cond_expr = member.condition
        field_name = f"pad_{idx}"
        eff_ctx = base_ctx
    else:
        cond_expr = member.condition
        eff_ctx, _ = bind_bitfield_accesses(cond_expr, base_ctx, module_name, formatter, analysis)
        body_steps = _build_field_steps(
            member, decl_endian, module_name, formatter, analysis, emitter, eff_ctx
        )
        if not body_steps:
            return []
        field_name = member.name

    if cond_expr is not None:
        return [
            ConditionGuardStep.from_condition(
                field_name, cond_expr, emit_expr(emitter, cond_expr, eff_ctx), body_steps
            )
        ]
    return body_steps


def _build_validation_steps(
    validations: Sequence[Expr],
    emitter: ExprEmitter | None,
    base_ctx: ExprContext,
) -> list[CheckValidateStep]:
    return [
        CheckValidateStep.from_validation(idx, expr, emit_expr(emitter, expr, base_ctx))
        for idx, expr in enumerate(validations)
    ]


def build_composite_steps(
    decl: StructDecl | FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
    *,
    include_validations: bool = True,
    include_cleanup: bool = False,
) -> list[Step]:
    fmt = formatter or NameFormatter()
    struct_c_type = fmt.type_name(
        "format" if isinstance(decl, FormatDecl) else "struct",
        module_name,
        decl.name,
    )
    free_fn_name = fmt.free_fn_name(struct_c_type)
    emitter = ExprEmitter(analysis.semantics, fmt, layout=analysis.layout) if analysis is not None else None
    layout_resolvers = (
        make_layout_resolvers(decl, struct_c_type, module_name, fmt, analysis)
        if isinstance(decl, FormatDecl)
        else {}
    )

    def _layout_call(call: Call, fn: Function, ctx: ExprContext) -> str:
        resolver = layout_resolvers.get(fn.phase)
        if resolver is None:
            raise EmitError(call, f"no layout resolver for phase {fn.phase}")
        return resolver(call, fn, ctx)

    base_ctx = ExprContext(
        module_name=module_name,
        enclosing_decl=decl,
        field_base="out",
        layout_call_expr=_layout_call if analysis is not None and FUNCTIONS and layout_resolvers else None,
    )

    steps: list[Step] = []
    for idx, member in enumerate(decl.members):
        steps.extend(
            _build_member_step(idx, member, decl.endian, module_name, fmt, analysis, emitter, base_ctx)
        )
    if include_validations:
        validations = getattr(decl, "validations", ())
        steps.extend(_build_validation_steps(validations, emitter, base_ctx))
    if include_cleanup:
        steps.append(CleanupStep(free_fn_name=free_fn_name))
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
    steps = build_composite_steps(
        decl,
        module_name,
        analysis,
        fmt,
        include_validations=True,
        include_cleanup=True,
    )
    return ParseFunctionView(
        fn_name=fn_name,
        struct_c_type=struct_c_type,
        steps=steps,
    )
