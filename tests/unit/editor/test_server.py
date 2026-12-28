"""Runs the real server process and talks to it over LSP."""

import asyncio
import sys
from collections.abc import Awaitable, Callable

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
