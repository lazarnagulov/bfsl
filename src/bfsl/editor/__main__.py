"""``python -m bfsl.editor``: run the language server on stdin/stdout."""

from bfsl.editor.server import server

if __name__ == "__main__":
    server.start_io()
