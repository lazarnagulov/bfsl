from __future__ import annotations

from dataclasses import dataclass, field

from bfsl.backends.c.settings import CGeneratorSettings, NamingCase


@dataclass(frozen=True)
class NameFormatter:
    prefix: str = "bfsl_"
    naming_case: NamingCase = "snake"
    type_suffix: str = ""
    enum_member_uppercase: bool = True
    extra_prefixes: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_settings(cls, settings: CGeneratorSettings) -> NameFormatter:
        return cls(
            prefix=settings.prefix,
            naming_case=settings.naming_case,
            type_suffix=settings.type_suffix,
            enum_member_uppercase=settings.enum_member_uppercase,
            extra_prefixes=dict(settings.extra_prefixes),
        )

    def type_name(self, kind: str, module_name: str, decl_name: str) -> str:
        prefix = self._prefix_for(kind)
        base = f"{module_name}_{decl_name}"
        formatted = _to_pascal(base) if self.naming_case == "pascal" else _to_snake(base)
        return f"{prefix}{formatted}{self.type_suffix}"

    def enum_member_name(self, c_type_name: str, member_name: str) -> str:
        raw = f"{c_type_name}_{member_name}"
        return raw.upper() if self.enum_member_uppercase else _to_snake(raw)

    def read_fn_name(self, kind: str, module_name: str, decl_name: str) -> str:
        prefix = self._prefix_for(kind)
        base = _to_snake(f"{module_name}_{decl_name}")
        return f"{prefix}read_{base}"

    def free_fn_name(self, c_type_name: str) -> str:
        return f"{c_type_name}_free"

    def parse_fn_name(self, decl_name: str) -> str:
        prefix = self._prefix_for("format")
        return f"{prefix}parse_{_to_snake(decl_name)}"

    def const_macro_name(self, upper_module_name: str, const_name: str) -> str:
        prefix = self._prefix_for("const").upper()
        return f"{prefix}{upper_module_name}_{_to_snake(const_name).upper()}"

    def _prefix_for(self, kind: str) -> str:
        return self.extra_prefixes.get(kind, self.prefix)


def _to_pascal(value: str) -> str:
    parts = [p for p in _to_snake(value).split("_") if p]
    return "".join(p[:1].upper() + p[1:] for p in parts)


def _to_snake(value: str) -> str:
    out: list[str] = []
    for i, ch in enumerate(value):
        if (
            ch.isupper()
            and i > 0
            and value[i - 1] not in "_-"
            and (value[i - 1].islower() or (i + 1 < len(value) and value[i + 1].islower()))
        ):
            out.append("_")
        out.append(ch.lower())
    return "".join(out).replace("-", "_")
