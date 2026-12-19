from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar, Literal, Self, get_args, get_origin, get_type_hints


class ConfigError(Exception):
    """Configuration error."""


def apply_overrides[S: Settings](
    base: S,
    overrides: Mapping[str, Any] | None,
    *,
    base_dir: Path,
    source_label: str = "<overrides>",
    table_path: str | None = None,
) -> S:
    if not dataclasses.is_dataclass(base) or isinstance(base, type):
        raise TypeError(f"{type(base).__name__} must be a dataclass instance")

    if not overrides:
        return base

    filtered = {k: v for k, v in overrides.items() if v is not None}
    if not filtered:
        return base

    cls = type(base)
    section = table_path or f"{source_label} (overrides for {cls.default_table_path()})"
    patched = cls.from_mapping(filtered, base_dir=base_dir, source_label=source_label, table_path=section)

    updates = {f.name: getattr(patched, f.name) for f in dataclasses.fields(base) if f.name in filtered}
    return dataclasses.replace(base, **updates)


class Settings:
    section: ClassVar[tuple[str, ...]] = ()

    @classmethod
    def default_table_path(cls) -> str:
        if cls.section:
            return f"[{' '.join(cls.section)}]"
        return f"<{cls.__name__}>"

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, Any],
        *,
        base_dir: Path,
        source_label: str = "<config>",
        table_path: str | None = None,
    ) -> Self:
        if not dataclasses.is_dataclass(cls):
            raise TypeError(f"{cls.__name__} must be a dataclass")

        section = table_path or cls.default_table_path()
        known_fields = {f.name: f for f in dataclasses.fields(cls)}
        unknown_keys = sorted(set(data.keys()) - set(known_fields.keys()))
        if unknown_keys:
            keys_str = ", ".join(f"'{k}'" for k in unknown_keys)
            raise ConfigError(f"{source_label} {section}: unknown setting(s) {keys_str}")

        hints = get_type_hints(cls)
        kwargs: dict[str, Any] = {}

        for field_name, field_obj in known_fields.items():
            if field_name not in data:
                continue
            raw_val = data[field_name]
            expected_type = hints.get(field_name, field_obj.type)
            if not _matches_expected_type(raw_val, expected_type):
                raise ConfigError(
                    f"{source_label} {section}: invalid value for '{field_name}' "
                    f"(expected {expected_type}, got {type(raw_val).__name__})"
                )

            kwargs[field_name] = _resolve_path_value(raw_val, expected_type, base_dir)

        return cls(**kwargs)


def _matches_expected_type(value: Any, annotation: Any) -> bool:
    if annotation is Any:
        return True

    origin = get_origin(annotation)

    if origin is Literal:
        return any(type(value) is type(opt) and value == opt for opt in get_args(annotation))

    if origin in (dict, Mapping):
        if not isinstance(value, Mapping):
            return False
        args = get_args(annotation)
        if len(args) == 2:
            key_t, val_t = args
            return all(
                _matches_expected_type(k, key_t) and _matches_expected_type(v, val_t)
                for k, v in value.items()
            )
        return True

    if origin is not None:
        args = get_args(annotation)
        return any(_matches_expected_type(value, arg) for arg in args)

    if annotation is bool:
        return isinstance(value, bool)
    if annotation is int:
        return isinstance(value, int) and not isinstance(value, bool)
    if annotation is str:
        return isinstance(value, str)
    if annotation is Path:
        return isinstance(value, (str, Path))

    try:
        return isinstance(value, annotation)
    except TypeError:
        return False


def _resolve_path_value(value: Any, annotation: Any, base_dir: Path) -> Any:
    origin = get_origin(annotation)
    if origin is not None:
        args = get_args(annotation)
        if type(None) in args:
            if value is None:
                return None
            non_none = [a for a in args if a is not type(None)]
            if len(non_none) == 1:
                return _resolve_path_value(value, non_none[0], base_dir)

    if annotation is Path and isinstance(value, (str, Path)):
        path = Path(value)
        return path if path.is_absolute() else (base_dir / path)

    return value
