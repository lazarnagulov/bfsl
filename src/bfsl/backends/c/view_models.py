import enum
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any

from bfsl.backends.c.steps import Step

_view = dataclass(frozen=True)


class MemberKind(enum.StrEnum):
    FIELD = "field"
    PADDING = "padding"


class CompositeKind(enum.StrEnum):
    STRUCT = "struct"
    FORMAT = "format"


class View:
    def template_context(self) -> dict[str, Any]:
        if not is_dataclass(self):
            raise TypeError(f"{type(self).__name__} must be a dataclass")
        return {f.name: getattr(self, f.name) for f in fields(self)}


@_view
class ConstantView(View):
    name: str
    macro_name: str
    c_expr: str | None = None
    raw_kind: str = ""


@_view
class EnumMemberView(View):
    name: str
    c_name: str
    value_expr: str | None = None


@_view
class EnumView(View):
    name: str
    c_type_name: str
    c_underlying_type: str
    is_open: bool = False
    members: list[EnumMemberView] = field(default_factory=list)


@_view
class BitfieldMemberView(View):
    name: str
    c_field_name: str
    width_kind: str
    c_type: str = "uint64_t"
    width_bits: int | None = None
    has_expect: bool = False
    has_where: bool = False


@_view
class BitfieldView(View):
    name: str
    c_type_name: str
    c_storage_type: str
    bit_order: str
    byte_size: int | None = None
    members: list[BitfieldMemberView] = field(default_factory=list)


@_view
class MemberView(View):
    name: str
    c_name: str
    kind: MemberKind
    ir_type_kind: str
    c_type: str = "uint8_t"
    offset: int | None = None
    size: int | None = None
    declared_endian: str | None = None
    has_condition: bool = False
    has_repeat: bool = False
    has_switch: bool = False
    has_checksum: bool = False
    has_expect: bool = False
    has_where: bool = False


@_view
class CompositeView(View):
    name: str
    c_type_name: str
    read_fn_name: str
    free_fn_name: str
    kind: CompositeKind
    parse_fn_name: str | None = None
    declared_endian: str | None = None
    byte_size: int | None = None
    members: list[MemberView] = field(default_factory=list)
    validation_count: int = 0
    assertion_count: int = 0

    @property
    def is_format(self) -> bool:
        return self.kind == CompositeKind.FORMAT


@_view
class UnionAlternativeView(View):
    name: str
    c_field_name: str
    ir_type_kind: str
    c_type: str = "uint8_t"
    size: int | None = None


@_view
class UnionView(View):
    name: str
    c_type_name: str
    read_fn_name: str
    free_fn_name: str
    byte_size: int | None = None
    alternatives: list[UnionAlternativeView] = field(default_factory=list)


@_view
class ModuleView(View):
    name: str
    upper_name: str
    constants: list[ConstantView] = field(default_factory=list)
    enums: list[EnumView] = field(default_factory=list)
    bitfields: list[BitfieldView] = field(default_factory=list)
    structs: list[CompositeView] = field(default_factory=list)
    formats: list[CompositeView] = field(default_factory=list)
    unions: list[UnionView] = field(default_factory=list)


@_view
class ParseFunctionView(View):
    fn_name: str
    struct_c_type: str
    steps: list[Step] = field(default_factory=list)


@_view
class ParseModuleView(View):
    name: str
    parse_functions: list[ParseFunctionView] = field(default_factory=list)
