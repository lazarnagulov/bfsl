from pathlib import Path

from jinja2 import DictLoader, Environment

from bfsl.backends.c.backend import CBackend
from bfsl.backends.c.generator import CGenerator, TemplateRenderer
from bfsl.backends.c.settings import CGeneratorSettings
from bfsl.ir.nodes import Module


def _make_backend() -> CBackend:
    env = Environment(
        keep_trailing_newline=True,
        loader=DictLoader(
            {
                "consts.h.j2": "/* consts */\n",
                "module.h.j2": "/* module {{ module_name }} */\n",
                "parse.c.j2": "/* parse {{ module_name }} */\n",
            }
        ),
    )
    renderer = TemplateRenderer(env)
    generator = CGenerator(renderer)
    return CBackend(generator)


def test_c_backend_replaces_existing_files_when_newline_changes(tmp_path: Path) -> None:
    backend = _make_backend()
    module = Module(declarations=[])
    out_dir = tmp_path / "out"

    lf_settings = CGeneratorSettings(
        output_dir=out_dir,
        module_name="demo",
        parser_layout="single",
        newline="lf",
    )
    crlf_settings = CGeneratorSettings(
        output_dir=out_dir,
        module_name="demo",
        parser_layout="single",
        newline="crlf",
    )

    backend.generate(module, lf_settings, out_dir)
    header_path = out_dir / "demo.h"
    lf_bytes = header_path.read_bytes()
    assert b"\n" in lf_bytes
    assert b"\r\n" not in lf_bytes

    backend.generate(module, lf_settings, out_dir)
    assert header_path.read_bytes() == lf_bytes

    backend.generate(module, crlf_settings, out_dir)
    crlf_bytes = header_path.read_bytes()
    assert b"\r\n" in crlf_bytes
    assert crlf_bytes == lf_bytes.replace(b"\n", b"\r\n")


def test_write_if_changed_detects_newline_mismatch(tmp_path: Path) -> None:
    renderer = TemplateRenderer(Environment())
    target = tmp_path / "sample.h"
    content = "line1\nline2\n"

    assert renderer.write_if_changed(target, content, newline="lf") is True
    assert renderer.write_if_changed(target, content, newline="lf") is False
    assert renderer.write_if_changed(target, content, newline="crlf") is True
    assert target.read_bytes() == b"line1\r\nline2\r\n"
    assert renderer.write_if_changed(target, content, newline="crlf") is False
