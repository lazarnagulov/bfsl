"""Shared pipeline: load a specification (text or UML) into the IR and analyze it.

This is the only entry point used by the CLI, the language server and the code generator.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from bfsl.analysis import Semantics, analyze
from bfsl.analysis.layout import ModuleLayout, compute_layout
from bfsl.diagnostics import Diagnostic, Severity
from bfsl.frontends.text import load_text, translate_text
from bfsl.frontends.uml import load_uml
from bfsl.ir import Module, check_invariants


@dataclass
class Result:
    """An analyzed specification. A step that did not run, because of earlier errors, is ``None``."""

    module: Module
    diagnostics: list[Diagnostic]
    semantics: Semantics | None = None
    layout: ModuleLayout | None = None

    @property
    def has_errors(self) -> bool:
        return any(d.severity is Severity.ERROR for d in self.diagnostics)


def check_file(path: str | Path) -> Result:
    """Load and analyze a ``.bfsl`` file or, with any other extension, a UML model."""
    loaded = load_text(path) if Path(path).suffix == ".bfsl" else load_uml(path)
    return check_module(loaded.module, loaded.diagnostics)


def check_text(text: str, file: str | None = None) -> Result:
    """Load and analyze the text of a ``.bfsl`` document."""
    translated = translate_text(text, file)
    return check_module(translated.module, translated.diagnostics)


def check_module(module: Module, diagnostics: list[Diagnostic]) -> Result:
    """Analyze the IR from any frontend, where ``diagnostics`` are the problems the frontend found.

    Every step needs a module without errors, so the first step that finds some is the last.
    """
    result = Result(module, list(diagnostics))
    if not result.has_errors:
        result.diagnostics += check_invariants(module)
    if not result.has_errors:
        result.semantics = analyze(module)
        result.diagnostics += result.semantics.diagnostics
    if result.semantics and not result.has_errors:
        result.layout = compute_layout(module, result.semantics)
        result.diagnostics += result.layout.diagnostics
    return result
