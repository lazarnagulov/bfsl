"""Shared pipeline: load a specification (text or UML) into the IR, analyze it and generate code.

This is the only entry point used by the CLI, the language server and the code generator:

1. load the specification with the frontend for its file type (:data:`FRONTENDS`),
2. check the structural invariants of the IR (:func:`bfsl.ir.check_invariants`),
3. run semantic analysis (:func:`bfsl.analysis.analyze`),
4. run layout analysis (:func:`bfsl.analysis.layout.compute_layout`) if there were no errors,
5. generate code with a backend (:data:`BACKENDS`), only for a specification without errors.

Each stage runs only when the stages before it found no errors, since it relies on what they
guarantee. Every problem is a :class:`~bfsl.diagnostics.Diagnostic`, in the order it was found.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bfsl.analysis import Semantics, analyze
from bfsl.analysis.layout import ModuleLayout, compute_layout
from bfsl.backends import AnalysisContext, Backend
from bfsl.config import load_settings
from bfsl.diagnostics import Diagnostic, Severity
from bfsl.frontends.text import translate_text
from bfsl.frontends.uml import load_uml
from bfsl.ir import Module, SourceLocation, check_invariants


@dataclass
class Result:
    """An analyzed specification. A step that did not run, because of earlier errors, is ``None``."""

    module: Module
    diagnostics: list[Diagnostic] = field(default_factory=list)
    semantics: Semantics | None = None  # None when loading or the invariants failed
    layout: ModuleLayout | None = None  # None when an earlier stage reported errors

    @property
    def has_errors(self) -> bool:
        return any(d.severity is Severity.ERROR for d in self.diagnostics)

    def context(self) -> AnalysisContext:
        """What a backend needs. Only for a specification without errors."""
        if self.has_errors or self.semantics is None or self.layout is None:
            raise ValueError("cannot generate code for a specification with errors")
        return AnalysisContext(module=self.module, semantics=self.semantics, layout=self.layout)


class PipelineError(Exception):
    """The specification has errors, so no code was generated. ``diagnostics`` lists them."""

    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__("\n".join(str(d) for d in diagnostics))
        self.diagnostics = diagnostics


# --- frontends ------------------------------------------------------------------------------


def _load_text(path: Path) -> tuple[Module, list[Diagnostic]]:
    result = translate_text(path.read_text(encoding="utf-8"), file=str(path))
    return result.module, result.diagnostics


def _load_uml(path: Path) -> tuple[Module, list[Diagnostic]]:
    result = load_uml(path)
    return result.module, result.diagnostics


FRONTENDS: dict[str, Callable[[Path], tuple[Module, list[Diagnostic]]]] = {
    ".bfsl": _load_text,
    ".mdzip": _load_uml,
    ".xmi": _load_uml,
    ".uml": _load_uml,
    ".xml": _load_uml,
}
"""The frontend for each file extension."""


def load(path: str | Path) -> tuple[Module, list[Diagnostic]]:
    """Translate a specification file to IR with the frontend for its extension."""
    path = Path(path)
    location = SourceLocation(str(path))
    frontend = FRONTENDS.get(path.suffix.lower())
    if frontend is None:
        supported = ", ".join(sorted(FRONTENDS))
        message = f"unknown specification type '{path.suffix}' (supported: {supported})"
        return Module(loc=location), [Diagnostic.error(message, location, "pipeline.unknown-file-type")]
    try:
        return frontend(path)
    except (OSError, UnicodeDecodeError) as error:
        message = f"cannot read the specification: {error}"
        return Module(loc=location), [Diagnostic.error(message, location, "pipeline.read-error")]


# --- analysis -------------------------------------------------------------------------------


def check_file(path: str | Path) -> Result:
    """Load and analyze a specification file: a ``.bfsl`` document or a UML model (see :data:`FRONTENDS`)."""
    return check_module(*load(path))


def check_text(text: str, file: str | None = None) -> Result:
    """Load and analyze the text of a ``.bfsl`` document, for example an editor buffer."""
    translated = translate_text(text, file)
    return check_module(translated.module, translated.diagnostics)


def check_module(module: Module, diagnostics: list[Diagnostic] | None = None) -> Result:
    """Analyze the IR from any frontend, where ``diagnostics`` are the problems the frontend found.

    Every step needs a module without errors, so the first step that finds some is the last.
    """
    result = Result(module, list(diagnostics or []))
    if not result.has_errors:
        result.diagnostics += check_invariants(module)
    if not result.has_errors:
        result.semantics = analyze(module)
        result.diagnostics += result.semantics.diagnostics
    if result.semantics and not result.has_errors:
        result.layout = compute_layout(module, result.semantics)
        result.diagnostics += result.layout.diagnostics
    return result


# --- code generation ------------------------------------------------------------------------


def _c_backend(analysis: AnalysisContext) -> Backend:
    from bfsl.backends.c.backend import CBackend
    from bfsl.backends.c.environment import create_environment
    from bfsl.backends.c.generator import CGenerator, TemplateRenderer

    return CBackend(CGenerator(TemplateRenderer(create_environment())), analysis)


BACKENDS: dict[str, Callable[[AnalysisContext], Backend]] = {"c": _c_backend}
"""A factory for the backend of each target language."""


def generate(
    result: Result,
    output_dir: str | Path,
    *,
    target: str = "c",
    spec_path: str | Path | None = None,
    config_path: str | Path | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> Path:
    """Generate code for an analyzed specification. Returns the directory it was written to:
    the ``output_dir`` setting if the configuration or ``overrides`` give one, else ``output_dir``.

    The backend settings come from the defaults, then the configuration file (``config_path``,
    or the ``bfsl.toml`` or ``pyproject.toml`` found from the specification's directory), then
    ``overrides``. Raises :class:`PipelineError` if the specification has errors, and
    :class:`~bfsl.config.ConfigError` for invalid settings.
    """
    if result.has_errors:
        raise PipelineError([d for d in result.diagnostics if d.severity is Severity.ERROR])
    factory = BACKENDS.get(target)
    if factory is None:
        raise ValueError(f"unknown target '{target}' (supported: {', '.join(sorted(BACKENDS))})")
    backend = factory(result.context())
    loaded = load_settings(
        backend.settings_cls,
        start_dir=Path(spec_path).parent if spec_path is not None else None,
        config_path=Path(config_path) if config_path is not None else None,
        overrides=overrides,
        override_source="<command line>",
    )
    backend.generate(result.module, loaded.settings, Path(output_dir))
    return getattr(loaded.settings, "output_dir", None) or Path(output_dir)


def generate_file(
    path: str | Path,
    output_dir: str | Path,
    *,
    target: str = "c",
    config_path: str | Path | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> Result:
    """Load, analyze and generate code for a specification file. Raises :class:`PipelineError`
    if it has errors. Returns the result, whose diagnostics may include warnings."""
    result = check_file(path)
    generate(
        result,
        output_dir,
        target=target,
        spec_path=path,
        config_path=config_path,
        overrides=overrides,
    )
    return result
