"""Runs the real server process and talks to it over LSP."""

import asyncio
import sys
from collections.abc import Awaitable, Callable

import pytest
from lsprotocol import types as lsp
from pygls.lsp.client import BaseLanguageClient

URI = "file:///spec.bfsl"


def _with_server[T](text: str, request: Callable[[BaseLanguageClient], Awaitable[T]]) -> tuple[str, T]:
    """Opens ``text`` in a new server and sends a request. Returns the start message and the response."""

    async def session() -> tuple[str, T]:
        client = BaseLanguageClient("test", "0")
        logged: asyncio.Future[str] = asyncio.get_running_loop().create_future()

        @client.feature(lsp.WINDOW_LOG_MESSAGE)
        def log_message(params: lsp.LogMessageParams) -> None:
            logged.set_result(params.message)

        await client.start_io(sys.executable, "-m", "bfsl.editor")
        try:
            await client.initialize_async(lsp.InitializeParams(capabilities=lsp.ClientCapabilities()))
            client.initialized(lsp.InitializedParams())
            document = lsp.TextDocumentItem(URI, "bfsl", 1, text)
            client.text_document_did_open(lsp.DidOpenTextDocumentParams(document))
            response = await request(client)
            message = await logged
            await client.shutdown_async(None)
            client.exit(None)
            return message, response
        finally:
            await client.stop()

    return asyncio.run(asyncio.wait_for(session(), timeout=30))


def test_folding() -> None:
    message, folds = _with_server(
        "// a\n// b\nstruct A {\n    x: u8;\n}\n",
        lambda client: client.text_document_folding_range_async(
            lsp.FoldingRangeParams(lsp.TextDocumentIdentifier(URI))
        ),
    )

    assert "started" in message
    assert folds == [
        lsp.FoldingRange(start_line=2, end_line=3),
        lsp.FoldingRange(start_line=0, end_line=1, kind=lsp.FoldingRangeKind.Comment),
    ]


def test_outline() -> None:
    # the emoji takes two UTF-16 units, so the columns after it differ from Python string indexes
    text = 'const C: bytes[1] = ascii("😀"); struct A {\n    x: u8;\n}\n'
    _, symbols = _with_server(
        text,
        lambda client: client.text_document_document_symbol_async(
            lsp.DocumentSymbolParams(lsp.TextDocumentIdentifier(URI))
        ),
    )

    assert symbols is not None
    constant, struct = symbols
    assert isinstance(struct, lsp.DocumentSymbol) and struct.children
    assert (constant.name, constant.kind) == ("C", lsp.SymbolKind.Constant)
    assert (struct.name, struct.kind) == ("A", lsp.SymbolKind.Struct)
    column = text.index("struct") + 1
    assert struct.range == lsp.Range(lsp.Position(0, column), lsp.Position(2, 1))
    assert struct.children[0].range == lsp.Range(lsp.Position(1, 4), lsp.Position(1, 10))


def test_definition() -> None:
    text = 'struct A {\n    x: u8;\n}\nconst C: bytes[1] = ascii("😀"); struct B { a: A; }\n'
    use = lsp.Position(3, text.splitlines()[3].index("a: A") + 3 + 1)  # one more UTF-16 unit
    _, location = _with_server(
        text,
        lambda client: client.text_document_definition_async(
            lsp.DefinitionParams(lsp.TextDocumentIdentifier(URI), use)
        ),
    )

    assert location == lsp.Location(URI, lsp.Range(lsp.Position(0, 7), lsp.Position(0, 8)))


def test_references() -> None:
    _, locations = _with_server(
        "struct A {\n    x: u8;\n}\nstruct B { a: A; }\n",
        lambda client: client.text_document_references_async(
            lsp.ReferenceParams(
                context=lsp.ReferenceContext(include_declaration=False),
                text_document=lsp.TextDocumentIdentifier(URI),
                position=lsp.Position(0, 7),
            )
        ),
    )

    assert locations == [lsp.Location(URI, lsp.Range(lsp.Position(3, 14), lsp.Position(3, 15)))]


def _change(client: BaseLanguageClient, version: int, text: str) -> None:
    client.text_document_did_change(
        lsp.DidChangeTextDocumentParams(
            lsp.VersionedTextDocumentIdentifier(version, URI),
            [lsp.TextDocumentContentChangeEvent_Type2(text)],
        )
    )


def test_errors_do_not_remove_the_outline() -> None:
    async def names(client: BaseLanguageClient) -> list[str]:
        document = lsp.TextDocumentIdentifier(URI)
        symbols = await client.text_document_document_symbol_async(lsp.DocumentSymbolParams(document))
        return [symbol.name for symbol in symbols or []]

    async def edit(client: BaseLanguageClient) -> list[list[str]]:
        outlines = [await names(client)]
        for version, text in enumerate(["struct A { x: ", "struct B { x: u8; }", ""], start=2):
            _change(client, version, text)
            outlines.append(await names(client))
        return outlines

    _, outlines = _with_server("struct A { x: u8; }", edit)
    assert outlines == [["A"], ["A"], ["B"], []]  # an empty document has no errors


def test_diagnostics() -> None:
    unknown_name = 'const C: bytes[1] = ascii("😀"); struct A { x: bytes[n]; }'
    failed_assert = "struct A {\n    x: u8;\n    assert size_of(Self) == 2;\n}"

    async def edit(client: BaseLanguageClient) -> list[lsp.PublishDiagnosticsParams]:
        published: asyncio.Queue[lsp.PublishDiagnosticsParams] = asyncio.Queue()

        @client.feature(lsp.TEXT_DOCUMENT_PUBLISH_DIAGNOSTICS)
        def publish_diagnostics(params: lsp.PublishDiagnosticsParams) -> None:
            published.put_nowait(params)

        results = [await published.get()]
        _change(client, 2, "struct A { x: u8; }")
        _change(client, 3, failed_assert)
        results.append(await published.get())
        _change(client, 4, "struct A { x: ")
        results.append(await published.get())
        client.text_document_did_close(lsp.DidCloseTextDocumentParams(lsp.TextDocumentIdentifier(URI)))
        results.append(await published.get())
        return results

    _, (opened, changed, syntax_error, closed) = _with_server(unknown_name, edit)

    diagnostic, not_ascii = sorted(opened.diagnostics, key=lambda d: -d.range.start.character)
    column = unknown_name.index("n]") + 1  # the emoji takes two UTF-16 units
    assert diagnostic.range == lsp.Range(lsp.Position(0, column), lsp.Position(0, column + 1))
    assert diagnostic.message == "unknown name 'n'"
    assert "ASCII" in not_ascii.message
    assert (diagnostic.severity, diagnostic.source) == (lsp.DiagnosticSeverity.Error, "bfsl")

    assert changed.version == 3  # version 2 was replaced before the pause ended
    assert [(d.code, d.range.start.line) for d in changed.diagnostics] == [("layout.assert-failed", 2)]
    assert syntax_error.diagnostics == []  # reported by textX-LS
    assert closed.diagnostics == []


def test_completion() -> None:
    text = 'const C: bytes[1] = ascii("😀"); struct A { endian '
    _, items = _with_server(
        text,
        lambda client: client.text_document_completion_async(
            lsp.CompletionParams(lsp.TextDocumentIdentifier(URI), lsp.Position(0, len(text) + 1))
        ),
    )

    here = lsp.Range(lsp.Position(0, len(text) + 1), lsp.Position(0, len(text) + 1))
    keyword = lsp.CompletionItemKind.Keyword
    assert items == [
        lsp.CompletionItem("little", kind=keyword, text_edit=lsp.TextEdit(here, "little")),
        lsp.CompletionItem("big", kind=keyword, text_edit=lsp.TextEdit(here, "big")),
    ]


@pytest.mark.parametrize("typed", ["$", "$va"])
def test_completion_replaces_the_written_dollar(typed: str) -> None:
    text = 'const C: bytes[1] = ascii("😀"); struct A { x: u8 where '
    start = len(text) + 1  # the emoji takes two UTF-16 units
    end = start + len(typed)
    _, items = _with_server(
        text + typed,
        lambda client: client.text_document_completion_async(
            lsp.CompletionParams(lsp.TextDocumentIdentifier(URI), lsp.Position(0, end))
        ),
    )

    assert isinstance(items, list)
    (value,) = [item for item in items if item.label == "$value"]
    assert value.text_edit == lsp.TextEdit(lsp.Range(lsp.Position(0, start), lsp.Position(0, end)), "$value")
