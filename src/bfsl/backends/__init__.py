"""Code generators that consume the analyzed IR."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from bfsl.analysis.layout import ModuleLayout
from bfsl.analysis.semantics import Semantics
from bfsl.config.settings import Settings
from bfsl.ir.nodes import Module


@dataclass(frozen=True)
class AnalysisContext:
    module: Module
    semantics: Semantics
    layout: ModuleLayout


@dataclass(frozen=True)
class AnalysisContext:
    module: Module
    semantics: Semantics
    layout: ModuleLayout


class Backend(Protocol):
    target: str
    settings_cls: type[Settings]

    def generate(self, module: Module, settings: Settings, output_dir: Path) -> None: ...
