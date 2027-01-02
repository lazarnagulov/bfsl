from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment

from bfsl.backends import AnalysisContext
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.settings import CGeneratorSettings
from bfsl.ir.nodes import FormatDecl, Module

from .view_builder import build_module_view, build_parse_module_view
from .view_models import CompositeKind, MemberKind, ModuleView, View

NewlineMode = Literal["lf", "crlf", "native"]


def _resolve_newline(newline: NewlineMode | str) -> str:
    if newline == "lf":
        return "\n"
    if newline == "crlf":
        return "\r\n"
    if newline == "native":
        return os.linesep
    return newline


def _effective_newline(
    newline: NewlineMode | str,
    settings: CGeneratorSettings | None,
) -> NewlineMode | str:
    return settings.newline if settings is not None else newline


def _effective_formatter(
    formatter: NameFormatter | None,
    settings: CGeneratorSettings | None,
) -> NameFormatter | None:
    return formatter or (NameFormatter.from_settings(settings) if settings is not None else None)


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
        eol = _resolve_newline(newline)

        normalized = content.replace("\r\n", "\n").replace("\r", "\n")
        target_text = normalized.replace("\n", eol)
        target_bytes = target_text.encode("utf-8")

        if output_path.exists() and output_path.read_bytes() == target_bytes:
            return False

        output_path.write_bytes(target_bytes)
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


@dataclass(frozen=True)
class _CachedModuleView:
    module: Module
    module_name: str
    analysis: AnalysisContext | None
    formatter_source: NameFormatter | CGeneratorSettings | None
    view: ModuleView
    with_steps: bool

    def matches(
        self,
        module: Module,
        module_name: str,
        analysis: AnalysisContext | None,
        formatter_source: NameFormatter | CGeneratorSettings | None,
        with_steps: bool,
    ) -> bool:
        return (
            self.with_steps == with_steps
            and self.module is module
            and self.module_name == module_name
            and self.analysis is analysis
            and self.formatter_source is formatter_source
        )


class CGenerator:
    def __init__(self, renderer: TemplateRenderer) -> None:
        self.renderer = renderer
        self._cached_module_view: _CachedModuleView | None = None

    @staticmethod
    def _formats(module: Module) -> list[FormatDecl]:
        return [d for d in module.declarations if isinstance(d, FormatDecl)]

    @staticmethod
    def _template_extra(
        settings: CGeneratorSettings | None,
        *,
        consts_header_name: str | None = None,
    ) -> dict[str, Any]:
        extra: dict[str, Any] = {}
        if settings is not None:
            extra["settings"] = settings
        if consts_header_name is not None:
            extra["consts_header_name"] = consts_header_name
        return extra

    def _type_context(
        self,
        module: Module | None,
        module_name: str,
        analysis: AnalysisContext | None,
        formatter: NameFormatter | None,
        settings: CGeneratorSettings | None,
    ) -> dict[str, Any]:
        if module is None:
            return {}
        mv = self._module_view(module, module_name, analysis, formatter, settings)
        return {
            "bitfields": mv.bitfields,
            "unions": mv.unions,
            "structs": mv.structs,
            "formats": mv.formats,
        }

    def _module_view(
        self,
        module: Module,
        module_name: str,
        analysis: AnalysisContext | None,
        formatter: NameFormatter | None,
        settings: CGeneratorSettings | None,
        *,
        with_steps: bool = True,
    ) -> ModuleView:
        formatter_source = formatter or settings
        cached = self._cached_module_view
        if cached is not None and cached.matches(module, module_name, analysis, formatter_source, with_steps):
            return cached.view

        # Headers never use read steps, and building them needs analysis for any non-literal expression.
        steps_option: dict[str, Any] = {} if with_steps else {"steps_builder": None}
        view = build_module_view(
            module,
            module_name=module_name,
            analysis=analysis,
            formatter=_effective_formatter(formatter, settings),
            **steps_option,
        )
        self._cached_module_view = _CachedModuleView(
            module, module_name, analysis, formatter_source, view, with_steps
        )
        return view

    def _generate_header(
        self,
        template_name: str,
        module: Module,
        output_path: Path,
        module_name: str,
        analysis: AnalysisContext | None,
        newline: NewlineMode | str,
        formatter: NameFormatter | None,
        settings: CGeneratorSettings | None,
        consts_header_name: str | None = None,
    ) -> bool:
        view = self._module_view(module, module_name, analysis, formatter, settings, with_steps=False)
        return self.renderer.generate(
            template_name,
            output_path,
            view,
            newline=_effective_newline(newline, settings),
            **self._template_extra(settings, consts_header_name=consts_header_name),
        )

    def generate_consts_header(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: AnalysisContext | None = None,
        newline: NewlineMode | str = "lf",
        formatter: NameFormatter | None = None,
        settings: CGeneratorSettings | None = None,
    ) -> bool:
        return self._generate_header(
            "consts.h.j2",
            module,
            output_path,
            module_name,
            analysis,
            newline,
            formatter,
            settings,
        )

    def generate_module_header(
        self,
        module: Module,
        output_path: Path,
        module_name: str = "module",
        analysis: AnalysisContext | None = None,
        newline: NewlineMode | str = "lf",
        formatter: NameFormatter | None = None,
        settings: CGeneratorSettings | None = None,
        consts_header_name: str | None = None,
    ) -> bool:
        return self._generate_header(
            "module.h.j2",
            module,
            output_path,
            module_name,
            analysis,
            newline,
            formatter,
            settings,
            consts_header_name=consts_header_name or f"{module_name}_consts.h",
        )

    def generate_module_parsers(
        self,
        module: Module,
        output_dir: Path,
        module_name: str = "module",
        analysis: AnalysisContext | None = None,
        layout: Literal["single", "per_format"] = "per_format",
        filename_pattern: str = "{format}_parse.c",
        filename: Callable[[FormatDecl], str] | None = None,
        newline: NewlineMode | str = "lf",
        formatter: NameFormatter | None = None,
        settings: CGeneratorSettings | None = None,
    ) -> bool:
        if settings is not None:
            layout = settings.parser_layout
            filename_pattern = settings.parser_filename
        formatter = _effective_formatter(formatter, settings)
        formats = self._formats(module)

        split = layout != "single" and len(formats) > 1

        if layout == "single":
            return self.generate_format_parsers(
                formats,
                output_dir / f"{module_name}_parse.c",
                module_name=module_name,
                analysis=analysis,
                newline=newline,
                formatter=formatter,
                settings=settings,
                source_module=module,
            )

        changed = False
        if split:
            changed = self.generate_format_parsers(
                [],
                output_dir / f"{module_name}_types.c",
                module_name=module_name,
                analysis=analysis,
                newline=newline,
                formatter=formatter,
                settings=settings,
                source_module=module,
            )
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
                formatter=formatter,
                settings=settings,
                source_module=module,
                emit_definitions=not split,
            )
        return changed

    def generate_format_parsers(
        self,
        formats: Sequence[FormatDecl],
        output_path: Path,
        module_name: str = "module",
        analysis: AnalysisContext | None = None,
        newline: NewlineMode | str = "lf",
        formatter: NameFormatter | None = None,
        settings: CGeneratorSettings | None = None,
        source_module: Module | None = None,
        emit_definitions: bool = True,
    ) -> bool:
        view = build_parse_module_view(
            formats,
            module_name=module_name,
            analysis=analysis,
            formatter=_effective_formatter(formatter, settings),
        )
        type_extra = self._type_context(
            source_module,
            module_name,
            analysis,
            formatter,
            settings,
        )
        return self.renderer.generate(
            "parse.c.j2",
            output_path,
            view,
            newline=_effective_newline(newline, settings),
            **self._template_extra(settings),
            **type_extra,
            emit_definitions=emit_definitions,
        )

    def generate_format_parser(
        self,
        fmt: FormatDecl,
        output_path: Path,
        module_name: str = "module",
        analysis: AnalysisContext | None = None,
        newline: NewlineMode | str = "lf",
        formatter: NameFormatter | None = None,
        settings: CGeneratorSettings | None = None,
        source_module: Module | None = None,
        emit_definitions: bool = True,
    ) -> bool:
        return self.generate_format_parsers(
            [fmt],
            output_path,
            module_name=module_name,
            analysis=analysis,
            newline=newline,
            formatter=formatter,
            settings=settings,
            source_module=source_module,
            emit_definitions=emit_definitions,
        )
