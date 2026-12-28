"""The BFSL language server. It runs next to textX-LS, which reports the errors."""

from lsprotocol import types as lsp
from pygls.server import LanguageServer

from bfsl import __version__

server = LanguageServer("bfsl", __version__)


@server.feature(lsp.INITIALIZED)
def initialized(_params: lsp.InitializedParams) -> None:
    server.show_message_log(f"BFSL language server {__version__} started")
