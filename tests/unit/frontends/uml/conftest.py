from collections.abc import Callable
from pathlib import Path

import pytest
from support import examples

from bfsl.ir import Module

TESTS = Path(__file__).resolve().parents[3]
FIXTURES = TESTS / "fixtures" / "uml"


@pytest.fixture
def png_module() -> Callable[[], Module]:
    """The PNG reference IR shared with the other tests (``tests/support/examples.py``)."""
    return examples.png


@pytest.fixture
def png_mdzip() -> Path:
    return FIXTURES / "png.mdzip"
