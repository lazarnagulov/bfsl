from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from support import examples
from support.build import (
    array,
    bit,
    bitfield,
    bytes_,
    const,
    enum,
    field,
    format_,
    module,
    op,
    pad,
    remaining,
    struct,
    union,
    until,
    while_,
)

from bfsl.analysis import analyze
from bfsl.analysis.layout import compute_layout
from bfsl.backends.c.generator import CGenerator, TemplateRenderer
from bfsl.backends.c.view_builder import AnalysisContext


@pytest.fixture
def templates_dir(tmp_path: Path) -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "src" / "bfsl" / "backends" / "c" / "templates"


@pytest.fixture
def generator(templates_dir: Path) -> CGenerator:
    env = Environment(loader=FileSystemLoader(templates_dir), keep_trailing_newline=True)
    return CGenerator(TemplateRenderer(env))


def analyze_ctx(m) -> AnalysisContext:
    sema = analyze(m)
    assert not sema.has_errors, [d.message for d in sema.diagnostics]
    layout = compute_layout(m, sema)
    return AnalysisContext(module=m, semantics=sema, layout=layout)


def gen_headers(
    generator: CGenerator, m, *, module_name: str = "mod", with_analysis: bool = True, tmp_path: Path
) -> tuple[str, str]:
    ctx = analyze_ctx(m) if with_analysis else None
    consts_path = tmp_path / f"{module_name}_consts.h"
    module_path = tmp_path / f"{module_name}.h"
    generator.generate_consts_header(m, consts_path, module_name=module_name, analysis=ctx)
    generator.generate_module_header(m, module_path, module_name=module_name, analysis=ctx)
    return consts_path.read_text(encoding="utf-8"), module_path.read_text(encoding="utf-8")


def test_consts_header_emits_macros_and_guard(generator: CGenerator, tmp_path: Path):
    m = module(
        const("MAX_SIZE", "u16", 4096),
        const("MAGIC", bytes_(2), b"\xbf\x01"),
    )
    consts_h, _ = gen_headers(generator, m, module_name="pkt", tmp_path=tmp_path)

    assert "#ifndef BFSL_PKT_CONSTS_H" in consts_h
    assert "#define BFSL_PKT_CONSTS_H" in consts_h
    assert "#define BFSL_PKT_MAX_SIZE 4096" in consts_h
    assert "#endif // BFSL_PKT_CONSTS_H" in consts_h


def test_module_header_includes_consts_and_forward_declarations(generator: CGenerator, tmp_path: Path):
    u = union("Payload", raw=bytes_(remaining()))
    s = struct("Header", field("id", "u8"))
    f = format_("Packet", field("hdr", "Header"), field("body", "Payload"))
    _, mod_h = gen_headers(generator, module(u, s, f), module_name="net", tmp_path=tmp_path)

    assert '#include "net_consts.h"' in mod_h
    assert "typedef union bfsl_net_payload bfsl_net_payload;" in mod_h
    assert "typedef struct bfsl_net_header bfsl_net_header;" in mod_h
    assert "typedef struct bfsl_net_packet bfsl_net_packet;" in mod_h
    assert "bfsl_parse_packet(" in mod_h


def test_enum_header_closed_and_open(generator: CGenerator, tmp_path: Path):
    closed = enum("Color", "u8", {"RED": 1, "GREEN": 2})
    opened = enum("Kind", "u16", {"UNKNOWN": 0}, open=True)
    _, mod_h = gen_headers(generator, module(closed, opened), module_name="gfx", tmp_path=tmp_path)

    assert "typedef enum bfsl_gfx_color" in mod_h
    assert "BFSL_GFX_COLOR_RED = 1," in mod_h
    assert "open: False" in mod_h
    assert "typedef enum bfsl_gfx_kind" in mod_h
    assert "open: True" in mod_h


def test_bitfield_header_msb_and_lsb_getters_and_offsets(generator: CGenerator, tmp_path: Path):
    flags = bitfield(
        "Flags",
        "u8",
        bit("seq", 1),
        bit("ext", 1),
        bit("res", 6),
        order="msb_first",
    )
    chs = bitfield(
        "Chs",
        "u8",
        bit("sec", 6),
        bit("cyl_hi", 2),
        order="lsb_first",
    )
    _, mod_h = gen_headers(generator, module(flags, chs), module_name="bf", tmp_path=tmp_path)

    assert "uint8_t raw;" in mod_h
    assert "bfsl_read_bf_flags(" in mod_h
    assert "bfsl_read_bf_chs(" in mod_h
    assert "BFSL_BIT_ORDER_MSB" in mod_h
    assert "BFSL_BIT_ORDER_LSB" in mod_h
    assert "bfsl_bf_flags_get_seq(" in mod_h
    assert "bfsl_bf_flags_get_ext(" in mod_h
    assert "bfsl_bf_flags_get_res(" in mod_h
    assert "bfsl_bf_chs_get_sec(" in mod_h
    assert "bfsl_bf_chs_get_cyl_hi(" in mod_h


def test_fixed_arrays_and_bytes_avoid_bfsl_vec(generator: CGenerator, tmp_path: Path):
    inner = struct("Pair", field("a", "u8"), field("b", "u8"))
    s = struct(
        "Frame",
        field("magic", bytes_(4)),
        field("zero_bytes", bytes_(0)),
        field("ports", array("u16", 3)),
        field("pairs", array("Pair", 2)),
        field("dyn_items", array("u8"), repeat=while_(op(remaining(), ">", 0))),
        field("dyn_bytes", bytes_(remaining())),
    )
    _, mod_h = gen_headers(generator, module(inner, s), module_name="io", tmp_path=tmp_path)

    assert "uint8_t magic[4];" in mod_h
    assert "uint8_t zero_bytes[1];" in mod_h
    assert "uint16_t ports[3];" in mod_h
    assert "bfsl_io_pair pairs[2];" in mod_h
    assert "bfsl_vec dyn_items;" in mod_h
    assert "bfsl_vec dyn_bytes;" in mod_h


def test_padding_is_comment_only_not_struct_field(generator: CGenerator, tmp_path: Path):
    s = struct(
        "Aligned",
        field("a", "u8"),
        pad(3),
        field("b", "u32"),
        pad(2, if_=op("a", "!=", 0)),
    )
    _, mod_h = gen_headers(generator, module(s), module_name="padtest", tmp_path=tmp_path)

    assert "/* padding pad_1 (3B) */" in mod_h
    assert "pad_1;" not in mod_h
    assert "pad_3;" not in mod_h


def test_empty_struct_emits_dummy_member(generator: CGenerator, tmp_path: Path):
    s = struct("Empty")
    _, mod_h = gen_headers(generator, module(s), module_name="empty", tmp_path=tmp_path)

    assert "typedef struct bfsl_empty_empty" in mod_h
    assert "uint8_t _empty;" in mod_h


def test_union_header_alternatives_and_lifecycle_fns(generator: CGenerator, tmp_path: Path):
    a = struct("A", field("x", "u8"))
    b = struct("B", field("y", "u32"))
    u = union("Choice", a="A", b="B")
    _, mod_h = gen_headers(generator, module(a, b, u), module_name="uni", tmp_path=tmp_path)

    assert "typedef union bfsl_uni_choice" in mod_h
    assert "bfsl_uni_a a;" in mod_h
    assert "bfsl_uni_b b;" in mod_h
    assert "bfsl_read_uni_choice(" in mod_h
    assert "bfsl_uni_choice_free(" in mod_h


def test_composite_layout_comments_and_functions(generator: CGenerator, tmp_path: Path):
    s = struct("Hdr", field("ver", "u8"), pad(1), field("len", "u16"))
    _, mod_h = gen_headers(generator, module(s), module_name="comp", tmp_path=tmp_path)

    assert "/* struct Hdr (endian: inherited, size: 4B) */" in mod_h
    assert "@ 0" in mod_h
    assert "(1B)" in mod_h
    assert "@ 2" in mod_h
    assert "(2B)" in mod_h
    assert "bfsl_read_comp_hdr(" in mod_h
    assert "bfsl_comp_hdr_free(" in mod_h


def test_generator_without_analysis_fallback(generator: CGenerator, tmp_path: Path):
    m = module(
        const("N", "u8", 4),
        struct("S", field("buf", bytes_("N")), field("arr", array("u16", 2))),
    )
    consts_h, mod_h = gen_headers(generator, m, module_name="fb", with_analysis=False, tmp_path=tmp_path)

    assert "#define BFSL_FB_N 4" in consts_h
    assert "bfsl_vec buf;" in mod_h
    assert "uint16_t arr[2];" in mod_h


@pytest.mark.parametrize(
    ("example_fn", "module_name"),
    [
        (examples.png, "png"),
        (examples.data_packet, "data_packet"),
        (examples.messages, "messages"),
    ],
)
def test_examples_generate_valid_headers(generator: CGenerator, example_fn, module_name: str, tmp_path: Path):
    m = example_fn()
    consts_h, mod_h = gen_headers(generator, m, module_name=module_name, tmp_path=tmp_path)

    assert "#ifndef BFSL_" in consts_h
    assert "#ifndef BFSL_" in mod_h
    assert "bfsl_parse_" in mod_h


def test_write_if_changed_idempotency(generator: CGenerator, tmp_path: Path):
    m = examples.data_packet()
    ctx = analyze_ctx(m)
    out = tmp_path / "data_packet.h"

    first = generator.generate_module_header(m, out, module_name="dp", analysis=ctx)
    second = generator.generate_module_header(m, out, module_name="dp", analysis=ctx)

    assert first is True
    assert second is False


def test_repeated_until_does_not_force_fixed_array(generator: CGenerator, tmp_path: Path):
    f = format_("List", field("items", array("u8"), repeat=until(op(remaining(), "==", 0))))
    _, mod_h = gen_headers(generator, module(f), module_name="rep", tmp_path=tmp_path)

    assert "bfsl_vec items;" in mod_h
