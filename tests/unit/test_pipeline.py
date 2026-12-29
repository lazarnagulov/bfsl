import shutil
from pathlib import Path

import pytest
from support.build import located
from textx import generator_for_language_target, metamodel_for_language

from bfsl import pipeline
from bfsl.ir import Field, IntKind, IntType, Module, SourceLocation, StructDecl

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TEXT_SPECS = sorted((FIXTURES / "text").glob("*.bfsl"))


def codes(analysis: pipeline.Analysis) -> list[str | None]:
    return [d.code for d in analysis.diagnostics]


@pytest.fixture
def png(tmp_path: Path) -> Path:
    """A copy of the PNG specification in an empty directory, so no configuration is found."""
    return Path(shutil.copy(FIXTURES / "text" / "png.bfsl", tmp_path))


def write(tmp_path: Path, text: str, name: str = "spec.bfsl") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


# --- analysis ---


@pytest.mark.parametrize("path", [*TEXT_SPECS, FIXTURES / "uml" / "png.mdzip"], ids=lambda p: p.name)
def test_specifications_go_through_every_stage(path):
    analysis = pipeline.analyze_file(path)
    assert analysis.diagnostics == []
    assert analysis.semantics is not None and analysis.layout is not None
    context = analysis.context()
    assert context.module is analysis.module


def test_syntax_errors_stop_before_analysis(tmp_path):
    analysis = pipeline.analyze_file(write(tmp_path, "format F { endian big; x: u8 where ; }"))
    assert codes(analysis) == ["text.syntax"]
    assert analysis.semantics is None and analysis.layout is None
    assert str(analysis.diagnostics[0].location).startswith(str(tmp_path / "spec.bfsl"))


def test_invariant_violations_stop_before_analysis():
    struct = StructDecl(name="S", members=[Field(name="x", type=IntType(kind=IntKind.U8))])
    module = Module(loc=SourceLocation("spec.xmi"), declarations=[struct])  # nodes without locations
    analysis = pipeline.analyze_module(module)
    assert set(codes(analysis)) == {"ir.missing-location"}
    assert analysis.semantics is None


def test_semantic_errors_stop_before_layout(tmp_path):
    analysis = pipeline.analyze_file(write(tmp_path, "format F { endian big; x: u8 where $value > M; }"))
    assert codes(analysis) == ["sema.unknown-name"]
    assert analysis.semantics is not None and analysis.layout is None


def test_layout_errors_are_reported(tmp_path):
    text = "bitfield B: u8 { bit_order msb_first; a: bits[3]; }\nformat F { endian big; b: B; }"
    analysis = pipeline.analyze_file(write(tmp_path, text))
    assert codes(analysis) == ["layout.bitfield-size"]
    assert analysis.has_errors
    with pytest.raises(ValueError):
        analysis.context()


def test_an_empty_specification_goes_through_every_stage():
    module = located(Module(declarations=[]))
    assert isinstance(module, Module)
    analysis = pipeline.analyze_module(module, [])
    assert analysis.diagnostics == [] and analysis.layout is not None


def test_unknown_file_type(tmp_path):
    analysis = pipeline.analyze_file(write(tmp_path, "", name="spec.txt"))
    [diagnostic] = analysis.diagnostics
    assert diagnostic.code == "pipeline.unknown-file-type"
    assert ".bfsl" in diagnostic.message


def test_missing_file(tmp_path):
    assert codes(pipeline.analyze_file(tmp_path / "missing.bfsl")) == ["pipeline.read-error"]


def test_analyze_text():
    text = (FIXTURES / "text" / "png.bfsl").read_text(encoding="utf-8")
    assert pipeline.analyze_text(text, "png.bfsl").diagnostics == []
    assert codes(pipeline.analyze_text("format F { endian big; x: u8 where $value > M; }")) == [
        "sema.unknown-name"
    ]


# --- code generation ---


def test_generate_writes_the_c_files(png, tmp_path):
    out = tmp_path / "out"
    written = pipeline.generate(
        pipeline.analyze_file(png), out, spec_path=png, overrides={"module_name": "png"}
    )
    assert written == out
    assert sorted(p.name for p in out.iterdir()) == ["png.h", "png_consts.h", "png_parse.c"]


def test_generate_reads_the_configuration_next_to_the_specification(png, tmp_path):
    write(tmp_path, '[backends.c]\nmodule_name = "cfg"\noutput_dir = "configured"\n', name="bfsl.toml")
    written = pipeline.generate(pipeline.analyze_file(png), tmp_path / "unused", spec_path=png)
    assert written == tmp_path / "configured"
    assert (written / "cfg.h").is_file()
    assert not (tmp_path / "unused").exists()


def test_overrides_win_over_the_configuration(png, tmp_path):
    write(tmp_path, '[backends.c]\nmodule_name = "cfg"\n', name="bfsl.toml")
    out = tmp_path / "out"
    pipeline.generate(pipeline.analyze_file(png), out, spec_path=png, overrides={"module_name": "cli"})
    assert (out / "cli.h").is_file() and not (out / "cfg.h").exists()


def test_generate_refuses_a_specification_with_errors(tmp_path):
    analysis = pipeline.analyze_file(write(tmp_path, "format F { endian big; x: u8 where $value > M; }"))
    with pytest.raises(pipeline.PipelineError) as error:
        pipeline.generate(analysis, tmp_path / "out")
    assert [d.code for d in error.value.diagnostics] == ["sema.unknown-name"]
    assert "unknown name 'M'" in str(error.value)
    assert not (tmp_path / "out").exists()


def test_unknown_target(png, tmp_path):
    with pytest.raises(ValueError, match="unknown target"):
        pipeline.generate(pipeline.analyze_file(png), tmp_path / "out", target="rust")


def test_generate_file(png, tmp_path):
    analysis = pipeline.generate_file(png, tmp_path / "out", overrides={"module_name": "png"})
    assert analysis.diagnostics == []
    assert (tmp_path / "out" / "png_parse.c").is_file()


def test_textx_generator_uses_the_pipeline(png, tmp_path):
    metamodel = metamodel_for_language("bfsl")
    model = metamodel.model_from_file(str(png))
    generate = generator_for_language_target("bfsl", "c")
    generate(metamodel, model, tmp_path / "out", True, {"module_name": "png"})
    assert (tmp_path / "out" / "png.h").is_file()
