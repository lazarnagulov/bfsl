import enum
from dataclasses import dataclass, field


class MemberKind(enum.StrEnum):
    FIELD = "field"
    PADDING = "padding"


class CompositeKind(enum.StrEnum):
    STRUCT = "struct"
    FORMAT = "format"


@dataclass(frozen=True)
class ConstantView:
    name: str
    macro_name: str
    c_expr: str | None = None
    raw_kind: str = ""


@dataclass(frozen=True)
class EnumMemberView:
    name: str
    c_name: str
    value_expr: str | None = None


@dataclass(frozen=True)
class EnumView:
    name: str
    c_type_name: str
    c_underlying_type: str
    is_open: bool = False
    members: list[EnumMemberView] = field(default_factory=list)


@dataclass(frozen=True)
class BitfieldMemberView:
    name: str
    c_field_name: str
    width_kind: str
    has_expect: bool = False
    has_where: bool = False


@dataclass(frozen=True)
class BitfieldView:
    name: str
    c_type_name: str
    c_storage_type: str
    bit_order: str
    members: list[BitfieldMemberView] = field(default_factory=list)


@dataclass(frozen=True)
class MemberView:
    name: str
    c_name: str
    kind: MemberKind
    ir_type_kind: str
    declared_endian: str | None = None
    has_condition: bool = False
    has_repeat: bool = False
    has_switch: bool = False
    has_checksum: bool = False
    has_expect: bool = False
    has_where: bool = False


@dataclass(frozen=True)
class CompositeView:
    name: str
    c_type_name: str
    read_fn_name: str
    free_fn_name: str
    kind: CompositeKind
    parse_fn_name: str | None = None
    declared_endian: str | None = None
    members: list[MemberView] = field(default_factory=list)
    validation_count: int = 0
    assertion_count: int = 0

    @property
    def is_format(self) -> bool:
        return self.kind == CompositeKind.FORMAT


@dataclass(frozen=True)
class UnionAlternativeView:
    name: str
    c_field_name: str
    ir_type_kind: str


@dataclass(frozen=True)
class UnionView:
    name: str
    c_type_name: str
    read_fn_name: str
    free_fn_name: str
    alternatives: list[UnionAlternativeView] = field(default_factory=list)


@dataclass(frozen=True)
class ModuleView:
    name: str
    upper_name: str
    constants: list[ConstantView] = field(default_factory=list)
    enums: list[EnumView] = field(default_factory=list)
    bitfields: list[BitfieldView] = field(default_factory=list)
    structs: list[CompositeView] = field(default_factory=list)
    formats: list[CompositeView] = field(default_factory=list)
    unions: list[UnionView] = field(default_factory=list)
