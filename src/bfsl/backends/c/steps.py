from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Self

from bfsl.ir.nodes import BitfieldMember, Checksum, EnumDecl, Expr, Field, Padding, Repeat, RepeatKind, Switch

_step = dataclass(frozen=True)


class StepKind(enum.StrEnum):
    READ_INT = "read_int"
    READ_BITFIELD = "read_bitfield"
    READ_COMPOSITE = "read_composite"
    CHECK_EXPECT_INT = "check_expect_int"
    SKIP_PADDING = "skip_padding"
    CONDITION_GUARD = "condition_guard"
    INIT_VEC = "init_vec"
    READ_BYTES = "read_bytes"
    CHECK_WHERE = "check_where"
    READ_ARRAY = "read_array"
    SWITCH = "switch"
    CHECKSUM = "checksum"
    CHECK_VALIDATE = "check_validate"
    FREE_VALUE = "free_value"
    CLEANUP = "cleanup"
    READ_ENUM = "read_enum"
    CHECK_EXPECT_BYTES = "check_expect_bytes"
    ASSIGN = "assign"
    DECLARE_REGION = "declare_region"
    DECLARE_RANGE = "declare_range"
    BOUNDED = "bounded"
    FREE_VEC = "free_vec"
    FREE_ARRAY = "free_array"
    FREE_UNION = "free_union"
    READ_FIXED_BYTES = "read_fixed_bytes"
    READ_FIXED_ARRAY = "read_fixed_array"
    READ_REPEAT_ARRAY = "read_repeat_array"


@_step
class ReadIntStep:
    kind: StepKind = StepKind.READ_INT
    field_name: str = ""
    c_target_expr: str = ""
    cursor_helper: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_target(cls, field_name: str, target_expr: str, cursor_helper: str, offset_expr: str) -> Self:
        return cls(
            field_name=field_name,
            c_target_expr=target_expr,
            cursor_helper=cursor_helper,
            offset_expr=offset_expr,
        )

    @classmethod
    def for_element(cls, cursor_helper: str) -> Self:
        return cls(field_name="elem", c_target_expr="elem", cursor_helper=cursor_helper)


@_step
class ReadBitfieldStep:
    kind: StepKind = StepKind.READ_BITFIELD
    field_name: str = ""
    c_target_expr: str = ""
    read_fn_name: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_target(cls, field_name: str, target_expr: str, read_fn_name: str, offset_expr: str) -> Self:
        return cls(
            field_name=field_name,
            c_target_expr=target_expr,
            read_fn_name=read_fn_name,
            offset_expr=offset_expr,
        )


@_step
class ReadCompositeStep:
    kind: StepKind = StepKind.READ_COMPOSITE
    field_name: str = ""
    c_target_expr: str = ""
    read_fn_name: str = ""
    free_fn_name: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_target(
        cls,
        field_name: str,
        target_expr: str,
        read_fn_name: str,
        free_fn_name: str,
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            c_target_expr=target_expr,
            read_fn_name=read_fn_name,
            free_fn_name=free_fn_name,
            offset_expr=offset_expr,
        )


@_step
class CheckExpectIntStep:
    kind: StepKind = StepKind.CHECK_EXPECT_INT
    field_name: str = ""
    actual_expr: str = ""
    expected_literal: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_value(cls, field_name: str, target_expr: str, expected_value: int, offset_expr: str) -> Self:
        return cls(
            field_name=field_name,
            actual_expr=target_expr,
            expected_literal=str(expected_value),
            offset_expr=offset_expr,
        )


@_step
class SkipPaddingStep:
    kind: StepKind = StepKind.SKIP_PADDING
    pad_name: str = ""
    length_expr: str | None = None
    raw_size_kind: str = ""

    @classmethod
    def from_padding(cls, idx: int, padding: Padding, pad_len: int) -> Self:
        return cls(pad_name=f"pad_{idx}", length_expr=str(pad_len), raw_size_kind=type(padding.size).__name__)


@_step
class ConditionGuardStep:
    kind: StepKind = StepKind.CONDITION_GUARD
    field_name: str = ""
    c_condition_expr: str | None = None
    raw_cond_kind: str = ""
    body_steps: list[Step] = field(default_factory=list)

    @classmethod
    def from_condition(
        cls,
        field_name: str,
        condition: Expr,
        c_condition_expr: str,
        body_steps: list[Step],
    ) -> Self:
        return cls(
            field_name=field_name,
            c_condition_expr=c_condition_expr,
            raw_cond_kind=type(condition).__name__,
            body_steps=body_steps,
        )


@_step
class InitVecStep:
    kind: StepKind = StepKind.INIT_VEC
    field_name: str = ""
    vec_expr: str = ""
    elem_size_expr: str = "sizeof(uint8_t)"
    reserve_expr: str | None = None

    @classmethod
    def for_bytes(cls, field_name: str, vec_expr: str) -> Self:
        return cls(field_name=field_name, vec_expr=vec_expr)

    @classmethod
    def for_elements(cls, field_name: str, vec_expr: str, elem_c_type: str) -> Self:
        return cls(field_name=field_name, vec_expr=vec_expr, elem_size_expr=f"sizeof({elem_c_type})")


@_step
class ReadBytesStep:
    kind: StepKind = StepKind.READ_BYTES
    field_name: str = ""
    vec_expr: str = ""
    length_expr: str | None = None
    raw_length_kind: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_length(
        cls,
        field_name: str,
        vec_expr: str,
        length: Expr,
        length_expr: str,
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            vec_expr=vec_expr,
            length_expr=length_expr,
            raw_length_kind=type(length).__name__,
            offset_expr=offset_expr,
        )


@_step
class CheckWhereStep:
    kind: StepKind = StepKind.CHECK_WHERE
    field_name: str = ""
    c_cond_expr: str | None = None
    raw_cond_kind: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_field(cls, member: Field | BitfieldMember, c_cond_expr: str, offset_expr: str) -> Self:
        return cls(
            field_name=member.name,
            c_cond_expr=c_cond_expr,
            raw_cond_kind=type(member.where).__name__,
            offset_expr=offset_expr,
        )


@_step
class ReadArrayStep:
    kind: StepKind = StepKind.READ_ARRAY
    field_name: str = ""
    vec_expr: str = ""
    elem_c_type: str = "uint8_t"
    count_expr: str | None = None
    raw_count_kind: str = ""
    elem_steps: list[Step] = field(default_factory=list)
    elem_var_expr: str = "elem"
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_count(
        cls,
        field_name: str,
        vec_expr: str,
        elem_c_type: str,
        count: Expr,
        count_expr: str,
        elem_steps: list[Step],
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            vec_expr=vec_expr,
            elem_c_type=elem_c_type,
            count_expr=count_expr,
            raw_count_kind=type(count).__name__,
            elem_steps=elem_steps,
            offset_expr=offset_expr,
        )


@dataclass(frozen=True)
class SwitchCase:
    c_cond_expr: str = ""
    raw_case_kind: str = ""
    steps: list[Step] = field(default_factory=list)

    @classmethod
    def from_value(cls, value: Expr, c_cond_expr: str, steps: list[Step]) -> Self:
        return cls(
            c_cond_expr=c_cond_expr,
            raw_case_kind=type(value).__name__,
            steps=steps,
        )

    @classmethod
    def for_condition(cls, c_cond_expr: str, steps: list[Step]) -> Self:
        return cls(
            c_cond_expr=c_cond_expr,
            steps=steps,
        )


@_step
class SwitchStep:
    kind: StepKind = StepKind.SWITCH
    field_name: str = ""
    raw_selector_kind: str = ""
    cases: list[SwitchCase] = field(default_factory=list)
    default_steps: list[Step] = field(default_factory=list)
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_switch(
        cls,
        switch: Switch,
        field_name: str,
        cases: list[SwitchCase],
        default_steps: list[Step],
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            raw_selector_kind=type(switch.discriminant).__name__,
            cases=cases,
            default_steps=default_steps,
            offset_expr=offset_expr,
        )


@_step
class ChecksumStep:
    kind: StepKind = StepKind.CHECKSUM
    field_name: str = ""
    offset_expr: str = "cursor->pos"
    expected_expr: str = ""
    range_names: list[str] = field(default_factory=list)
    is_contiguous: bool = True
    raw_spec_kind: str = ""

    @classmethod
    def from_checksum(
        cls,
        checksum: Checksum,
        field_name: str,
        expected_expr: str,
        range_names: list[str],
        is_contiguous: bool,
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            offset_expr=offset_expr,
            expected_expr=expected_expr,
            range_names=range_names,
            is_contiguous=is_contiguous,
            raw_spec_kind=checksum.algorithm,
        )


@_step
class CheckValidateStep:
    kind: StepKind = StepKind.CHECK_VALIDATE
    name: str = ""
    c_cond_expr: str | None = None
    raw_cond_kind: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_validation(cls, idx: int, expr: Expr, c_cond_expr: str) -> Self:
        return cls(name=f"validation_{idx}", c_cond_expr=c_cond_expr, raw_cond_kind=type(expr).__name__)


@_step
class FreeValueStep:
    kind: StepKind = StepKind.FREE_VALUE
    target_expr: str = ""
    free_fn_name: str = ""

    @classmethod
    def from_target(cls, target_expr: str, free_fn_name: str) -> Self:
        return cls(
            target_expr=target_expr,
            free_fn_name=free_fn_name,
        )


@_step
class CleanupStep:
    kind: StepKind = StepKind.CLEANUP
    free_fn_name: str = ""


@_step
class ReadFixedBytesStep:
    kind: StepKind = StepKind.READ_FIXED_BYTES
    field_name: str = ""
    target_expr: str = ""
    length: int = 0
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_length(cls, field_name: str, target_expr: str, length: int, offset_expr: str) -> Self:
        return cls(field_name=field_name, target_expr=target_expr, length=length, offset_expr=offset_expr)


@_step
class ReadFixedArrayStep:
    kind: StepKind = StepKind.READ_FIXED_ARRAY
    field_name: str = ""
    target_expr: str = ""
    elem_c_type: str = "uint8_t"
    count: int = 0
    elem_steps: list[Step] = field(default_factory=list)
    elem_var_expr: str = "elem"
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_elements(
        cls,
        field_name: str,
        target_expr: str,
        elem_c_type: str,
        count: int,
        elem_steps: list[Step],
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            target_expr=target_expr,
            elem_c_type=elem_c_type,
            count=count,
            elem_steps=elem_steps,
            offset_expr=offset_expr,
        )


@_step
class ReadRepeatArrayStep:
    kind: StepKind = StepKind.READ_REPEAT_ARRAY
    field_name: str = ""
    vec_expr: str = ""
    elem_c_type: str = "uint8_t"
    repeat_kind: RepeatKind | None = None
    cond_expr: str | None = None
    elem_steps: list[Step] = field(default_factory=list)
    elem_var_expr: str = "elem"
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_repeat(
        cls,
        field_name: str,
        vec_expr: str,
        elem_c_type: str,
        repeat: Repeat,
        cond_expr: str,
        elem_steps: list[Step],
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            vec_expr=vec_expr,
            elem_c_type=elem_c_type,
            repeat_kind=repeat.kind,
            cond_expr=cond_expr,
            elem_steps=elem_steps,
            offset_expr=offset_expr,
        )


@_step
class ReadEnumStep:
    kind: StepKind = StepKind.READ_ENUM
    field_name: str = ""
    c_target_expr: str = ""
    enum_c_type: str = ""
    raw_c_type: str = "uint8_t"
    cursor_helper: str = ""
    allowed: list[str] = field(default_factory=list)
    is_open: bool = False
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_enum(
        cls,
        decl: EnumDecl,
        field_name: str,
        target_expr: str,
        enum_c_type: str,
        raw_c_type: str,
        cursor_helper: str,
        allowed: list[str],
        offset_expr: str,
    ) -> Self:
        return cls(
            field_name=field_name,
            c_target_expr=target_expr,
            enum_c_type=enum_c_type,
            raw_c_type=raw_c_type,
            cursor_helper=cursor_helper,
            allowed=allowed,
            is_open=decl.open,
            offset_expr=offset_expr,
        )


@_step
class CheckExpectBytesStep:
    kind: StepKind = StepKind.CHECK_EXPECT_BYTES
    field_name: str = ""
    c_cond_expr: str = ""
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_condition(cls, field_name: str, c_cond_expr: str, offset_expr: str) -> Self:
        return cls(
            field_name=field_name,
            c_cond_expr=c_cond_expr,
            offset_expr=offset_expr,
        )


@_step
class AssignStep:
    kind: StepKind = StepKind.ASSIGN
    target_expr: str = ""
    value_expr: str = ""

    @classmethod
    def from_value(cls, target_expr: str, value_expr: str) -> Self:
        return cls(
            target_expr=target_expr,
            value_expr=value_expr,
        )


@_step
class DeclareRegionStep:
    kind: StepKind = StepKind.DECLARE_REGION
    name: str = ""

    @classmethod
    def from_field(cls, member: Field) -> Self:
        return cls(
            name=f"region_{member.name}",
        )


@_step
class DeclareRangeStep:
    kind: StepKind = StepKind.DECLARE_RANGE
    name: str = ""

    @classmethod
    def from_name(cls, name: str) -> Self:
        return cls(
            name=name,
        )


@_step
class BoundedStep:
    kind: StepKind = StepKind.BOUNDED
    field_name: str = ""
    region_name: str = ""
    length_expr: str = ""
    body_steps: list[Step] = field(default_factory=list)
    offset_expr: str = "cursor->pos"

    @classmethod
    def from_field(cls, member: Field, length_expr: str, body_steps: list[Step], offset_expr: str) -> Self:
        return cls(
            field_name=member.name,
            region_name=f"region_{member.name}",
            length_expr=length_expr,
            body_steps=body_steps,
            offset_expr=offset_expr,
        )


@_step
class FreeVecStep:
    kind: StepKind = StepKind.FREE_VEC
    target_expr: str = ""
    elem_free_fn_name: str = "NULL"

    @classmethod
    def from_target(cls, target_expr: str, elem_free_fn_name: str = "NULL") -> Self:
        return cls(
            target_expr=target_expr,
            elem_free_fn_name=elem_free_fn_name,
        )


@_step
class FreeArrayStep:
    kind: StepKind = StepKind.FREE_ARRAY
    count: int = 0
    body_steps: list[Step] = field(default_factory=list)

    @classmethod
    def from_elements(cls, count: int, body_steps: list[Step]) -> Self:
        return cls(
            count=count,
            body_steps=body_steps,
        )


@_step
class FreeUnionStep:
    kind: StepKind = StepKind.FREE_UNION
    cases: list[SwitchCase] = field(default_factory=list)

    @classmethod
    def from_cases(cls, cases: list[SwitchCase]) -> Self:
        return cls(
            cases=cases,
        )


Step = (
    ReadIntStep
    | ReadBitfieldStep
    | ReadCompositeStep
    | CheckExpectIntStep
    | SkipPaddingStep
    | ConditionGuardStep
    | InitVecStep
    | ReadBytesStep
    | CheckWhereStep
    | ReadArrayStep
    | SwitchStep
    | ChecksumStep
    | CheckValidateStep
    | FreeValueStep
    | CleanupStep
    | ReadFixedBytesStep
    | ReadFixedArrayStep
    | ReadRepeatArrayStep
    | ReadEnumStep
    | CheckExpectBytesStep
    | AssignStep
    | DeclareRegionStep
    | DeclareRangeStep
    | BoundedStep
    | FreeVecStep
    | FreeArrayStep
    | FreeUnionStep
)
