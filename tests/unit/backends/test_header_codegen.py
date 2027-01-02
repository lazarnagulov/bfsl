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
    dot,
    enum,
    field,
    format_,
    module,
    op,
    pad,
    remaining,
    struct,
    switch,
    union,
    until,
)

from bfsl.analysis import analyze
from bfsl.analysis.layout import compute_layout
from bfsl.backends import AnalysisContext
from bfsl.backends.c.generator import CGenerator, TemplateRenderer
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.settings import CGeneratorSettings
from bfsl.ir.nodes import NamedType


@pytest.fixture
def templates_dir() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "src" / "bfsl" / "backends" / "c" / "templates"


@pytest.fixture
def default_settings() -> CGeneratorSettings:
    return CGeneratorSettings()


@pytest.fixture
def generator(templates_dir: Path, default_settings: CGeneratorSettings) -> CGenerator:
    env = Environment(loader=FileSystemLoader(templates_dir), keep_trailing_newline=True)
    renderer = TemplateRenderer(env, default_context={"settings": default_settings})
    return CGenerator(renderer)


def analyze_ctx(m) -> AnalysisContext:
    sema = analyze(m)
    assert not sema.has_errors, [d.message for d in sema.diagnostics]
    layout = compute_layout(m, sema)
    return AnalysisContext(module=m, semantics=sema, layout=layout)


def gen_headers(
    generator: CGenerator,
    m,
    *,
    module_name: str = "mod",
    with_analysis: bool = True,
    settings: CGeneratorSettings | None = None,
    tmp_path: Path,
) -> tuple[str, str]:
    cfg = settings or CGeneratorSettings()
    fmt = NameFormatter.from_settings(cfg)
    ctx = analyze_ctx(m) if with_analysis else None
    consts_path = tmp_path / f"{module_name}_consts.h"
    module_path = tmp_path / f"{module_name}.h"
    generator.generate_consts_header(
        m,
        consts_path,
        module_name=module_name,
        analysis=ctx,
        newline=cfg.newline,
        formatter=fmt,
        settings=cfg,
    )
    generator.generate_module_header(
        m,
        module_path,
        module_name=module_name,
        analysis=ctx,
        newline=cfg.newline,
        formatter=fmt,
        settings=cfg,
    )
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


def test_module_header_includes_consts_and_forward_declarations(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    u = union("Payload", raw=bytes_(remaining()))
    s = struct("Header", field("id", "u8"))
    f = format_(
        "Packet",
        field("hdr", "Header"),
        field("kind", "u8"),
        field("body", "Payload", switch=switch("kind", [(1, "raw")])),
    )
    _, mod_h = gen_headers(
        generator, module(u, s, f), module_name="net", settings=default_settings, tmp_path=tmp_path
    )

    assert '#include "net_consts.h"' in mod_h
    assert f"typedef union {fmt.type_name('union', 'net', 'Payload')} " in mod_h
    assert f"typedef struct {fmt.type_name('struct', 'net', 'Header')} " in mod_h
    assert f"typedef struct {fmt.type_name('format', 'net', 'Packet')} " in mod_h
    assert f"{fmt.parse_fn_name('Packet')}(" in mod_h


def test_enum_header_closed_and_open(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    closed = enum("Color", "u8", {"RED": 1, "GREEN": 2})
    opened = enum("Kind", "u16", {"UNKNOWN": 0}, open=True)
    _, mod_h = gen_headers(
        generator, module(closed, opened), module_name="gfx", settings=default_settings, tmp_path=tmp_path
    )

    closed_type = fmt.type_name("enum", "gfx", "Color")
    opened_type = fmt.type_name("enum", "gfx", "Kind")
    assert f"typedef enum {closed_type}" in mod_h
    assert f"{fmt.enum_member_name(closed_type, 'RED')} = 1," in mod_h
    assert "open: False" in mod_h
    assert f"typedef enum {opened_type}" in mod_h
    assert "open: True" in mod_h


def test_bitfield_header_msb_and_lsb_getters_and_offsets(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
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
    _, mod_h = gen_headers(
        generator, module(flags, chs), module_name="bf", settings=default_settings, tmp_path=tmp_path
    )

    flags_type = fmt.type_name("bitfield", "bf", "Flags")
    chs_type = fmt.type_name("bitfield", "bf", "Chs")
    assert "uint8_t raw;" in mod_h
    assert f"{fmt.read_fn_name('bitfield', 'bf', 'Flags')}(" in mod_h
    assert f"{fmt.read_fn_name('bitfield', 'bf', 'Chs')}(" in mod_h
    # Layout turns both declared orders into offsets from the least significant bit.
    assert "BFSL_BIT_ORDER_LSB" in mod_h
    assert "BFSL_BIT_ORDER_MSB" not in mod_h
    for offset, width in [(7, 1), (6, 1), (0, 6), (0, 6), (6, 2)]:
        assert f"(uint8_t){offset}u,\n            (uint8_t){width}u," in mod_h
    assert f"{flags_type}_get_seq(" in mod_h
    assert f"{flags_type}_get_ext(" in mod_h
    assert f"{flags_type}_get_res(" in mod_h
    assert f"{chs_type}_get_sec(" in mod_h
    assert f"{chs_type}_get_cyl_hi(" in mod_h


def test_fixed_arrays_and_bytes_avoid_bfsl_vec(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    inner = struct("Pair", field("a", "u8"), field("b", "u8"))
    s = struct(
        "Frame",
        field("magic", bytes_(4)),
        field("zero_bytes", bytes_(0)),
        field("ports", array("u16", 3)),
        field("pairs", array("Pair", 2)),
        field("dyn_items", array("u8"), repeat=until(op(remaining(), "==", 0))),
        field("dyn_bytes", bytes_(remaining())),
    )
    _, mod_h = gen_headers(
        generator, module(inner, s), module_name="io", settings=default_settings, tmp_path=tmp_path
    )

    pair_type = fmt.type_name("struct", "io", "Pair")
    assert "uint8_t magic[4];" in mod_h
    assert "uint8_t zero_bytes[1];" in mod_h
    assert "uint16_t ports[3];" in mod_h
    assert f"{pair_type} pairs[2];" in mod_h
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


def test_empty_struct_emits_dummy_member(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    s = struct("Empty")
    _, mod_h = gen_headers(
        generator, module(s), module_name="empty", settings=default_settings, tmp_path=tmp_path
    )

    assert f"typedef struct {fmt.type_name('struct', 'empty', 'Empty')}" in mod_h
    assert "uint8_t _empty;" in mod_h


def test_union_header_alternatives_and_lifecycle_fns(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    a = struct("A", field("x", "u8"))
    b = struct("B", field("y", "u32"))
    u = union("Choice", a="A", b="B")
    _, mod_h = gen_headers(
        generator, module(a, b, u), module_name="uni", settings=default_settings, tmp_path=tmp_path
    )

    choice_type = fmt.type_name("union", "uni", "Choice")
    a_type = fmt.type_name("struct", "uni", "A")
    b_type = fmt.type_name("struct", "uni", "B")
    assert f"typedef union {choice_type}" in mod_h
    assert f"{a_type} a;" in mod_h
    assert f"{b_type} b;" in mod_h
    assert f"{fmt.read_fn_name('union', 'uni', 'Choice')}(" in mod_h
    assert f"{fmt.free_fn_name(choice_type)}(" in mod_h


def test_composite_layout_comments_and_functions(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    s = struct("Hdr", field("ver", "u8"), pad(1), field("len", "u16"))
    _, mod_h = gen_headers(
        generator, module(s), module_name="comp", settings=default_settings, tmp_path=tmp_path
    )

    hdr_type = fmt.type_name("struct", "comp", "Hdr")
    assert "/* struct Hdr (endian: inherited, size: 4B) */" in mod_h
    assert "@ 0" in mod_h
    assert "(1B)" in mod_h
    assert "@ 2" in mod_h
    assert "(2B)" in mod_h
    assert f"{fmt.read_fn_name('struct', 'comp', 'Hdr')}(" in mod_h
    assert f"{fmt.free_fn_name(hdr_type)}(" in mod_h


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
    assert "parse_" in mod_h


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


def test_custom_settings_guard_include_and_naming(generator: CGenerator, tmp_path: Path):
    cfg = CGeneratorSettings(
        header_guard="pragma_once",
        include_style="angle",
        runtime_header="dfir_runtime.h",
        prefix="dfir_",
        naming_case="pascal",
        type_suffix="_t",
        enum_member_uppercase=False,
    )
    fmt = NameFormatter.from_settings(cfg)
    s = struct("Hdr", field("id", "u8"))
    e = enum("Mode", "u8", {"FAST": 1})
    consts_h, mod_h = gen_headers(generator, module(s, e), module_name="pkt", settings=cfg, tmp_path=tmp_path)

    assert "#pragma once" in consts_h
    assert "#pragma once" in mod_h
    assert "#ifndef BFSL_PKT_CONSTS_H" not in consts_h
    assert "#include <dfir_runtime.h>" in mod_h
    assert "#include <pkt_consts.h>" in mod_h

    hdr_type = fmt.type_name("struct", "pkt", "Hdr")
    mode_type = fmt.type_name("enum", "pkt", "Mode")
    assert f"typedef struct {hdr_type}" in mod_h
    assert f"{fmt.enum_member_name(mode_type, 'FAST')} = 1," in mod_h


def test_emit_layout_constants_toggle(generator: CGenerator, tmp_path: Path):
    s = struct("Hdr", field("id", "u8"), field("len", "u16"))
    m = module(s)

    cfg_off = CGeneratorSettings(emit_layout_constants=False)
    consts_off, _ = gen_headers(generator, m, module_name="pkt", settings=cfg_off, tmp_path=tmp_path / "off")
    assert "_SIZE " not in consts_off

    cfg_on = CGeneratorSettings(emit_layout_constants=True)
    consts_on, _ = gen_headers(generator, m, module_name="pkt", settings=cfg_on, tmp_path=tmp_path / "on")
    assert "_SIZE " in consts_on


def test_extra_prefixes_override_per_kind(generator: CGenerator, tmp_path: Path):
    cfg = CGeneratorSettings(
        prefix="base_",
        extra_prefixes={"struct": "s_", "enum": "e_"},
    )
    fmt = NameFormatter.from_settings(cfg)
    s = struct("Hdr", field("id", "u8"))
    e = enum("Kind", "u8", {"A": 1})
    _, mod_h = gen_headers(generator, module(s, e), module_name="pkt", settings=cfg, tmp_path=tmp_path)

    assert f"typedef struct {fmt.type_name('struct', 'pkt', 'Hdr')}" in mod_h
    assert f"typedef enum {fmt.type_name('enum', 'pkt', 'Kind')}" in mod_h


def test_newline_crlf_persists_in_generated_headers(generator: CGenerator, tmp_path: Path):
    cfg = CGeneratorSettings(newline="crlf")
    m = module(const("VER", "u8", 1))
    out_dir = tmp_path / "crlf"
    gen_headers(generator, m, module_name="pkt", settings=cfg, tmp_path=out_dir)

    raw_bytes = (out_dir / "pkt_consts.h").read_bytes()
    assert b"\r\n" in raw_bytes


def test_parser_layout_single_and_per_format_with_filename_pattern(generator: CGenerator, tmp_path: Path):
    m = module(
        format_("Ping", field("seq", "u16")),
        format_("Pong", field("seq", "u16")),
    )
    ctx = analyze_ctx(m)

    single_dir = tmp_path / "single"
    generator.generate_module_parsers(
        m,
        single_dir,
        module_name="net",
        analysis=ctx,
        settings=CGeneratorSettings(parser_layout="single"),
    )
    assert (single_dir / "net_parse.c").exists()
    assert not (single_dir / "Ping_parse.c").exists()

    per_dir = tmp_path / "per_format"
    generator.generate_module_parsers(
        m,
        per_dir,
        module_name="net",
        analysis=ctx,
        settings=CGeneratorSettings(
            parser_layout="per_format",
            parser_filename="{module}_{format}.c",
        ),
    )
    assert (per_dir / "net_Ping.c").exists()
    assert (per_dir / "net_Pong.c").exists()


def test_module_header_topologically_orders_dependent_types(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    fmt = NameFormatter.from_settings(default_settings)
    pkt = format_(
        "Packet",
        field("hdr", "Header"),
        field("payload", "Payload", switch=switch(dot("hdr", "ver"), [(1, "raw")], default="hdr")),
    )
    payload = union("Payload", raw=bytes_(4), hdr="Header")
    hdr = struct("Header", field("ver", "u8"))

    _, mod_h = gen_headers(
        generator,
        module(pkt, payload, hdr),
        module_name="net",
        settings=default_settings,
        tmp_path=tmp_path,
    )

    hdr_def = f"typedef struct {fmt.type_name('struct', 'net', 'Header')} {{"
    payload_def = f"typedef union {fmt.type_name('union', 'net', 'Payload')} {{"
    pkt_def = f"typedef struct {fmt.type_name('format', 'net', 'Packet')} {{"

    assert hdr_def in mod_h
    assert payload_def in mod_h
    assert pkt_def in mod_h
    assert mod_h.index(hdr_def) < mod_h.index(payload_def) < mod_h.index(pkt_def)


def test_module_header_cycle_by_value_raises_before_emitting(
    generator: CGenerator, default_settings: CGeneratorSettings, tmp_path: Path
):
    a_ref = NamedType(name="A")
    b_ref = NamedType(name="B")
    a = struct("A", field("b", b_ref))
    b = struct("B", field("a", a_ref))
    a_ref.target = b
    b_ref.target = a

    m = module(a, b)
    with pytest.raises(ValueError):
        gen_headers(
            generator,
            m,
            module_name="cyc",
            with_analysis=False,
            settings=default_settings,
            tmp_path=tmp_path,
        )
