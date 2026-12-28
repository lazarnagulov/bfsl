"""Runs the real server process and talks to it over LSP."""

import asyncio
import sys

from lsprotocol import types as lsp
from pygls.lsp.client import BaseLanguageClient


async def _start_and_stop() -> tuple[lsp.InitializeResult, str]:
    client = BaseLanguageClient("test", "0")
    logged: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    @client.feature(lsp.WINDOW_LOG_MESSAGE)
    def log_message(params: lsp.LogMessageParams) -> None:
        logged.set_result(params.message)

    await client.start_io(sys.executable, "-m", "bfsl.editor")
    try:
        result = await client.initialize_async(lsp.InitializeParams(capabilities=lsp.ClientCapabilities()))
        client.initialized(lsp.InitializedParams())
        message = await logged
        await client.shutdown_async(None)
        client.exit(None)
        return result, message
    finally:
        await client.stop()


def test_server_starts() -> None:
    result, message = asyncio.run(asyncio.wait_for(_start_and_stop(), timeout=30))

    assert result.server_info is not None
    assert result.server_info.name == "bfsl"
    assert "started" in message
