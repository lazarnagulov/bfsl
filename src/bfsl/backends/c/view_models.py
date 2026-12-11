from dataclasses import dataclass, field


@dataclass(frozen=True)
class ConstantView:
    name: str
    macro_name: str
    c_expr: str | None = None
    raw_kind: str = ""
    c_type: str | None = None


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
class ModuleView:
    name: str
    upper_name: str
    constants: list[ConstantView] = field(default_factory=list)
    enums: list[EnumView] = field(default_factory=list)
