"""The PNG specification written in `.bfsl` and in UML must give the same IR (#11)."""

from pathlib import Path

import pytest

from bfsl.frontends.text import load_text, translate_text
from bfsl.frontends.uml import load_uml
from bfsl.ir import Module, check_invariants, equivalent

FIXTURES = Path(__file__).parent.parent / "fixtures"
TEXT_PNG = FIXTURES / "text" / "png.bfsl"
UML_PNG = FIXTURES / "uml" / "png.mdzip"


@pytest.fixture(scope="module")
def text_module() -> Module:
    result = load_text(TEXT_PNG)
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    return result.module


@pytest.fixture(scope="module")
def uml_module() -> Module:
    result = load_uml(UML_PNG)
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    return result.module


def test_text_and_uml_give_equivalent_ir(text_module: Module, uml_module: Module) -> None:
    assert equivalent(text_module, uml_module)


def test_comparison_notices_a_changed_specification(uml_module: Module) -> None:
    source = TEXT_PNG.read_text(encoding="utf-8")
    changed = source.replace("compression: u8 expect 0;", "compression: u8 expect 1;")
    assert changed != source

    result = translate_text(changed)
    assert result.diagnostics == []
    assert not equivalent(result.module, uml_module)
