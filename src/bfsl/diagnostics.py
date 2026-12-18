"""Diagnostics: the single diagnostic type reported by every frontend and analysis pass."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bfsl.ir.location import SourceLocation


class Severity(enum.StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Diagnostic:
    """A message about a specification, tied to a place in its source.

    ``code`` is a short stable identifier (for example ``ir.modifier-conflict``) that tests
    and tools can match on instead of the message text.
    """

    severity: Severity
    message: str
    location: SourceLocation | None = None
    code: str | None = None

    @classmethod
    def error(
        cls, message: str, location: SourceLocation | None = None, code: str | None = None
    ) -> Diagnostic:
        return cls(Severity.ERROR, message, location, code)

    def __str__(self) -> str:
        where = f"{self.location}: " if self.location is not None else ""
        code = f" [{self.code}]" if self.code is not None else ""
        return f"{where}{self.severity.value}: {self.message}{code}"
