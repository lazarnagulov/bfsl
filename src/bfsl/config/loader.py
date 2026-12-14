from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from bfsl.config.settings import ConfigError, Settings, apply_overrides


@dataclass(frozen=True)
class LoadedConfig:
    data: dict[str, Any]
    base_dir: Path
    source_label: str


def find_config_table(start_dir: Path, *, config_path: Path | None = None) -> LoadedConfig | None:
    if config_path is not None:
        resolved = config_path if config_path.is_absolute() else (Path.cwd() / config_path)
        resolved = resolved.resolve()

        if not resolved.is_file():
            raise ConfigError(f"{resolved}: config file not found")

        raw = _read_toml_file(resolved)
        if resolved.name == "pyproject.toml":
            tool = raw.get("tool")
            tool_bfsl = tool.get("bfsl") if isinstance(tool, Mapping) else None
            if not isinstance(tool_bfsl, Mapping):
                return LoadedConfig(
                    data={},
                    base_dir=resolved.parent,
                    source_label=f"{resolved.name} [tool.bfsl]",
                )
            return LoadedConfig(
                data=dict(tool_bfsl),
                base_dir=resolved.parent,
                source_label=f"{resolved.name} [tool.bfsl]",
            )

        return LoadedConfig(data=raw, base_dir=resolved.parent, source_label=resolved.name)

    return _load_from_filesystem(start_dir)


def load_settings[S: Settings](
    settings_cls: type[S],
    start_dir: Path,
    *,
    config_path: Path | None = None,
    overrides: Mapping[str, Any] | None = None,
    override_source: str = "<overrides>",
) -> tuple[S, Path]:
    settings = settings_cls()
    base_dir = Path.cwd()

    loaded = find_config_table(start_dir, config_path=config_path)
    if loaded is not None:
        base_dir = loaded.base_dir
        section_data, section_label = _extract_section_mapping(
            loaded.data,
            settings_cls.section,
            loaded.source_label,
        )
        settings = settings_cls.from_mapping(
            section_data,
            base_dir=base_dir,
            source_label=loaded.source_label,
            table_path=section_label,
        )

    settings = apply_overrides(
        settings,
        overrides,
        base_dir=base_dir,
        source_label=override_source,
    )
    return settings, base_dir


def _read_toml_file(path: Path) -> dict[str, Any]:
    try:
        content = path.read_text(encoding="utf-8")
        parsed = tomllib.loads(content)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: failed to read config ({exc})") from exc

    if not isinstance(parsed, dict):
        raise ConfigError(f"{path}: root must be a table")

    return parsed


def _load_from_filesystem(start_dir: Path) -> LoadedConfig | None:
    current = start_dir.resolve()
    if current.is_file():
        current = current.parent

    for directory in (current, *current.parents):
        bfsl_toml = directory / "bfsl.toml"
        if bfsl_toml.is_file():
            raw = _read_toml_file(bfsl_toml)
            return LoadedConfig(data=raw, base_dir=directory, source_label="bfsl.toml")

        pyproject = directory / "pyproject.toml"
        if pyproject.is_file():
            raw = _read_toml_file(pyproject)
            tool = raw.get("tool")
            if isinstance(tool, Mapping) and isinstance(tool.get("bfsl"), Mapping):
                return LoadedConfig(
                    data=dict(tool["bfsl"]),
                    base_dir=directory,
                    source_label="pyproject.toml [tool.bfsl]",
                )

    return None


def _section_label(section: tuple[str, ...]) -> str:
    return f"[{' '.join(section)}]" if section else "<root>"


def _extract_section_mapping(
    root: Mapping[str, Any],
    section: tuple[str, ...],
    source_label: str,
) -> tuple[dict[str, Any], str]:
    label = _section_label(section)
    current: Any = root
    traversed: list[str] = []

    for part in section:
        traversed.append(part)
        if not isinstance(current, Mapping):
            raise ConfigError(
                f"{source_label} [{' '.join(traversed[:-1])}]: expected a table before '{part}'"
            )
        if part not in current:
            return {}, label
        current = current[part]

    if current is None:
        return {}, label
    if not isinstance(current, Mapping):
        raise ConfigError(f"{source_label} {label}: expected a table")

    return dict(current), label
