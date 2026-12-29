"""The BFSL language server. It runs next to textX-LS, which reports syntax errors."""

import asyncio

from lsprotocol import types as lsp
from pygls.server import LanguageServer
from pygls.workspace import TextDocument

from bfsl import __version__
from bfsl.diagnostics import Severity
from bfsl.editor.completion import complete, word_before
from bfsl.editor.folding import find_folds
from bfsl.editor.navigation import find_definition, find_references
from bfsl.editor.outline import Symbol, find_symbols
from bfsl.frontends.text import translate_text
from bfsl.ir import SourceLocation
from bfsl.pipeline import check_text

server = LanguageServer("bfsl", __version__)

# The last text without errors of every open document, by URI. See `_valid_text`.
_valid_texts: dict[str, str] = {}

_TYPING_PAUSE = 0.3  # seconds without changes before a document is analyzed

_SEVERITIES = {
    Severity.ERROR: lsp.DiagnosticSeverity.Error,
    Severity.WARNING: lsp.DiagnosticSeverity.Warning,
    Severity.INFO: lsp.DiagnosticSeverity.Information,
}


# start message
@server.feature(lsp.INITIALIZED)
def initialized(_params: lsp.InitializedParams) -> None:
    server.show_message_log(f"BFSL language server {__version__} started")


# code folding
@server.feature(lsp.TEXT_DOCUMENT_FOLDING_RANGE)
def folding_range(params: lsp.FoldingRangeParams) -> list[lsp.FoldingRange]:
    document = server.workspace.get_text_document(params.text_document.uri)
    return [
        lsp.FoldingRange(
            start_line=fold.start,
            end_line=fold.end,
            kind=lsp.FoldingRangeKind.Comment if fold.is_comment else None,
        )
        for fold in find_folds(document.source)
    ]


# outline
@server.feature(lsp.TEXT_DOCUMENT_DOCUMENT_SYMBOL)
def document_symbol(params: lsp.DocumentSymbolParams) -> list[lsp.DocumentSymbol]:
    document = server.workspace.get_text_document(params.text_document.uri)
    return [_document_symbol(document, symbol) for symbol in find_symbols(_valid_text(document))]


# go to definition
@server.feature(lsp.TEXT_DOCUMENT_DEFINITION)
def definition(params: lsp.DefinitionParams) -> lsp.Location | None:
    document = server.workspace.get_text_document(params.text_document.uri)
    loc = find_definition(
        document.source, _valid_text(document), *_line_and_column(document, params.position)
    )
    return lsp.Location(document.uri, _range(document, loc)) if loc else None


# find references
@server.feature(lsp.TEXT_DOCUMENT_REFERENCES)
def references(params: lsp.ReferenceParams) -> list[lsp.Location]:
    document = server.workspace.get_text_document(params.text_document.uri)
    line, column = _line_and_column(document, params.position)
    locs = find_references(
        document.source, _valid_text(document), line, column, params.context.include_declaration
    )
    return [lsp.Location(document.uri, _range(document, loc)) for loc in locs]


# code completion
@server.feature(lsp.TEXT_DOCUMENT_COMPLETION, lsp.CompletionOptions(trigger_characters=[".", "$"]))
def completion(params: lsp.CompletionParams) -> list[lsp.CompletionItem]:
    document = server.workspace.get_text_document(params.text_document.uri)
    offset = document.offset_at_position(params.position)
    items = complete(document.source, _valid_text(document), offset)

    # what a suggestion replaces; without it, VS Code keeps the `$` that is already written
    typed = document.position_codec.client_num_units(word_before(document.source, offset))
    start = lsp.Position(params.position.line, params.position.character - typed)
    for item in items:
        item.text_edit = lsp.TextEdit(lsp.Range(start, params.position), item.label)
    return items


# errors when a document is opened
@server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
def did_open(params: lsp.DidOpenTextDocumentParams) -> None:
    _publish_diagnostics(server.workspace.get_text_document(params.text_document.uri))


# errors after a pause in typing
@server.feature(lsp.TEXT_DOCUMENT_DID_CHANGE)
async def did_change(params: lsp.DidChangeTextDocumentParams) -> None:
    await asyncio.sleep(_TYPING_PAUSE)
    document = server.workspace.text_documents.get(params.text_document.uri)
    if document and document.version == params.text_document.version:  # not closed or changed since
        _publish_diagnostics(document)


# cleanup when a document is closed
@server.feature(lsp.TEXT_DOCUMENT_DID_CLOSE)
def did_close(params: lsp.DidCloseTextDocumentParams) -> None:
    _valid_texts.pop(params.text_document.uri, None)
    server.publish_diagnostics(params.text_document.uri, [])


def _publish_diagnostics(document: TextDocument) -> None:
    """Replaces the errors shown in the document, except those that textX-LS already reports."""
    diagnostics = [
        lsp.Diagnostic(
            range=_range(document, diagnostic.location),
            message=diagnostic.message,
            severity=_SEVERITIES[diagnostic.severity],
            code=diagnostic.code,
            source="bfsl",
        )
        for diagnostic in check_text(document.source).diagnostics
        if not (diagnostic.code or "").startswith("text.")
    ]
    server.publish_diagnostics(document.uri, diagnostics, document.version)


def _valid_text(document: TextDocument) -> str:
    """The text of the document or, while it has errors, its last version without them."""
    text = document.source
    if text != _valid_texts.get(document.uri) and not translate_text(text).diagnostics:
        _valid_texts[document.uri] = text
    return _valid_texts.get(document.uri, text)


def _document_symbol(document: TextDocument, symbol: Symbol) -> lsp.DocumentSymbol:
    location = _range(document, symbol.loc)
    return lsp.DocumentSymbol(
        name=symbol.name,
        kind=symbol.kind,
        range=location,
        selection_range=location,
        children=[_document_symbol(document, child) for child in symbol.children],
    )


def _line_and_column(document: TextDocument, position: lsp.Position) -> tuple[int, int]:
    """The opposite of ``_range``, for one position."""
    position = document.position_codec.position_from_client_units(document.lines, position)
    return position.line + 1, position.character + 1


def _range(document: TextDocument, loc: SourceLocation | None) -> lsp.Range:
    """The IR counts lines and columns from 1, LSP from 0."""
    assert loc is not None and loc.line is not None and loc.column is not None
    assert loc.end_line is not None and loc.end_column is not None
    start = lsp.Position(loc.line - 1, loc.column - 1)
    end = lsp.Position(loc.end_line - 1, loc.end_column - 1)
    return document.position_codec.range_to_client_units(document.lines, lsp.Range(start, end))
