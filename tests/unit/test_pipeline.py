from pathlib import Path

import pytest

from bfsl.ir import Module, StructDecl
from bfsl.pipeline import check_file, check_module, check_text

FIXTURES = Path(__file__).parents[1] / "fixtures" / "text"


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.bfsl")), ids=lambda path: path.name)
def test_valid_file_runs_every_step(path):
    result = check_file(path)
    assert result.diagnostics == []
    assert result.semantics is not None
    assert result.layout is not None
    assert result.module.loc is not None and result.module.loc.file == str(path)


def test_uml_model_is_loaded_by_its_extension(tmp_path):
    path = tmp_path / "broken.xmi"
    path.write_text("not xml", encoding="utf-8")
    (diagnostic,) = check_file(path).diagnostics
    assert diagnostic.code is not None and diagnostic.code.startswith("uml.")


def test_empty_document_has_no_errors():
    assert not check_text("").has_errors


@pytest.mark.parametrize(
    ("text", "code", "line", "column"),
    [
        ("struct A {\n  x: u8", "text.syntax", 2, 8),
        ("struct A {\n  x: Nope;\n}", "text.semantic", 2, 6),
        ("struct A {\n  x: bytes[n];\n}", "sema.unknown-name", 2, 12),
        ("struct A {\n  x: u8;\n  assert size_of(Self) == 2;\n}", "layout.assert-failed", 3, 10),
    ],
)
def test_errors_of_every_step_have_a_position(text, code, line, column):
    (diagnostic,) = check_text(text).diagnostics
    assert diagnostic.code == code
    assert diagnostic.location is not None
    assert (diagnostic.location.line, diagnostic.location.column) == (line, column)


def test_steps_after_an_error_do_not_run():
    syntax = check_text("struct A {")
    assert syntax.semantics is None and syntax.layout is None

    semantic = check_text("struct A { x: bytes[n]; }")
    assert semantic.semantics is not None and semantic.layout is None


def test_module_that_breaks_an_invariant_is_not_analyzed():
    result = check_module(Module(declarations=[StructDecl(name="")]), [])
    assert result.has_errors
    assert result.semantics is None
