from __future__ import annotations

from pathlib import Path
from typing import Any

from bfsl.backends import Backend
from bfsl.backends.c.generator import CGenerator
from bfsl.config.settings import Settings
from bfsl.ir.nodes import Module


class CBackend(Backend):
    target: str = "c"

    def __init__(self, generator: CGenerator, analysis: Any = None) -> None:
        self.generator = generator
        self.analysis = analysis

    def generate(self, module: Module, settings: Settings, output_dir: Path) -> None:
        _ = settings
        target_dir = output_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        self.generator.generate_consts_header(module, target_dir / "consts.h", analysis=self.analysis)
        self.generator.generate_module_header(module, target_dir / "module.h", analysis=self.analysis)
        self.generator.generate_module_parsers(module, target_dir, analysis=self.analysis)
