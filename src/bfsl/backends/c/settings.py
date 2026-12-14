from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal

from bfsl.config.settings import Settings


@dataclass(frozen=True)
class CGeneratorSettings(Settings):
    section: ClassVar[tuple[str, ...]] = ("generators", "c")

    output_dir: Path | None = None
    module_name: str = "module"
    parser_layout: Literal["single", "per_format"] = "single"
    parser_filename: str = "{format}_parse.c"
    newline: Literal["lf", "crlf", "native"] = "lf"
