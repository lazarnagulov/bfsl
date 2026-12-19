from pathlib import Path

import pytest

from bfsl.backends.c.settings import CGeneratorSettings
from bfsl.config.loader import load_settings
from bfsl.config.settings import ConfigError


def test_c_generator_settings_from_toml_and_overrides(tmp_path: Path):
    cfg = tmp_path / "bfsl.toml"
    cfg.write_text(
        """
[backends.c]
output_dir = "gen/c"
module_name = "pkt"
parser_layout = "per_format"
parser_filename = "{module}_{format}.c"
newline = "crlf"
header_guard = "pragma_once"
include_style = "angle"
runtime_header = "test_bfsl_runtime.h"
emit_layout_constants = false
prefix = "test_"
naming_case = "pascal"
type_suffix = "_t"
enum_member_uppercase = false

[backends.c.extra_prefixes]
enum = "e_"
struct = "s_"
""".strip(),
        encoding="utf-8",
    )

    loaded = load_settings(
        CGeneratorSettings,
        start_dir=tmp_path,
        config_path=cfg,
        overrides={"parser_layout": "single", "newline": None},
    )

    assert loaded.base_dir == tmp_path.resolve()
    assert loaded.settings.output_dir == tmp_path / "gen/c"
    assert loaded.settings.module_name == "pkt"
    assert loaded.settings.parser_layout == "single"
    assert loaded.settings.parser_filename == "{module}_{format}.c"
    assert loaded.settings.newline == "crlf"
    assert loaded.settings.header_guard == "pragma_once"
    assert loaded.settings.include_style == "angle"
    assert loaded.settings.runtime_header == "test_bfsl_runtime.h"
    assert loaded.settings.emit_layout_constants is False
    assert loaded.settings.prefix == "test_"
    assert loaded.settings.naming_case == "pascal"
    assert loaded.settings.type_suffix == "_t"
    assert loaded.settings.enum_member_uppercase is False
    assert loaded.settings.extra_prefixes == {"enum": "e_", "struct": "s_"}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("parser_layout", "per_file"),
        ("newline", "cr"),
        ("header_guard", "ifndef"),
        ("include_style", "system"),
        ("naming_case", "camel"),
        ("extra_prefixes", {"enum": 1}),
    ],
)
def test_c_generator_settings_rejects_invalid_literals_and_map_values(
    tmp_path: Path, key: str, value: object
):
    with pytest.raises(ConfigError, match=f"invalid value for '{key}'"):
        CGeneratorSettings.from_mapping({key: value}, base_dir=tmp_path)


def test_c_generator_settings_extra_prefixes_isolated_per_instance(tmp_path: Path):
    first = CGeneratorSettings.from_mapping({"extra_prefixes": {"struct": "s_"}}, base_dir=tmp_path)
    second = CGeneratorSettings()

    assert first.extra_prefixes == {"struct": "s_"}
    assert second.extra_prefixes == {}
