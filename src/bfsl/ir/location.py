"""Source locations attached to IR nodes, so diagnostics can point back at the original document."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceLocation:
    """Where an IR node came from.

    The text frontend fills ``line``/``column`` (1-based) and ``end_line``/``end_column``
    (1-based, exclusive). The UML frontend has no line numbers; it fills ``element`` with the
    id of the UML element (its ``xmi:id``) instead. ``file`` is the path or URI of the
    ``.bfsl`` or XMI document.
    """

    file: str | None = None
    line: int | None = None
    column: int | None = None
    end_line: int | None = None
    end_column: int | None = None
    element: str | None = None

    def __str__(self) -> str:
        text = self.file or "<unknown>"
        if self.line is not None:
            text += f":{self.line}"
            if self.column is not None:
                text += f":{self.column}"
        if self.element is not None:
            text += f" [{self.element}]"
        return text
