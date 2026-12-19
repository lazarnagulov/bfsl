from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar, Literal

import pytest

from bfsl.config.loader import find_config_table, load_settings
from bfsl.config.settings import ConfigError, Settings, apply_overrides


@dataclass(frozen=True)
class SampleSettings(Settings):
    section: ClassVar[tuple[str, ...]] = ("tools", "sample")

    output_dir: Path | None = None
    count: int = 1
    enabled: bool = True
    mode: Literal["fast", "safe"] = "fast"
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RootSettings(Settings):
    section: ClassVar[tuple[str, ...]] = ()
    name: str = "default"


def test_default_table_path_for_nested_and_root_sections():
    assert SampleSettings.default_table_path() == "[tools sample]"
    assert RootSettings.default_table_path() == "<RootSettings>"


def test_from_mapping_validates_types_and_resolves_paths(tmp_path: Path):
    abs_dir = tmp_path / "abs_out"
    cfg = SampleSettings.from_mapping(
        {
            "output_dir": "rel/out",
            "count": 4,
            "enabled": False,
            "mode": "safe",
            "labels": {"struct": "s_", "enum": "e_"},
        },
        base_dir=tmp_path,
        source_label="bfsl.toml",
    )

    assert cfg.output_dir == tmp_path / "rel/out"
    assert cfg.count == 4
    assert cfg.enabled is False
    assert cfg.mode == "safe"
    assert cfg.labels == {"struct": "s_", "enum": "e_"}

    cfg_abs = SampleSettings.from_mapping({"output_dir": str(abs_dir)}, base_dir=tmp_path)
    assert cfg_abs.output_dir == abs_dir

    cfg_none = SampleSettings.from_mapping({"output_dir": None}, base_dir=tmp_path)
    assert cfg_none.output_dir is None


def test_from_mapping_rejects_unknown_keys(tmp_path: Path):
    with pytest.raises(ConfigError, match="unknown setting\\(s\\) 'bogus', 'extra'"):
        SampleSettings.from_mapping(
            {"count": 2, "bogus": 1, "extra": True},
            base_dir=tmp_path,
            source_label="bfsl.toml",
        )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("count", True),  # bool is a subclass of int in Python, must be rejected
        ("count", "3"),
        ("count", 1.5),
        ("enabled", 1),
        ("enabled", "true"),
        ("mode", "FAST"),  # Literal is case-sensitive
        ("mode", "unknown"),
        ("labels", ["a", "b"]),
        ("labels", {"a": 123}),
        ("labels", {1: "a"}),
        ("output_dir", 42),
    ],
)
def test_from_mapping_rejects_invalid_types(tmp_path: Path, key: str, value: object):
    with pytest.raises(ConfigError, match=f"invalid value for '{key}'"):
        SampleSettings.from_mapping({key: value}, base_dir=tmp_path)


def test_from_mapping_requires_dataclass():
    class NotADataclass(Settings):
        pass

    with pytest.raises(TypeError, match="must be a dataclass"):
        NotADataclass.from_mapping({}, base_dir=Path("."))


def test_apply_overrides_ignores_empty_and_none_values(tmp_path: Path):
    base = SampleSettings(output_dir=tmp_path / "orig", count=5, mode="safe", labels={"a": "1"})

    assert apply_overrides(base, None, base_dir=tmp_path) == base
    assert apply_overrides(base, {}, base_dir=tmp_path) == base
    assert apply_overrides(base, {"count": None, "mode": None}, base_dir=tmp_path) == base

    updated = apply_overrides(
        base,
        {"count": None, "output_dir": "next/dir", "labels": {"b": "2"}},
        base_dir=tmp_path,
    )
    assert updated.count == 5
    assert updated.mode == "safe"
    assert updated.output_dir == tmp_path / "next/dir"
    assert updated.labels == {"b": "2"}
    assert base.output_dir == tmp_path / "orig"


def test_apply_overrides_rejects_invalid_values(tmp_path: Path):
    base = SampleSettings()
    with pytest.raises(ConfigError, match="invalid value for 'mode'"):
        apply_overrides(base, {"mode": "turbo"}, base_dir=tmp_path)


def test_apply_overrides_rejects_non_dataclass_instance(tmp_path: Path):
    with pytest.raises(TypeError, match="must be a dataclass instance"):
        apply_overrides("not-a-dataclass", {"count": 1}, base_dir=tmp_path)  # ty: ignore[invalid-argument-type]


def test_find_config_table_walks_parents_preferring_bfsl_toml(tmp_path: Path):
    root = tmp_path / "repo"
    nested = root / "a" / "b"
    nested.mkdir(parents=True)

    (root / "pyproject.toml").write_text(
        "[tool.bfsl]\n[tool.bfsl.tools.sample]\ncount = 2\n", encoding="utf-8"
    )
    (root / "bfsl.toml").write_text("[tools.sample]\ncount = 9\n", encoding="utf-8")

    loaded = find_config_table(nested)
    assert loaded is not None
    assert loaded.source_label == "bfsl.toml"
    assert loaded.base_dir == root
    assert loaded.data["tools"]["sample"]["count"] == 9


def test_find_config_table_falls_back_to_pyproject_tool_bfsl(tmp_path: Path):
    root = tmp_path / "repo"
    nested = root / "src"
    nested.mkdir(parents=True)

    (root / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[tool.bfsl.tools.sample]\ncount = 7\n',
        encoding="utf-8",
    )

    loaded = find_config_table(nested)
    assert loaded is not None
    assert loaded.source_label == "pyproject.toml [tool.bfsl]"
    assert loaded.data["tools"]["sample"]["count"] == 7


def test_find_config_table_explicit_pyproject_without_tool_bfsl(tmp_path: Path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "demo"\n', encoding="utf-8")

    loaded = find_config_table(tmp_path, config_path=pyproject)
    assert loaded is not None
    assert loaded.data == {}
    assert loaded.source_label == "pyproject.toml [tool.bfsl]"


@pytest.mark.parametrize(
    ("content", "match"),
    [
        ("not = [valid toml", "failed to read config"),
        ("tools = 123\n", "expected a table before 'sample'"),
    ],
)
def test_load_settings_rejects_malformed_or_non_table_sections(tmp_path: Path, content: str, match: str):
    cfg = tmp_path / "bfsl.toml"
    cfg.write_text(content, encoding="utf-8")

    with pytest.raises(ConfigError, match=match):
        load_settings(SampleSettings, start_dir=tmp_path, config_path=cfg)


def test_load_settings_missing_explicit_file_raises(tmp_path: Path):
    with pytest.raises(ConfigError, match="config file not found"):
        load_settings(SampleSettings, config_path=tmp_path / "missing.toml")


def test_load_settings_missing_section_returns_defaults(tmp_path: Path):
    cfg = tmp_path / "bfsl.toml"
    cfg.write_text("[other]\nx = 1\n", encoding="utf-8")

    loaded = load_settings(SampleSettings, start_dir=tmp_path, config_path=cfg)
    assert loaded.base_dir == tmp_path.resolve()
    assert loaded.settings == SampleSettings()


def test_load_settings_non_mapping_section_raises(tmp_path: Path):
    cfg = tmp_path / "bfsl.toml"
    cfg.write_text('[tools]\nsample = "nope"\n', encoding="utf-8")

    with pytest.raises(ConfigError, match="expected a table"):
        load_settings(SampleSettings, start_dir=tmp_path, config_path=cfg)
