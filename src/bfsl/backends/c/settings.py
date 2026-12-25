from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Literal

from bfsl.config.settings import Settings

HeaderGuard = Literal["pragma_once", "include_guard"]
IncludeStyle = Literal["quoted", "angle"]
NamingCase = Literal["snake", "pascal"]


@dataclass(frozen=True)
class CGeneratorSettings(Settings):
    section: ClassVar[tuple[str, ...]] = ("backends", "c")

    output_dir: Path | None = None
    module_name: str = "module"
    parser_layout: Literal["single", "per_format"] = "single"
    parser_filename: str = "{format}_parse.c"
    newline: Literal["lf", "crlf", "native"] = "lf"

    header_guard: HeaderGuard = "include_guard"
    include_style: IncludeStyle = "quoted"
    runtime_header: str = "bfsl/runtime.h"
    emit_layout_constants: bool = True

    prefix: str = "bfsl_"
    naming_case: NamingCase = "pascal"
    type_suffix: str = ""
    enum_member_uppercase: bool = True
    extra_prefixes: dict[str, str] = field(default_factory=dict)
