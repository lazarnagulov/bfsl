import enum
from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Self

from bfsl.analysis.layout import FieldLayout
from bfsl.backends.c.steps import Step
from bfsl.ir.nodes import (
    BitfieldDecl,
    BitfieldMember,
    ConstDecl,
    EnumDecl,
    EnumMember,
    Field,
    FormatDecl,
    StructDecl,
    UnionAlternative,
    UnionDecl,
)

_view = dataclass(frozen=True)


class MemberKind(enum.StrEnum):
    FIELD = "field"
    PADDING = "padding"


class CompositeKind(enum.StrEnum):
    STRUCT = "struct"
    FORMAT = "format"


class TypeDefKind(enum.StrEnum):
    UNION = "union"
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

    @classmethod
    def from_decl(
        cls,
        decl: ConstDecl,
        upper_name: str,
        c_expr: str | None,
        macro_name: str | None = None,
    ) -> Self:
        return cls(
            name=decl.name,
            macro_name=macro_name if macro_name is not None else f"BFSL_{upper_name}_{decl.name.upper()}",
            c_expr=c_expr,
            raw_kind=type(decl.value).__name__,
        )


@_view
class EnumMemberView(View):
    name: str
    c_name: str
    value_expr: str | None = None

    @classmethod
    def from_member(
        cls,
        member: EnumMember,
        c_type: str,
        value_expr: str | None,
        c_name: str | None = None,
    ) -> Self:
        return cls(
            name=member.name,
            c_name=c_name if c_name is not None else f"{c_type.upper()}_{member.name.upper()}",
            value_expr=value_expr,
        )


@_view
class EnumView(View):
    name: str
    c_type_name: str
    c_underlying_type: str
    is_open: bool = False
    members: list[EnumMemberView] = field(default_factory=list)

    @classmethod
    def from_decl(cls, decl: EnumDecl, c_type: str, c_underlying: str, members: list[EnumMemberView]) -> Self:
        return cls(
            name=decl.name,
            c_type_name=c_type,
            c_underlying_type=c_underlying,
            is_open=decl.open,
            members=members,
        )


@_view
class BitfieldMemberView(View):
    name: str
    c_field_name: str
    width_kind: str
    bit_offset: int
    c_type: str = "uint64_t"
    width_bits: int | None = None
    has_expect: bool = False
    has_where: bool = False

    @classmethod
    def from_member(
        cls,
        member: BitfieldMember,
        c_type: str,
        bit_offset: int,
        width_bits: int | None,
    ) -> Self:
        return cls(
            name=member.name,
            c_field_name=member.name,
            width_kind=type(member.width).__name__,
            bit_offset=bit_offset,
            c_type=c_type,
            width_bits=width_bits,
            has_expect=member.expect is not None,
            has_where=member.where is not None,
        )


@_view
class BitfieldView(View):
    name: str
    c_type_name: str
    read_fn_name: str
    c_storage_type: str
    bit_order: str
    byte_size: int | None = None
    members: list[BitfieldMemberView] = field(default_factory=list)
    cursor_helper: str | None = None

    @classmethod
    def from_decl(
        cls,
        decl: BitfieldDecl,
        c_type_name: str,
        read_fn_name: str,
        c_storage: str,
        byte_size: int | None,
        members: list[BitfieldMemberView],
        cursor_helper: str | None = None,
    ) -> Self:
        return cls(
            name=decl.name,
            c_type_name=c_type_name,
            read_fn_name=read_fn_name,
            c_storage_type=c_storage,
            bit_order=decl.bit_order.value,
            byte_size=byte_size,
            members=members,
            cursor_helper=cursor_helper,
        )


@_view
class MemberView(View):
    name: str
    c_name: str
    kind: MemberKind
    ir_type_kind: str
    c_type: str = "uint8_t"
    array_suffix: str | None = None
    offset: int | None = None
    size: int | None = None
    declared_endian: str | None = None
    has_condition: bool = False
    has_repeat: bool = False
    has_switch: bool = False
    has_checksum: bool = False
    has_expect: bool = False
    has_where: bool = False
    tag_c_name: str | None = None

    @classmethod
    def from_padding(cls, idx: int, pad_size: int | None) -> Self:
        return cls(
            name=f"pad_{idx}",
            c_name=f"pad_{idx}",
            kind=MemberKind.PADDING,
            ir_type_kind="Padding",
            c_type="uint8_t",
            size=pad_size,
        )

    @classmethod
    def from_field(
        cls,
        field: Field,
        c_type: str,
        layout: FieldLayout | None,
        array_suffix: str | None = None,
        tag_c_name: str | None = None,
    ) -> Self:
        return cls(
            name=field.name,
            c_name=field.name,
            kind=MemberKind.FIELD,
            ir_type_kind=type(field.type).__name__,
            c_type=c_type,
            array_suffix=array_suffix,
            offset=layout.offset if layout is not None else None,
            size=layout.size if layout is not None else None,
            declared_endian=field.endian.value if field.endian is not None else None,
            has_condition=field.condition is not None,
            has_repeat=field.repeat is not None,
            has_switch=field.switch is not None,
            has_checksum=field.checksum is not None,
            has_expect=field.expect is not None,
            has_where=field.where is not None,
            tag_c_name=tag_c_name,
        )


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
    steps: list[Step] = field(default_factory=list)
    free_steps: list[Step] = field(default_factory=list)
    validation_count: int = 0
    assertion_count: int = 0

    @property
    def is_format(self) -> bool:
        return self.kind == CompositeKind.FORMAT

    @classmethod
    def from_decl(
        cls,
        decl: StructDecl | FormatDecl,
        kind: CompositeKind,
        base: str,
        byte_size: int | None,
        members: list[MemberView],
        module_name: str,
        read_fn_name: str | None = None,
        free_fn_name: str | None = None,
        parse_fn_name: str | None = None,
        steps: list[Step] | None = None,
        free_steps: list[Step] | None = None,
    ) -> Self:
        return cls(
            name=decl.name,
            c_type_name=base,
            read_fn_name=read_fn_name or f"bfsl_read_{module_name.lower()}_{decl.name.lower()}",
            free_fn_name=free_fn_name or f"{base}_free",
            kind=kind,
            parse_fn_name=(
                parse_fn_name
                if parse_fn_name is not None
                else (f"bfsl_parse_{decl.name.lower()}" if kind == CompositeKind.FORMAT else None)
            ),
            declared_endian=decl.endian.value if decl.endian is not None else None,
            byte_size=byte_size,
            members=members,
            validation_count=len(decl.validations),
            assertion_count=len(decl.assertions),
            steps=steps if steps else [],
            free_steps=free_steps if free_steps else [],
        )


@_view
class UnionAlternativeView(View):
    name: str
    c_field_name: str
    ir_type_kind: str
    c_type: str = "uint8_t"
    size: int | None = None
    array_suffix: str | None = None
    tag_name: str = ""

    @classmethod
    def from_alternative(
        cls,
        alt: UnionAlternative,
        alt_size: int | None,
        c_type: str,
        array_suffix: str | None = None,
        tag_name: str = "",
    ) -> Self:
        return cls(
            name=alt.name,
            c_field_name=alt.name,
            ir_type_kind=type(alt.type).__name__,
            c_type=c_type,
            size=alt_size,
            array_suffix=array_suffix,
            tag_name=tag_name,
        )


@_view
class UnionView(View):
    name: str
    c_type_name: str
    read_fn_name: str
    free_fn_name: str
    byte_size: int | None = None
    alternatives: list[UnionAlternativeView] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)

    @classmethod
    def from_decl(
        cls,
        decl: UnionDecl,
        byte_size: int | None,
        base: str,
        read_fn_name: str,
        alternatives: list[UnionAlternativeView],
        free_fn_name: str | None = None,
    ) -> Self:
        return cls(
            name=decl.name,
            c_type_name=base,
            read_fn_name=read_fn_name,
            free_fn_name=free_fn_name or f"{base}_free",
            byte_size=byte_size,
            alternatives=alternatives,
        )


@_view
class TypeDefView(View):
    kind: TypeDefKind
    view: UnionView | CompositeView


@_view
class ModuleView(View):
    name: str
    upper_name: str
    constants: list[ConstantView] = field(default_factory=list)
    enums: list[EnumView] = field(default_factory=list)
    bitfields: list[BitfieldView] = field(default_factory=list)
    type_defs: list[TypeDefView] = field(default_factory=list)

    @property
    def unions(self) -> list[UnionView]:
        return [
            td.view
            for td in self.type_defs
            if td.kind == TypeDefKind.UNION and isinstance(td.view, UnionView)
        ]

    @property
    def structs(self) -> list[CompositeView]:
        return [
            td.view
            for td in self.type_defs
            if td.kind == TypeDefKind.STRUCT and isinstance(td.view, CompositeView)
        ]

    @property
    def formats(self) -> list[CompositeView]:
        return [
            td.view
            for td in self.type_defs
            if td.kind == TypeDefKind.FORMAT and isinstance(td.view, CompositeView)
        ]

    def template_context(self) -> dict[str, Any]:
        ctx = super().template_context()
        ctx["unions"] = self.unions
        ctx["structs"] = self.structs
        ctx["formats"] = self.formats
        return ctx

    @classmethod
    def from_decls(
        cls,
        module_name: str,
        constants: list[ConstantView],
        enums: list[EnumView],
        bitfields: list[BitfieldView],
        type_defs: list[TypeDefView],
    ) -> Self:
        return cls(
            name=module_name,
            upper_name=module_name.upper(),
            constants=constants,
            enums=enums,
            bitfields=bitfields,
            type_defs=type_defs,
        )


@_view
class ParseFunctionView(View):
    fn_name: str
    struct_c_type: str
    steps: list[Step] = field(default_factory=list)


@_view
class ParseModuleView(View):
    name: str
    parse_functions: list[ParseFunctionView] = field(default_factory=list)
