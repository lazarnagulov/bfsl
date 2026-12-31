"""C code generator."""

from pathlib import Path
from typing import Any

from textx import generator


@generator("bfsl", "c")
def bfsl_c_generator(
    metamodel: Any,
    model: Any,
    output_path: str | Path,
    overwrite: bool,
    custom_args: dict[str, Any] | None = None,
    **kwargs: Any,
) -> None:
    """Generating C parsers from BFSL"""
    from bfsl import pipeline  # imported here: the pipeline imports the C backend

    # textX has already parsed the model, but the pipeline starts from the file so that it
    # reports the same diagnostics as `bfsl generate`. Files are only written when they change,
    # so `overwrite` makes no difference. `custom_args` override the configured settings.
    _ = (metamodel, overwrite, kwargs)
    pipeline.generate_file(model._tx_filename, output_path, target="c", overrides=custom_args)
