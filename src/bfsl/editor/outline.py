from dataclasses import dataclass

from lsprotocol.types import SymbolKind

from bfsl import ir
from bfsl.frontends.text import translate_text

# Icons. LSP has a fixed list, so some are only the closest match. Everything else is a Field.
_KINDS: dict[type[ir.Node], SymbolKind] = {
    ir.ConstDecl: SymbolKind.Constant,
    ir.EnumDecl: SymbolKind.Enum,
    ir.EnumMember: SymbolKind.EnumMember,
    ir.BitfieldDecl: SymbolKind.Struct,
    ir.StructDecl: SymbolKind.Struct,
    ir.UnionDecl: SymbolKind.Interface,
    ir.FormatDecl: SymbolKind.Class,
}


@dataclass
class Symbol:
    """A line of the outline and the lines nested under it."""

    name: str
    kind: SymbolKind
    loc: ir.SourceLocation | None
    children: list["Symbol"]


def find_symbols(text: str) -> list[Symbol]:
    """The outline of a document. It is empty while the document has errors, since there is no IR."""
    return _symbols_in(translate_text(text).module)


def _symbols_in(node: ir.Node) -> list[Symbol]:
    """The parts of ``node`` that declare a name. A ``Ref`` has a name too, but only refers to it."""
    return [
        Symbol(name, _KINDS.get(type(child), SymbolKind.Field), child.loc, _symbols_in(child))
        for child in ir.children(node)
        if isinstance(name := getattr(child, "name", None), str) and not isinstance(child, ir.Ref)
    ]
