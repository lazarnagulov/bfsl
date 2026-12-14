# Instructions - Extending components

BFSL separates configuration discovery and validation (`bfsl.config`), intermediate representation (`bfsl.ir`), semantic analysis, and component implementations (frontends and backends).

## 1. Define a Settings Class

Create a frozen dataclass subclassing `Settings` and specify its configuration path via `section: ClassVar[tuple[str, ...]]`:

- For a backend/generator: `section = ("backends", "<target>")`
- For a frontend: `section = ("frontends", "<name>")`

```python
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from bfsl.config.settings import Settings


@dataclass(frozen=True)
class ExampleBackendSettings(Settings):
    section: ClassVar[tuple[str, ...]] = ("generators", "example")

    output_dir: Path | None = None
    emit_comments: bool = True
```

All fields should define sensible defaults. `Path` fields are automatically resolved relative to the configuration file directory (`base_dir`), and unknown keys or invalid types raise `ConfigError`.

## 2. Load Settings with Precedence

Use `load_settings(...)`. 

Configuration follows the standard precedence order:
`defaults < config file (bfsl.toml or pyproject.toml [tool.bfsl]) < overrides`

```python
from pathlib import Path
from bfsl.config import load_settings

settings, base_dir = load_settings(
    ExampleBackendSettings,
    start_dir=Path(source_path).parent,
    config_path=explicit_config_path,
    overrides=custom_overrides,
    override_source="<custom_args>",
)
```

`None` values in `overrides` are ignored so optional flags or arguments do not overwrite configured values.

## 3. Implement the Component

### Backend
- Implement the `Backend` protocol:
```python
class Backend(Protocol):
    target: str
    settings_cls: type[Settings]

    def generate(self, module: Module, settings: Settings, output_dir: Path) -> None: ...
```
- Validate `isinstance(settings, <Your>Settings)` at the start of `generate(...)` and raise `ConfigError` on mismatch.

### Frontend
- Parse or translate the input format into the shared IR (`Module`).
- If the frontend has configuration options, define a `*Settings` class under `("frontends", "<name>")` and load it via `load_settings(...)`.

## 4. Register Entry Points (Optional)

If exposing the component through `textX`, wire it up with example with `@generator("bfsl", "<target>")` or `@language("lang", "*.lang")` and register the entry point in `pyproject.toml` under `[project.entry-points.textx_generators]` or `[project.entry-points.textx_languages]`.