"""The BFSL language server. It runs next to textX-LS, which reports the errors."""

from lsprotocol import types as lsp
from pygls.server import LanguageServer

from bfsl import __version__
from bfsl.editor.folding import find_folds

server = LanguageServer("bfsl", __version__)


@server.feature(lsp.INITIALIZED)
def initialized(_params: lsp.InitializedParams) -> None:
    server.show_message_log(f"BFSL language server {__version__} started")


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
