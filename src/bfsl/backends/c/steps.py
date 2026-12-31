from __future__ import annotations

import enum
from dataclasses import dataclass, field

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
    READ_FIXED_BYTES = "read_fixed_bytes"
    READ_FIXED_ARRAY = "read_fixed_array"
    READ_REPEAT_ARRAY = "read_repeat_array"


@_step
class ReadIntStep:
    kind: StepKind = StepKind.READ_INT
    field_name: str = ""
    c_target_expr: str = ""
    cursor_helper: str = ""
    offset_expr: str = "cursor.pos"


@_step
class ReadBitfieldStep:
    kind: StepKind = StepKind.READ_BITFIELD
    field_name: str = ""
    c_target_expr: str = ""
    read_fn_name: str = ""
    offset_expr: str = "cursor.pos"


@_step
class ReadCompositeStep:
    kind: StepKind = StepKind.READ_COMPOSITE
    field_name: str = ""
    c_target_expr: str = ""
    read_fn_name: str = ""
    free_fn_name: str = ""
    offset_expr: str = "cursor.pos"


@_step
class CheckExpectIntStep:
    kind: StepKind = StepKind.CHECK_EXPECT_INT
    field_name: str = ""
    actual_expr: str = ""
    expected_literal: str = ""
    offset_expr: str = "cursor.pos"


@_step
class SkipPaddingStep:
    kind: StepKind = StepKind.SKIP_PADDING
    pad_name: str = ""
    length_expr: str | None = None
    raw_size_kind: str = ""


@_step
class ConditionGuardStep:
    kind: StepKind = StepKind.CONDITION_GUARD
    field_name: str = ""
    c_condition_expr: str | None = None
    raw_cond_kind: str = ""
    body_steps: list[Step] = field(default_factory=list)


@_step
class InitVecStep:
    kind: StepKind = StepKind.INIT_VEC
    field_name: str = ""
    vec_expr: str = ""
    elem_size_expr: str = "sizeof(uint8_t)"
    reserve_expr: str | None = None


@_step
class ReadBytesStep:
    kind: StepKind = StepKind.READ_BYTES
    field_name: str = ""
    vec_expr: str = ""
    length_expr: str | None = None
    raw_length_kind: str = ""
    offset_expr: str = "cursor.pos"


@_step
class CheckWhereStep:
    kind: StepKind = StepKind.CHECK_WHERE
    field_name: str = ""
    c_cond_expr: str | None = None
    raw_cond_kind: str = ""
    offset_expr: str = "cursor.pos"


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
    offset_expr: str = "cursor.pos"


@dataclass(frozen=True)
class SwitchCase:
    c_case_expr: str | None = None
    raw_case_kind: str = ""
    steps: list[Step] = field(default_factory=list)


@_step
class SwitchStep:
    kind: StepKind = StepKind.SWITCH
    field_name: str = ""
    c_selector_expr: str | None = None
    raw_selector_kind: str = ""
    cases: list[SwitchCase] = field(default_factory=list)
    default_steps: list[Step] = field(default_factory=list)
    offset_expr: str = "cursor.pos"


@_step
class ChecksumStep:
    kind: StepKind = StepKind.CHECKSUM
    field_name: str = ""
    offset_expr: str = "cursor.pos"
    length_expr: str | None = None
    expected_expr: str | None = None
    raw_spec_kind: str = ""


@_step
class CheckValidateStep:
    kind: StepKind = StepKind.CHECK_VALIDATE
    name: str = ""
    c_cond_expr: str | None = None
    raw_cond_kind: str = ""
    offset_expr: str = "cursor.pos"


@_step
class FreeValueStep:
    kind: StepKind = StepKind.FREE_VALUE
    target_expr: str = ""
    free_fn_name: str = ""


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
    offset_expr: str = "cursor.pos"


@_step
class ReadFixedArrayStep:
    kind: StepKind = StepKind.READ_FIXED_ARRAY
    field_name: str = ""
    target_expr: str = ""
    elem_c_type: str = "uint8_t"
    count: int = 0
    elem_steps: list[Step] = field(default_factory=list)
    elem_var_expr: str = "elem"
    offset_expr: str = "cursor.pos"


@_step
class ReadRepeatArrayStep:
    kind: StepKind = StepKind.READ_REPEAT_ARRAY
    field_name: str = ""
    vec_expr: str = ""
    elem_c_type: str = "uint8_t"
    repeat_kind: str = ""  # "while" | "until"
    cond_expr: str | None = None
    elem_steps: list[Step] = field(default_factory=list)
    elem_var_expr: str = "elem"
    offset_expr: str = "cursor.pos"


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
)
