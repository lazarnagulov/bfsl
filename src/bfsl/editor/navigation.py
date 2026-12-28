"""Go to definition and find references."""

import re
from dataclasses import dataclass

from bfsl import ir
from bfsl.analysis import analyze
from bfsl.editor.outline import declared_name
from bfsl.frontends.text import translate_text


@dataclass(frozen=True)
class Occurrence:
    """A place where a name is written, and the place where that name is declared."""

    loc: ir.SourceLocation
    declaration: ir.SourceLocation


def find_definition(text: str, line: int, column: int) -> ir.SourceLocation | None:
    """The declaration of the name at a position. Lines and columns start at 1, as in the IR."""
    return _declaration_at(_occurrences(text), line, column)


def find_references(
    text: str, line: int, column: int, include_declaration: bool = True
) -> list[ir.SourceLocation]:
    """All places that refer to the same declaration as the name at a position."""
    occurrences = _occurrences(text)
    declaration = _declaration_at(occurrences, line, column)
    found = [
        occurrence.loc
        for occurrence in occurrences
        if occurrence.declaration == declaration and (include_declaration or occurrence.loc != declaration)
    ]
    # the IR repeats the condition of an `if` block for each of its fields
    return list(dict.fromkeys(found))


def _declaration_at(occurrences: list[Occurrence], line: int, column: int) -> ir.SourceLocation | None:
    for occurrence in occurrences:
        loc = occurrence.loc
        assert loc.column is not None and loc.end_column is not None
        if loc.line == line and loc.column <= column <= loc.end_column:
            return occurrence.declaration
    return None


def _occurrences(text: str) -> list[Occurrence]:
    """Every name in the document. There are none while it has errors, since there is no IR."""
    lines = text.split("\n")
    module = translate_text(text).module
    analyze(module)  # fills in `target`: the node that a name refers to

    occurrences = []
    for decl in module.declarations:
        for node in ir.walk(decl):
            match node:
                case ir.SelfRef():
                    loc, target = _locate(lines, node, "Self")[0], decl
                case ir.MemberAccess():  # `a.b.c` is the access to `c`, so its name is the last one
                    loc, target = _locate(lines, node, node.member)[-1], node.target
                case ir.Ref():
                    loc, target = _locate(lines, node, node.name)[0], node.target
                case _ if name := declared_name(node):
                    loc, target = _locate(lines, node, name)[0], node
                case _:
                    continue
            if target is not None and (name := declared_name(target)):
                occurrences.append(Occurrence(loc, _locate(lines, target, name)[0]))
    return occurrences


def _locate(lines: list[str], node: ir.Node, name: str) -> list[ir.SourceLocation]:
    """Where ``name`` is written inside ``node``, as a whole word."""
    loc = node.loc
    assert loc is not None and loc.line is not None and loc.column is not None
    assert loc.end_line is not None and loc.end_column is not None
    return [
        ir.SourceLocation(loc.file, line, match.start() + 1, line, match.end() + 1)
        for line in range(loc.line, loc.end_line + 1)
        for match in re.finditer(rf"\b{name}\b", lines[line - 1])
        if (loc.line, loc.column) <= (line, match.start() + 1)
        and (line, match.end() + 1) <= (loc.end_line, loc.end_column)
    ]
