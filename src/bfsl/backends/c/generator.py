from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment

from bfsl.ir.nodes import FormatDecl, Module

from .view_builder import build_module_view, build_parse_module_view
from .view_models import CompositeKind, MemberKind, View

NewlineMode = Literal["lf", "crlf", "native"]


def _resolve_newline(newline: NewlineMode | str) -> str | None:
    if newline == "lf":
        return "\n"
    if newline == "crlf":
        return "\r\n"
    if newline == "native":
        return None
    return newline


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

    def write_if_changed(
        self,
        output_path: Path,
        content: str,
        newline: NewlineMode | str = "lf",
    ) -> bool:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        resolved_newline = _resolve_newline(newline)
        if output_path.exists():
            existing = output_path.read_text(encoding="utf-8")
            normalized_content = content.replace("\r\n", "\n") if resolved_newline == "\r\n" else content
            if existing == normalized_content:
                return False
        output_path.write_text(content, encoding="utf-8", newline=resolved_newline)
        return True

    def generate(
        self,
        template_name: str,
        output_path: Path,
        view: View,
        newline: NewlineMode | str = "lf",
        **extra_context: Any,
    ) -> bool:
        content = self.render(template_name, view, **extra_context)
        return self.write_if_changed(output_path, content, newline=newline)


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
        newline: NewlineMode | str = "lf",
    ) -> bool:
        view = build_module_view(module, module_name=module_name, analysis=analysis)
        return self.renderer.generate("consts.h.j2", output_path, view, newline=newline)

    def generate_module_header(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
        newline: NewlineMode | str = "lf",
    ) -> bool:
        view = build_module_view(module, module_name=module_name, analysis=analysis)
        return self.renderer.generate("module.h.j2", output_path, view, newline=newline)

    def generate_module_parsers(
        self,
        module: Module,
        output_dir: Path,
        module_name: str = "module",
        analysis: Any = None,
        layout: Literal["single", "per_format"] = "per_format",
        filename_pattern: str = "{format}_parse.c",
        filename: Callable[[FormatDecl], str] | None = None,
        newline: NewlineMode | str = "lf",
    ) -> bool:
        formats = self._formats(module)
        if layout == "single":
            return self.generate_format_parsers(
                formats,
                output_dir / f"{module_name}_parse.c",
                module_name=module_name,
                analysis=analysis,
                newline=newline,
            )

        changed = False
        for fmt in formats:
            resolved_name = (
                filename(fmt)
                if filename is not None
                else filename_pattern.format(format=fmt.name, module=module_name)
            )
            changed |= self.generate_format_parser(
                fmt,
                output_dir / resolved_name,
                module_name=module_name,
                analysis=analysis,
                newline=newline,
            )
        return changed

    def generate_format_parsers(
        self,
        formats: Sequence[FormatDecl],
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
        newline: NewlineMode | str = "lf",
    ) -> bool:
        view = build_parse_module_view(formats, module_name, analysis)
        return self.renderer.generate("parse.c.j2", output_path, view, newline=newline)

    def generate_format_parser(
        self,
        fmt: FormatDecl,
        output_path: Path,
        module_name: str = "module",
        analysis: Any = None,
        newline: NewlineMode | str = "lf",
    ) -> bool:
        return self.generate_format_parsers(
            [fmt],
            output_path,
            module_name=module_name,
            analysis=analysis,
            newline=newline,
        )
