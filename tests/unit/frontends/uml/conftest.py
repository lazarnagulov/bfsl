import importlib.util
from collections.abc import Callable
from pathlib import Path

import pytest

from bfsl.ir import Module

TESTS = Path(__file__).resolve().parents[3]
FIXTURES = TESTS / "fixtures" / "uml"


def _reference_png_module() -> Callable[[], Module]:
    """The PNG reference IR shared with the IR tests (``tests/unit/ir/conftest.py``)."""
    spec = importlib.util.spec_from_file_location("ir_reference", TESTS / "unit" / "ir" / "conftest.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.png_module


@pytest.fixture(name="png_module")
def png_module_fixture() -> Callable[[], Module]:
    return _reference_png_module()


@pytest.fixture
def png_mdzip() -> Path:
    return FIXTURES / "png.mdzip"
