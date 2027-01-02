from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader
from support import examples
from support.build import (
    array,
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
    switch,
    union,
    until,
    using,
    value,
    while_,
)

from bfsl.analysis import analyze
from bfsl.analysis.layout import compute_layout
from bfsl.backends import AnalysisContext
from bfsl.backends.c.generator import CGenerator, TemplateRenderer
from bfsl.backends.c.naming import NameFormatter
from bfsl.backends.c.step_builders import build_parse_function_view
from bfsl.ir import FormatDecl


@pytest.fixture
def generator() -> CGenerator:
    repo_root = Path(__file__).resolve().parents[3]
    templates = repo_root / "src" / "bfsl" / "backends" / "c" / "templates"
    env = Environment(loader=FileSystemLoader(templates), keep_trailing_newline=True)
    return CGenerator(TemplateRenderer(env))


def analyze_ctx(m) -> AnalysisContext:
    sema = analyze(m)
    assert not sema.has_errors, [d.message for d in sema.diagnostics]
    return AnalysisContext(module=m, semantics=sema, layout=compute_layout(m, sema))


def steps_of(*declarations) -> list:
    """Parse steps of the last declaration, which must be a format."""
    m = module(*declarations)
    decl = m.declarations[-1]
    assert isinstance(decl, FormatDecl)
    return build_parse_function_view(decl, "mod", analyze_ctx(m)).steps


def kinds(steps) -> list[str]:
    return [str(step.kind) for step in steps]


def of_kind(steps, kind: str) -> list:
    return [step for step in steps if step.kind == kind]


def render_parser(generator: CGenerator, m, tmp_path: Path) -> str:
    generator.generate_module_parsers(
        m, tmp_path, module_name="mod", analysis=analyze_ctx(m), layout="single"
    )
    return (tmp_path / "mod_parse.c").read_text(encoding="utf-8")


def squash(code: str) -> str:
    return re.sub(r"\s+", " ", code)


def test_plain_fields_read_in_order_and_end_with_cleanup():
    steps = steps_of(format_("F", field("a", "u8"), field("b", "u16")))

    assert kinds(steps) == ["read_int", "read_int", "cleanup"]


def test_expect_and_where_follow_their_read():
    steps = steps_of(format_("F", field("a", "u8", expect=1), field("b", "u8", where=op(value(), ">", 0))))

    assert kinds(steps) == ["read_int", "check_expect_int", "read_int", "check_where", "cleanup"]


def test_conditional_field_is_guarded():
    steps = steps_of(format_("F", field("a", "u8"), field("b", "u8", if_=op("a", "!=", 0))))

    assert kinds(steps) == ["read_int", "condition_guard", "cleanup"]
    assert kinds(of_kind(steps, "condition_guard")[0].body_steps) == ["read_int"]


def test_sized_switch_is_read_inside_a_declared_region():
    steps = steps_of(
        struct("A", field("x", "u8")),
        union("U", a="A"),
        format_(
            "F",
            field("kind", "u8"),
            field("len", "u8"),
            field("body", "U", size="len", switch=switch("kind", [(1, "a")])),
        ),
    )

    assert kinds(steps) == ["declare_region", "read_int", "read_int", "bounded", "cleanup"]
    assert kinds(of_kind(steps, "bounded")[0].body_steps) == ["switch"]


@pytest.mark.parametrize("repeat", [while_(op(remaining(), ">", 0)), until(op(remaining(), "==", 0))])
def test_repeated_field_builds_a_repeat_step(repeat):
    steps = steps_of(format_("F", field("items", array("u8"), repeat=repeat)))

    assert kinds(steps) == ["init_vec", "read_repeat_array", "cleanup"]


def test_validations_run_after_all_fields():
    steps = steps_of(format_("F", field("a", "u8"), field("b", "u8"), validate=[op("a", "<=", "b")]))

    assert kinds(steps) == ["read_int", "read_int", "check_validate", "cleanup"]


def test_checksum_over_adjacent_fields_uses_one_range():
    steps = steps_of(
        format_(
            "F", field("a", "u8"), field("b", "u8"), field("crc", "u32", checksum=using("crc32", "a", "b"))
        )
    )

    (checksum,) = of_kind(steps, "checksum")
    assert checksum.is_contiguous
    assert checksum.range_names == ["covered_crc"]
    assert kinds(steps) == [
        "declare_range",
        "assign",
        "read_int",
        "read_int",
        "assign",
        "read_int",
        "checksum",
        "cleanup",
    ]


@pytest.mark.parametrize(
    ("members", "covers"),
    [
        ([field("a", "u8"), field("skipped", "u8"), field("b", "u8")], ("a", "b")),
        ([field("a", "u8"), pad(1), field("b", "u8")], ("a", "b")),
        ([field("a", "u8"), field("b", "u8")], ("b", "a")),
    ],
    ids=["skipped-field", "padding-between", "reordered"],
)
def test_checksum_over_separate_fields_uses_one_range_per_field(members, covers):
    steps = steps_of(format_("F", *members, field("crc", "u32", checksum=using("crc32", *covers))))

    (checksum,) = of_kind(steps, "checksum")
    assert not checksum.is_contiguous
    assert checksum.range_names == [f"range_{name}" for name in covers]


def test_contiguous_checksum_calls_the_single_range_function(generator: CGenerator, tmp_path: Path):
    m = module(format_("F", field("a", "u8"), field("crc", "u32", checksum=using("crc32", "a"))))

    code = squash(render_parser(generator, m, tmp_path))

    assert (
        "bfsl_crc32_reader_range(cursor->reader, covered_crc[0], covered_crc[1] - covered_crc[0], &computed)"
        in code
    )
    assert "bfsl_crc32_reader_ranges(" not in code


def test_separate_ranges_call_the_runtime_in_covers_order(generator: CGenerator, tmp_path: Path):
    m = module(
        format_(
            "F",
            field("a", "u8"),
            field("skipped", "u8"),
            field("b", "u8"),
            field("crc", "u32", checksum=using("crc32", "b", "a")),
        )
    )

    code = squash(render_parser(generator, m, tmp_path))

    assert "const uint64_t ranges[][2] = { { range_b[0], range_b[1] }, { range_a[0], range_a[1] }, };" in code
    assert (
        "bfsl_crc32_reader_ranges(cursor->reader, ranges, sizeof(ranges) / sizeof(ranges[0]), &computed)"
        in code
    )
    assert "bfsl_gen_crc32_ranges" not in code


@pytest.mark.parametrize(
    ("clauses", "error"),
    [
        ({"expect": 1}, "BFSL_ERR_EXPECT_MISMATCH"),
        ({"where": op(value(), ">", 0)}, "BFSL_ERR_WHERE_FAILED"),
    ],
)
def test_field_constraints_report_their_error(generator: CGenerator, tmp_path: Path, clauses, error):
    m = module(format_("F", field("a", "u8", **clauses)))

    assert error in render_parser(generator, m, tmp_path)


def test_closed_enum_is_checked_and_open_enum_is_not(generator: CGenerator, tmp_path: Path):
    closed = module(enum("E", "u8", {"A": 1}), format_("F", field("e", "E")))
    opened = module(enum("E", "u8", {"A": 1}, open=True), format_("F", field("e", "E")))

    assert "BFSL_ERR_INVALID_ENUM" in render_parser(generator, closed, tmp_path / "closed")
    assert "BFSL_ERR_INVALID_ENUM" not in render_parser(generator, opened, tmp_path / "open")


@pytest.mark.parametrize("example_fn", [examples.png, examples.data_packet, examples.messages])
def test_examples_render_complete_parsers(generator: CGenerator, tmp_path: Path, example_fn):
    m = example_fn()

    code = render_parser(generator, m, tmp_path)

    assert "#error" not in code
    assert "{{" not in code and "{%" not in code
    for decl in m.declarations:
        if isinstance(decl, FormatDecl):
            assert f"{NameFormatter().parse_fn_name(decl.name)}(bfsl_reader* reader, " in code


def test_header_generation_does_not_strip_parser_read_steps(generator: CGenerator, tmp_path: Path):
    m = module(struct("S", field("x", "u8")), format_("F", field("s", "S")))
    ctx = analyze_ctx(m)

    generator.generate_module_header(m, tmp_path / "mod.h", module_name="mod", analysis=ctx)
    generator.generate_module_parsers(m, tmp_path, module_name="mod", analysis=ctx, layout="single")

    assert "bfsl_cursor_read_u8(cursor, &(out->x))" in (tmp_path / "mod_parse.c").read_text(encoding="utf-8")


def test_parser_without_analysis_rejects_a_named_length(generator: CGenerator, tmp_path: Path):
    m = module(const("N", "u8", 4), format_("F", field("buf", bytes_("N"))))

    with pytest.raises(ValueError, match="ExprEmitter is required"):
        generator.generate_module_parsers(m, tmp_path, module_name="mod", layout="single")


def test_per_format_layout_puts_shared_definitions_in_types_file(generator: CGenerator, tmp_path: Path):
    m = module(
        struct("S", field("x", "u8")),
        format_("Ping", field("s", "S")),
        format_("Pong", field("s", "S")),
    )

    generator.generate_module_parsers(m, tmp_path, module_name="mod", analysis=analyze_ctx(m))

    definition = re.compile(r"bfsl_status bfsl_read_mod_s\(bfsl_cursor\* cursor, \w+\* out\) \{")
    assert definition.search((tmp_path / "mod_types.c").read_text(encoding="utf-8"))
    for name in ("Ping", "Pong"):
        code = (tmp_path / f"{name}_parse.c").read_text(encoding="utf-8")
        assert not definition.search(code)
        assert f"bfsl_parse_{name.lower()}(" in code
