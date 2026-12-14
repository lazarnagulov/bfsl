from __future__ import annotations

from pathlib import Path
from typing import Any

from bfsl.backends import Backend
from bfsl.backends.c.generator import CGenerator
from bfsl.backends.c.settings import CGeneratorSettings
from bfsl.config.settings import ConfigError, Settings
from bfsl.ir.nodes import Module


class CBackend(Backend):
    target: str = "c"
    settings_cls: type[Settings] = CGeneratorSettings

    def __init__(self, generator: CGenerator, analysis: Any = None) -> None:
        self.generator = generator
        self.analysis = analysis

    def generate(self, module: Module, settings: Settings, output_dir: Path) -> None:
        if not isinstance(settings, CGeneratorSettings):
            raise ConfigError(f"CBackend expected CGeneratorSettings, got {type(settings).__name__}")

        target_dir = settings.output_dir or output_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        self.generator.generate_consts_header(
            module,
            target_dir / "consts.h",
            module_name=settings.module_name,
            analysis=self.analysis,
            newline=settings.newline,
        )
        self.generator.generate_module_header(
            module,
            target_dir / f"{settings.module_name}.h",
            module_name=settings.module_name,
            analysis=self.analysis,
            newline=settings.newline,
        )
        self.generator.generate_module_parsers(
            module,
            target_dir,
            module_name=settings.module_name,
            analysis=self.analysis,
            layout=settings.parser_layout,
            filename_pattern=settings.parser_filename,
            newline=settings.newline,
        )
