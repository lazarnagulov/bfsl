from __future__ import annotations

import enum
from dataclasses import dataclass, field

_step = dataclass(frozen=True)


class StepKind(enum.StrEnum):
    READ_INT = "read_int"
    CHECK_EXPECT_INT = "check_expect_int"
    SKIP_PADDING = "skip_padding"
    CONDITION_GUARD = "condition_guard"


@_step
class ReadIntStep:
    kind: StepKind = StepKind.READ_INT
    field_name: str = ""
    c_target_expr: str = ""
    cursor_helper: str = ""
    c_temp_type: str = "uint64_t"
    c_field_type: str = "uint16_t"
    offset_expr: str = "0"


@_step
class CheckExpectIntStep:
    kind: StepKind = StepKind.CHECK_EXPECT_INT
    field_name: str = ""
    actual_expr: str = ""
    expected_literal: str = ""
    offset_expr: str = "0"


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


Step = ReadIntStep | CheckExpectIntStep | SkipPaddingStep | ConditionGuardStep
