from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jinja2 import Environment

from bfsl.ir.nodes import FormatDecl, Module

from .view_builder import build_module_view, build_parse_module_view
from .view_models import CompositeKind, MemberKind, View

if TYPE_CHECKING:
    pass


class TemplateRenderer:
    def __init__(
        self,
        env: Environment,
        default_context: Mapping[str, Any] | None = None,
    ) -> None:
        self.env = env
        self.default_context: dict[str, Any] = {
            "member_kind": MemberKind,
            "composite_kind": CompositeKind,
            **(default_context or {}),
        }

    def render(
        self,
        template_name: str,
        view: View,
        **extra_context: Any,
    ) -> str:
        template = self.env.get_template(template_name)
        context = {
            **self.default_context,
            **view.template_context(),
            "view": view,
            **extra_context,
        }
        return template.render(context)

    def write_if_changed(self, output_path: Path, content: str) -> bool:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if output_path.exists() and output_path.read_text(encoding="utf-8") == content:
            return False
        output_path.write_text(content, encoding="utf-8")
        return True

    def generate(
        self,
        template_name: str,
        output_path: Path,
        view: View,
        **extra_context: Any,
    ) -> bool:
        content = self.render(template_name, view, **extra_context)
        return self.write_if_changed(output_path, content)


class CGenerator:
    def __init__(self, renderer: TemplateRenderer) -> None:
        self.renderer = renderer

    @staticmethod
    def _formats(module: Module) -> list[FormatDecl]:
        return [d for d in module.declarations if isinstance(d, FormatDecl)]

    def generate_consts_header(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
    ) -> bool:
        view = build_module_view(module, module_name=module_name, analysis=analysis)
        return self.renderer.generate("consts.h.j2", output_path, view)

    def generate_module_header(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
    ) -> bool:
        view = build_module_view(module, module_name=module_name, analysis=analysis)
        return self.renderer.generate("module.h.j2", output_path, view)

    def generate_parsers(
        self,
        formats: Sequence[FormatDecl],
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
    ) -> bool:
        view = build_parse_module_view(formats, module_name, analysis)
        return self.renderer.generate("parse.c.j2", output_path, view)

    def generate_format_parser(
        self,
        fmt: FormatDecl,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
    ) -> bool:
        return self.generate_parsers([fmt], output_path, module_name, analysis)

    def generate_module_parser(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
    ) -> bool:
        return self.generate_parsers(self._formats(module), output_path, module_name, analysis)

    def generate_module_parsers(
        self,
        module: Module,
        output_dir: Path,
        module_name: str = "module",
        analysis: Any = None,
        filename: Callable[[FormatDecl], str] = lambda fmt: f"{fmt.name}_parse.c",
    ) -> bool:
        changed = False
        for fmt in self._formats(module):
            changed |= self.generate_format_parser(fmt, output_dir / filename(fmt), module_name, analysis)
        return changed
