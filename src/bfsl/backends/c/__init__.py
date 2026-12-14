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

    # TODO: Call the pipeline.py once implemented
    _ = (metamodel, model, output_path, overwrite, custom_args, kwargs)
