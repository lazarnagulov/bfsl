from __future__ import annotations

from collections.abc import Sequence

from bfsl.backends import AnalysisContext
from bfsl.backends.c.expr import ByteOperand, ExprContext, ExprEmitter, bytes_equal_expr
from bfsl.backends.c.expr_context import (
    const_int,
    decl_kind_tag,
    emit_expr,
    emit_length_expr,
)
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.steps import (
    AssignStep,
    BoundedStep,
    CheckExpectBytesStep,
    CheckExpectIntStep,
    ChecksumStep,
    CheckValidateStep,
    CheckWhereStep,
    CleanupStep,
    ConditionGuardStep,
    DeclareRangeStep,
    DeclareRegionStep,
    FreeArrayStep,
    FreeUnionStep,
    FreeValueStep,
    FreeVecStep,
    InitVecStep,
    ReadArrayStep,
    ReadBitfieldStep,
    ReadBytesStep,
    ReadCompositeStep,
    ReadEnumStep,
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
from bfsl.backends.c.types import field_c_type_and_suffix
from bfsl.backends.c.view_models import ParseFunctionView, ParseModuleView
from bfsl.ir.nodes import (
    ArrayType,
    BitfieldDecl,
    BytesType,
    Decl,
    Endian,
    EnumDecl,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    Module,
    NamedType,
    Padding,
    Ref,
    Repeat,
    StructDecl,
    Switch,
    TypeRef,
    UnionAlternative,
    UnionDecl,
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
    return "cursor->pos"


def _inherited_endians(module: Module) -> dict[Decl, set[Endian]]:
    found: dict[Decl, set[Endian]] = {}

    def _visit_type(type_ref: TypeRef, endian: Endian) -> None:
        match type_ref:
            case ArrayType(element=element):
                _visit_type(element, endian)
            case NamedType(target=Decl() as target):
                _visit(target, endian)

    def _visit(decl: Decl, endian: Endian) -> None:
        match decl:
            case StructDecl() | FormatDecl():
                effective = decl.endian or endian
                if effective in found.setdefault(decl, set()):
                    return
                found[decl].add(effective)
                for member in decl.members:
                    if isinstance(member, Field):
                        _visit_type(member.type, member.endian or effective)
            case UnionDecl():
                for alternative in decl.alternatives:
                    _visit_type(alternative.type, endian)
            case BitfieldDecl():
                found.setdefault(decl, set()).add(endian)

    for decl in module.declarations:
        if isinstance(decl, FormatDecl):
            _visit(decl, Endian.LITTLE)
    for decl in module.declarations:
        if isinstance(decl, StructDecl) and decl.endian is not None and decl not in found:
            _visit(decl, decl.endian)
    return found


def bitfield_cursor_helper(decl: BitfieldDecl, analysis: AnalysisContext | None) -> str | None:
    used = _inherited_endians(analysis.semantics.module).get(decl, set()) if analysis is not None else set()
    if len(used) > 1 and decl.storage.size > 1:
        return None
    return _cursor_helper_for(decl.storage, next(iter(used), Endian.LITTLE))


def _depends_on_endian(type_ref: TypeRef, seen: frozenset[Decl] = frozenset()) -> bool:
    match type_ref:
        case IntType(kind=kind):
            return kind.size > 1
        case ArrayType(element=element):
            return _depends_on_endian(element, seen)
        case NamedType(target=EnumDecl(underlying=kind) | BitfieldDecl(storage=kind)):
            return kind.size > 1
        case NamedType(target=UnionDecl() as union):
            return any(_depends_on_endian(alt.type, seen) for alt in union.alternatives)
        case NamedType(target=StructDecl() as struct):
            if struct in seen or struct.endian is not None:
                return False
            return any(
                isinstance(m, Field) and m.endian is None and _depends_on_endian(m.type, seen | {struct})
                for m in struct.members
            )
        case _:
            return False


def _effective_endian(decl: StructDecl | FormatDecl, analysis: AnalysisContext | None) -> Endian | None:
    if decl.endian is not None or analysis is None:
        return decl.endian
    used = _inherited_endians(analysis.semantics.module).get(decl, set())
    if len(used) <= 1:
        return next(iter(used), None)
    if any(isinstance(m, Field) and m.endian is None and _depends_on_endian(m.type) for m in decl.members):
        raise ValueError(
            f"'{decl.name}' is used with both little and big endian; declare its endian explicitly"
        )
    return None


def _const_bytes(expr: Expr | None, analysis: AnalysisContext | None) -> bytes | None:
    if expr is None or analysis is None:
        return None
    value = analysis.semantics.value_of(expr)
    return value if isinstance(value, bytes) else None


def _bytes_match(target_expr: str, data: bytes, fixed: bool) -> str:
    storage = ByteOperand.from_storage(target_expr, len(data) if fixed else None)
    return bytes_equal_expr(storage, ByteOperand.from_constant(data))


def _bitfield_check_steps(
    target_expr: str,
    field_name: str,
    decl: BitfieldDecl,
    module_name: str,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    offset_expr: str,
) -> list[Step]:
    if emitter is None:
        return []
    steps: list[Step] = []
    for member in decl.members:
        if member.expect is None and member.where is None:
            continue
        value_c = emitter.bitfield_value(f"{target_expr}.raw", decl, member)
        expected = const_int(member.expect, analysis)
        if expected is not None:
            steps.append(
                CheckExpectIntStep.from_value(f"{field_name}.{member.name}", value_c, expected, offset_expr)
            )
        if member.where is not None:
            where_ctx = ExprContext(module_name=module_name, value_expr=value_c)
            condition = emit_expr(emitter, member.where, where_ctx)
            steps.append(CheckWhereStep.from_field(member, condition, offset_expr))
    return steps


def _named_type_steps(
    target_expr: str,
    field_name: str,
    target: Decl,
    endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    offset_expr: str,
) -> tuple[str, list[Step]]:
    c_type = _named_c_type(module_name, target, formatter)
    kind_tag = decl_kind_tag(target)
    if kind_tag is None:
        return c_type, []
    if isinstance(target, EnumDecl):
        allowed = [formatter.enum_member_name(c_type, member.name) for member in target.members]
        return c_type, [
            ReadEnumStep.from_enum(
                target,
                field_name,
                target_expr,
                c_type,
                _INT_KIND_TO_C[target.underlying],
                _cursor_helper_for(target.underlying, endian),
                allowed,
                offset_expr,
            )
        ]
    read_fn = formatter.read_fn_name(kind_tag, module_name, target.name)
    if isinstance(target, BitfieldDecl):
        if target.storage.size == 1:
            read: Step = ReadBitfieldStep.from_target(field_name, target_expr, read_fn, offset_expr)
        else:
            helper = _cursor_helper_for(target.storage, endian)
            read = ReadIntStep.from_target(field_name, f"{target_expr}.raw", helper, offset_expr)
        checks = _bitfield_check_steps(
            target_expr, field_name, target, module_name, analysis, emitter, offset_expr
        )
        return c_type, [read, *checks]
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
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
) -> tuple[str, list[Step]]:
    match elem_type:
        case IntType(kind=kind):
            elem_c_type = _INT_KIND_TO_C.get(kind, "uint8_t")
            return elem_c_type, [ReadIntStep.for_element(_cursor_helper_for(kind, decl_endian))]
        case NamedType(target=Decl() as target):
            return _named_type_steps(
                "elem", "elem", target, decl_endian, module_name, formatter, analysis, emitter, "cursor->pos"
            )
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
            expected = _const_bytes(expect_expr, analysis)
            const_len = const_int(length_expr, analysis)
            if const_len is not None and const_len >= 0:
                fixed: list[Step] = [
                    ReadFixedBytesStep.from_length(field_name, target_expr, const_len, offset_expr)
                ]
                if expected:
                    match_c = _bytes_match(target_expr, expected, True)
                    fixed.append(CheckExpectBytesStep.from_condition(field_name, match_c, offset_expr))
                return fixed
            length_c = emit_length_expr(length_expr, analysis, emitter, ctx)
            dynamic: list[Step] = [
                InitVecStep.for_bytes(field_name, target_expr),
                ReadBytesStep.from_length(field_name, target_expr, length_expr, length_c, offset_expr),
            ]
            if expected is not None:
                match_c = _bytes_match(target_expr, expected, False)
                dynamic.append(CheckExpectBytesStep.from_condition(field_name, match_c, offset_expr))
            return dynamic

        case ArrayType(element=element, count=count_expr):
            elem_c_type, elem_steps = _build_elem_steps(
                element, member_endian or decl_endian, module_name, formatter, analysis, emitter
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
                target_expr,
                field_name,
                target,
                member_endian or decl_endian,
                module_name,
                formatter,
                analysis,
                emitter,
                offset_expr,
            )
            expected_int = const_int(expect_expr, analysis)
            if isinstance(target, EnumDecl) and expected_int is not None:
                named_steps.append(
                    CheckExpectIntStep.from_value(field_name, target_expr, expected_int, offset_expr)
                )
            return named_steps

        case _:
            raise ValueError(f"Unsupported field type {type(type_ref).__name__} for '{field_name}'")


def _alternative_steps(
    ref: Ref | None,
    union: UnionDecl,
    target_expr: str,
    tag_expr: str,
    field_name: str,
    endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
) -> list[Step]:
    if ref is None or not isinstance(ref.target, UnionAlternative):
        return []
    union_c_type = formatter.type_name("union", module_name, union.name)
    tag = formatter.enum_member_name(union_c_type, ref.target.name)
    return [
        AssignStep.from_value(tag_expr, tag),
        *_build_type_read_steps(
            target_expr=f"{target_expr}.{ref.target.name}",
            field_name=field_name,
            type_ref=ref.target.type,
            decl_endian=endian,
            member_endian=None,
            expect_expr=None,
            module_name=module_name,
            formatter=formatter,
            analysis=analysis,
            emitter=emitter,
            ctx=ctx,
            offset_expr=offset_expr,
        ),
    ]


def _case_condition(
    switch: Switch,
    value: Expr,
    selector_c: str,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
) -> str:
    data = _const_bytes(value, analysis)
    if data is not None and emitter is not None:
        selector = emitter.byte_operand(switch.discriminant, ctx)
        return bytes_equal_expr(selector, ByteOperand.from_constant(data))
    return f"({selector_c}) == ({const_int(value, analysis)})"


def _build_switch_step(
    switch: Switch,
    union: UnionDecl,
    target_expr: str,
    tag_expr: str,
    field_name: str,
    endian: Endian | None,
    module_name: str,
    formatter: NameFormatter,
    analysis: AnalysisContext | None,
    emitter: ExprEmitter | None,
    ctx: ExprContext,
    offset_expr: str,
) -> SwitchStep:
    selector_c = emit_expr(emitter, switch.discriminant, ctx)
    shared = (
        union,
        target_expr,
        tag_expr,
        field_name,
        endian,
        module_name,
        formatter,
        analysis,
        emitter,
        ctx,
    )
    cases = [
        StepSwitchCase.from_value(
            case.value,
            _case_condition(switch, case.value, selector_c, analysis, emitter, ctx),
            _alternative_steps(case.alternative, *shared, offset_expr),
        )
        for case in switch.cases
    ]
    default_steps = _alternative_steps(switch.default, *shared, offset_expr)
    return SwitchStep.from_switch(switch, field_name, cases, default_steps, offset_expr)


def _covered_fields(member: Field) -> list[Field]:
    if member.checksum is None:
        return []
    return [ref.target for ref in member.checksum.covers if isinstance(ref.target, Field)]


def _is_contiguous(decl: StructDecl | FormatDecl, covered: list[Field]) -> bool:
    if not covered:
        return True
    start = decl.members.index(covered[0])
    return decl.members[start : start + len(covered)] == covered


def _checksum_ranges(
    decl: StructDecl | FormatDecl,
) -> tuple[list[str], dict[Field, list[str]], dict[Field, list[str]]]:
    names: dict[str, None] = {}
    starts: dict[Field, dict[str, None]] = {}
    ends: dict[Field, dict[str, None]] = {}
    for member in decl.members:
        if not isinstance(member, Field) or member.checksum is None:
            continue
        covered = _covered_fields(member)
        if _is_contiguous(decl, covered):
            name = f"covered_{member.name}"
            names[name] = None
            if covered:
                starts.setdefault(covered[0], {})[f"{name}[0]"] = None
                ends.setdefault(covered[-1], {})[f"{name}[1]"] = None
            continue
        for target in covered:
            name = f"range_{target.name}"
            names[name] = None
            starts.setdefault(target, {})[f"{name}[0]"] = None
            ends.setdefault(target, {})[f"{name}[1]"] = None
    return (
        list(names),
        {field: list(marks) for field, marks in starts.items()},
        {field: list(marks) for field, marks in ends.items()},
    )


def _build_field_steps(
    decl: StructDecl | FormatDecl,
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
    union = member.type.target if isinstance(member.type, NamedType) else None

    if member.switch is not None and isinstance(union, UnionDecl):
        steps: list[Step] = [
            _build_switch_step(
                member.switch,
                union,
                target,
                f"{target}_alternative",
                member.name,
                member.endian or decl_endian,
                module_name,
                formatter,
                analysis,
                emitter,
                base_ctx,
                offset_expr,
            )
        ]
    else:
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
            ctx=base_ctx,
            offset_expr=offset_expr,
            repeat=member.repeat,
        )
    if not steps:
        return []

    if member.where is not None:
        where_ctx = base_ctx.with_value(target, member.type)
        steps.append(
            CheckWhereStep.from_field(member, emit_expr(emitter, member.where, where_ctx), offset_expr)
        )

    if member.size is not None:
        length_c = emit_length_expr(member.size, analysis, emitter, base_ctx)
        steps = [BoundedStep.from_field(member, length_c, steps, offset_expr)]

    if member.checksum is not None:
        covered = _covered_fields(member)
        contiguous = _is_contiguous(decl, covered)
        range_names = (
            [f"covered_{member.name}"] if contiguous else [f"range_{field.name}" for field in covered]
        )
        steps.append(
            ChecksumStep.from_checksum(
                member.checksum, member.name, target, range_names, contiguous, offset_expr
            )
        )
    return steps


def _build_member_step(
    decl: StructDecl | FormatDecl,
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
    else:
        cond_expr = member.condition
        body_steps = _build_field_steps(
            decl, member, decl_endian, module_name, formatter, analysis, emitter, base_ctx
        )
        if not body_steps:
            return []
        field_name = member.name

    if cond_expr is not None:
        return [
            ConditionGuardStep.from_condition(
                field_name, cond_expr, emit_expr(emitter, cond_expr, base_ctx), body_steps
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

    base_ctx = ExprContext(
        module_name=module_name,
        enclosing_decl=decl,
        field_base="out",
    )

    endian = _effective_endian(decl, analysis)
    fields = [member for member in decl.members if isinstance(member, Field)]
    range_names, range_starts, range_ends = _checksum_ranges(decl)
    steps: list[Step] = [DeclareRegionStep.from_field(member) for member in fields if member.size is not None]
    steps.extend(DeclareRangeStep.from_name(name) for name in range_names)
    for idx, member in enumerate(decl.members):
        steps.extend(AssignStep.from_value(mark, "cursor->pos") for mark in range_starts.get(member, []))
        steps.extend(
            _build_member_step(decl, idx, member, endian, module_name, fmt, analysis, emitter, base_ctx)
        )
        steps.extend(AssignStep.from_value(mark, "cursor->pos") for mark in range_ends.get(member, []))
    if include_validations:
        validations = getattr(decl, "validations", ())
        steps.extend(_build_validation_steps(validations, emitter, base_ctx))
    if include_cleanup:
        steps.append(CleanupStep(free_fn_name=free_fn_name))
    return steps


def _owns_memory(type_ref: TypeRef, analysis: AnalysisContext | None, seen: frozenset[Decl]) -> bool:
    match type_ref:
        case BytesType(length=length):
            return const_int(length, analysis) is None
        case ArrayType(element=element, count=count):
            n = const_int(count, analysis)
            return n is None or n <= 0 or _owns_memory(element, analysis, seen)
        case NamedType(target=StructDecl() as struct):
            return struct in seen or any(
                isinstance(m, Field) and _owns_memory(m.type, analysis, seen | {struct})
                for m in struct.members
            )
        case NamedType(target=UnionDecl() as union):
            return any(_owns_memory(alt.type, analysis, seen) for alt in union.alternatives)
        case _:
            return False


def _free_type_steps(
    target_expr: str,
    tag_expr: str,
    type_ref: TypeRef,
    module_name: str,
    analysis: AnalysisContext | None,
    formatter: NameFormatter,
) -> list[Step]:
    if not _owns_memory(type_ref, analysis, frozenset()):
        return []
    match type_ref:
        case ArrayType(element=element, count=count):
            _, _, storage = field_c_type_and_suffix(type_ref, module_name, formatter, analysis)
            const_count = const_int(count, analysis)
            if const_count is not None and storage == "inline":
                body = _free_type_steps(
                    f"{target_expr}[i]", tag_expr, element, module_name, analysis, formatter
                )
                return [FreeArrayStep.from_elements(const_count, body)]
            if (
                isinstance(element, NamedType)
                and isinstance(element.target, StructDecl)
                and _owns_memory(element, analysis, frozenset())
            ):
                c_type = _named_c_type(module_name, element.target, formatter)
                return [FreeVecStep.from_target(target_expr, f"{formatter.free_fn_name(c_type)}_elem")]
            return [FreeVecStep.from_target(target_expr)]
        case NamedType(target=StructDecl() as struct):
            c_type = _named_c_type(module_name, struct, formatter)
            return [FreeValueStep.from_target(target_expr, formatter.free_fn_name(c_type))]
        case NamedType(target=UnionDecl() as union):
            union_c_type = formatter.type_name("union", module_name, union.name)
            cases: list[StepSwitchCase] = []
            for alt in union.alternatives:
                body = _free_type_steps(
                    f"{target_expr}.{alt.name}", tag_expr, alt.type, module_name, analysis, formatter
                )
                if body:
                    tag = formatter.enum_member_name(union_c_type, alt.name)
                    cases.append(StepSwitchCase.for_condition(f"{tag_expr} == {tag}", body))
            return [FreeUnionStep.from_cases(cases)]
        case _:
            return [FreeVecStep.from_target(target_expr)]


def build_free_steps(
    decl: StructDecl | FormatDecl,
    module_name: str,
    analysis: AnalysisContext | None = None,
    formatter: NameFormatter | None = None,
) -> list[Step]:
    fmt = formatter or NameFormatter()
    steps: list[Step] = []
    for member in decl.members:
        if isinstance(member, Field):
            target = f"value->{member.name}"
            steps.extend(
                _free_type_steps(target, f"{target}_alternative", member.type, module_name, analysis, fmt)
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
