from pathlib import Path
from typing import Any

from jinja2 import Environment

from bfsl.ir.nodes import (
    BitfieldDecl,
    ConstDecl,
    EnumDecl,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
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


def _try_int_literal(expr: Any) -> str | None:
    if isinstance(expr, IntLiteral):
        return str(expr.value)
    return None


class TemplateRenderer:
    def __init__(self, env: Environment) -> None:
        self.env = env

    def render(self, template_name: str, view: ModuleView) -> str:
        template = self.env.get_template(template_name)
        return template.render(
            name=view.name,
            upper_name=view.upper_name,
            constants=view.constants,
            enums=view.enums,
            bitfields=view.bitfields,
            structs=view.structs,
            formats=view.formats,
            unions=view.unions,
            member_kind=MemberKind,
            composite_kind=CompositeKind,
            view=view,
        )

    def write_if_changed(self, output_path: Path, content: str) -> bool:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if output_path.exists() and output_path.read_text(encoding="utf-8") == content:
            return False
        output_path.write_text(content, encoding="utf-8")
        return True

    def generate(self, template_name: str, output_path: Path, view: ModuleView) -> bool:
        content = self.render(template_name, view)
        return self.write_if_changed(output_path, content)


class CGenerator:
    def __init__(self, renderer: TemplateRenderer) -> None:
        self.renderer = renderer

    def _build_composite_view(
        self,
        decl: StructDecl | FormatDecl,
        module_name: str,
        kind: CompositeKind,
    ) -> CompositeView:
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

    def build_module_view(self, module: Module, module_name: str = "module") -> ModuleView:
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
                    constants.append(
                        ConstantView(
                            name=decl.name,
                            macro_name=f"BFSL_{upper_name}_{decl.name.upper()}",
                            c_expr=_try_int_literal(decl.value),
                            raw_kind=type(decl.value).__name__,
                        )
                    )
                case EnumDecl():
                    c_type_name = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
                    c_underlying = _INT_KIND_TO_C.get(decl.underlying, "int32_t")
                    members = [
                        EnumMemberView(
                            name=member.name,
                            c_name=f"{c_type_name.upper()}_{member.name.upper()}",
                            value_expr=_try_int_literal(member.value),
                        )
                        for member in decl.members
                    ]
                    enums.append(
                        EnumView(
                            name=decl.name,
                            c_type_name=c_type_name,
                            c_underlying_type=c_underlying,
                            is_open=decl.open,
                            members=members,
                        )
                    )
                case BitfieldDecl():
                    c_type_name = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
                    c_storage = _INT_KIND_TO_C.get(decl.storage, "uint64_t")
                    bf_members = [
                        BitfieldMemberView(
                            name=m.name,
                            c_field_name=m.name,
                            width_kind=type(m.width).__name__,
                            has_expect=m.expect is not None,
                            has_where=m.where is not None,
                        )
                        for m in decl.members
                    ]
                    bitfields.append(
                        BitfieldView(
                            name=decl.name,
                            c_type_name=c_type_name,
                            c_storage_type=c_storage,
                            bit_order=decl.bit_order.value,
                            members=bf_members,
                        )
                    )
                case StructDecl():
                    structs.append(self._build_composite_view(decl, module_name, CompositeKind.STRUCT))
                case FormatDecl():
                    formats.append(self._build_composite_view(decl, module_name, CompositeKind.FORMAT))
                case UnionDecl():
                    base = f"bfsl_{module_name.lower()}_{decl.name.lower()}"
                    alts = [
                        UnionAlternativeView(
                            name=a.name,
                            c_field_name=a.name,
                            ir_type_kind=type(a.type).__name__,
                        )
                        for a in decl.alternatives
                    ]
                    unions.append(
                        UnionView(
                            name=decl.name,
                            c_type_name=base,
                            read_fn_name=f"bfsl_read_{module_name.lower()}_{decl.name.lower()}",
                            free_fn_name=f"{base}_free",
                            alternatives=alts,
                        )
                    )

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

    def generate_consts_header(self, module: Module, output_path: Path, module_name: str = "module") -> bool:
        view = self.build_module_view(module, module_name=module_name)
        return self.renderer.generate("consts.h.j2", output_path, view)

    def generate_module_header(self, module: Module, output_path: Path, module_name: str = "module") -> bool:
        view = self.build_module_view(module, module_name=module_name)
        return self.renderer.generate("module.h.j2", output_path, view)
