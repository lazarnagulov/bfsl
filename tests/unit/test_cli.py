import shutil
from pathlib import Path

import pytest

from bfsl import __version__
from bfsl.cli import EXIT_ERRORS, EXIT_OK, EXIT_USAGE, build_parser, main

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def png(tmp_path: Path) -> Path:
    """A copy of the PNG specification in an empty directory, so no configuration is found."""
    return Path(shutil.copy(FIXTURES / "text" / "png.bfsl", tmp_path))


def write(tmp_path: Path, text: str, name: str = "spec.bfsl") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_generate_defaults():
    args = build_parser().parse_args(["generate", "spec.bfsl"])
    assert (args.spec, args.target, args.output, args.module_name, args.config) == (
        "spec.bfsl",
        "c",
        None,
        None,
        None,
    )


def test_command_is_required():
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == EXIT_USAGE


# --- check ---


def test_check_a_valid_specification(png, capsys):
    assert main(["check", str(png)]) == EXIT_OK
    captured = capsys.readouterr()
    assert "no problems found" in captured.out
    assert captured.err == ""


def test_check_reports_diagnostics_in_source_order(tmp_path, capsys):
    spec = write(tmp_path, "const N: u8 = 300;\nformat F { endian big; x: u8 where $value > M; }\n")
    assert main(["check", str(spec)]) == EXIT_ERRORS
    lines = capsys.readouterr().err.splitlines()
    assert lines == [
        f"{spec}:1:15: error: 300 does not fit in u8 (constant 'N') [sema.out-of-range]",
        f"{spec}:2:45: error: unknown name 'M' [sema.unknown-name]",
    ]


def test_check_reports_syntax_errors(tmp_path, capsys):
    spec = write(tmp_path, "format F {\n  endian big;\n  x: u8 where ;\n}\n")
    assert main(["check", str(spec)]) == EXIT_ERRORS
    assert f"{spec}:3:" in capsys.readouterr().err


@pytest.mark.parametrize(
    "name, code", [("missing.bfsl", "pipeline.read-error"), ("spec.txt", "pipeline.unknown-file-type")]
)
def test_check_reports_files_it_cannot_load(tmp_path, capsys, name, code):
    if name.endswith(".txt"):
        write(tmp_path, "", name=name)
    assert main(["check", str(tmp_path / name)]) == EXIT_ERRORS
    assert f"[{code}]" in capsys.readouterr().err


def test_check_a_uml_model(capsys):
    assert main(["check", str(FIXTURES / "uml" / "png.mdzip")]) == EXIT_OK


# --- generate ---


def test_generate_c_code(png, tmp_path, capsys):
    out = tmp_path / "build"
    assert (
        main(["generate", str(png), "--target", "c", "--output", str(out), "--module-name", "png"]) == EXIT_OK
    )
    assert sorted(p.name for p in out.iterdir()) == ["png.h", "png_consts.h", "png_parse.c"]
    assert f"generated c code in {out}" in capsys.readouterr().out


def test_generate_defaults_to_build_in_the_working_directory(png, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["generate", png.name]) == EXIT_OK
    assert (tmp_path / "build" / "module.h").is_file()


def test_output_option_is_relative_to_the_working_directory(png, tmp_path, monkeypatch):
    config_dir = tmp_path / "project"
    config_dir.mkdir()
    write(config_dir, '[backends.c]\noutput_dir = "configured"\n', name="bfsl.toml")
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    assert (
        main(["generate", str(png), "--config", str(config_dir / "bfsl.toml"), "--output", "here"]) == EXIT_OK
    )
    assert (work / "here" / "module.h").is_file()
    assert not (config_dir / "configured").exists()


def test_generate_uses_the_configuration(png, tmp_path):
    write(tmp_path, '[backends.c]\nmodule_name = "cfg"\noutput_dir = "configured"\n', name="bfsl.toml")
    assert main(["generate", str(png)]) == EXIT_OK
    assert (tmp_path / "configured" / "cfg.h").is_file()


def test_invalid_configuration(png, tmp_path, capsys):
    config = write(tmp_path, '[backends.c]\nmodule_nam = "x"\n', name="other.toml")
    assert (
        main(["generate", str(png), "--config", str(config), "--output", str(tmp_path / "out")]) == EXIT_USAGE
    )
    assert "unknown setting(s) 'module_nam'" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_generate_refuses_a_specification_with_errors(tmp_path, capsys):
    spec = write(tmp_path, "format F { endian big; x: u8 where $value > M; }")
    assert main(["generate", str(spec), "--output", str(tmp_path / "out")]) == EXIT_ERRORS
    err = capsys.readouterr().err
    assert "[sema.unknown-name]" in err and "1 error; no code generated" in err
    assert not (tmp_path / "out").exists()


def test_unknown_target_is_a_usage_error(png):
    with pytest.raises(SystemExit) as exc:
        main(["generate", str(png), "--target", "rust"])
    assert exc.value.code == EXIT_USAGE
