from pathlib import Path
from typing import Any

from jinja2 import Environment

from bfsl.ir.nodes import ConstDecl, EnumDecl, IntKind, IntLiteral, Module
from .view_models import ConstantView, EnumMemberView, EnumView, ModuleView

_INT_KIND_TO_C: dict[IntKind, str] = {
    IntKind.U8:  "uint8_t",
    IntKind.U16: "uint16_t",
    IntKind.U32: "uint32_t",
    IntKind.U64: "uint64_t",
    IntKind.I8:  "int8_t",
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

    def build_module_view(self, module: Module, module_name: str = "module") -> ModuleView:
        upper_name = module_name.upper()
        constants: list[ConstantView] = []
        enums: list[EnumView] = []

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

        return ModuleView(
            name=module_name,
            upper_name=upper_name,
            constants=constants,
            enums=enums,
        )

    def generate_consts_header(self, module: Module, output_path: Path, module_name: str = "module") -> bool:
        view = self.build_module_view(module, module_name=module_name)
        return self.renderer.generate("consts.h.j2", output_path, view)

    def generate_module_header(self, module: Module, output_path: Path, module_name: str = "module") -> bool:
        view = self.build_module_view(module, module_name=module_name)
        return self.renderer.generate("module.h.j2", output_path, view)
