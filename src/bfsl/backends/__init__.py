"""Code generators that consume the analyzed IR."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from bfsl.ir.nodes import Module
from bfsl.settings import Settings


class Backend(Protocol):
    target: str
    settings_cls: type[Settings]

    def generate(self, module: Module, settings: Settings, output_dir: Path) -> None: ...
