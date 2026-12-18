import pytest
from support import examples
from support.build import (
    array,
    ascii_,
    bit,
    bitfield,
    bytes_,
    call,
    const,
    decls,
    dot,
    enum,
    field,
    format_,
    hex_,
    module,
    op,
    pad,
    self_,
    struct,
    switch,
    unary,
    union,
    value,
)

from bfsl.analysis import analyze
from bfsl.analysis.functions import (
    FUNCTIONS,
    Function,
    InvalidArgument,
    Param,
    Phase,
    decode_ascii,
    decode_hex,
)
from bfsl.analysis.semantics import INT


def codes(m) -> list[str | None]:
    return [d.code for d in analyze(m).diagnostics]


def const_value(*declarations):
    """Analyze a module with the given declarations; return the value of the first constant."""
    m = module(*declarations)
    sema = analyze(m)
    assert sema.diagnostics == []
    return sema.value_of(decls(m)[0])


@pytest.mark.parametrize(
    "expr, expected",
    [
        (op(op(2, "+", 3), "*", 4), 20),
        (op(0x1F, "&", op(1, "<<", 3)), 8),
        (op(0xF0, ">>", 4), 0xF),
        (op(op(0, "-", 7), "/", 2), -3),  # rounds toward zero, as in C
        (op(op(0, "-", 7), "%", 2), -1),
        (op(7, "%", op(0, "-", 2)), 1),
        (op(5, "^", 3), 6),
        (op(op(1, "|", 2), "-", unary("~", 0)), 4),
        (unary("-", 5), -5),
        (op(unary("-", 7), "/", 2), -3),
        (unary("-", unary("-", 3)), 3),
    ],
)
def test_integer_arithmetic(expr, expected):
    assert const_value(const("C", "i32", expr)) == expected


def test_constants_can_depend_on_later_constants():
    assert const_value(const("A", "u16", op("B", "*", 2)), const("B", "u8", 3)) == 6


def test_constant_cycle():
    m = module(const("A", "u8", op("B", "+", 1)), const("B", "u8", "A"))
    assert codes(m) == ["sema.constant-cycle"]


def test_self_reference():
    assert codes(module(const("A", "u8", "A"))) == ["sema.constant-cycle"]


@pytest.mark.parametrize(
    "type_, value_, ok",
    [
        ("u8", 255, True),
        ("u8", 256, False),
        ("u8", op(0, "-", 1), False),
        ("i8", op(0, "-", 128), True),
        ("i8", unary("-", 128), True),
        ("u8", unary("-", 1), False),
        ("i8", op(0, "-", 129), False),
        ("i8", 127, True),
        ("u64", op(op(1, "<<", 64), "-", 1), True),
        ("u64", op(1, "<<", 64), False),
    ],
)
def test_constants_must_fit_their_type(type_, value_, ok):
    assert codes(module(const("C", type_, value_))) == ([] if ok else ["sema.out-of-range"])


def test_bytes_constants():
    assert const_value(const("M", bytes_(2), hex_("bf01"))) == b"\xbf\x01"
    assert codes(module(const("M", bytes_(2), hex_("BF 01 02")))) == ["sema.length-mismatch"]


def test_byte_sequence_builtins():
    m = module(
        format_(
            "F",
            field("a", bytes_(8), expect=hex_("89 50 4E 47 0d 0a 1a 0a")),
            field("b", bytes_(4), expect=ascii_("IHDR")),
            field("c", bytes_(3), expect=call("zeros", 3)),
        )
    )
    sema = analyze(m)
    assert sema.diagnostics == []
    assert [sema.value_of(f.expect) for f in decls(m)[0].members] == [
        bytes.fromhex("89504E470D0A1A0A"),
        b"IHDR",
        b"\0\0\0",
    ]


@pytest.mark.parametrize("text", ["B", "BF 0", "XY", "0x01"])
def test_invalid_hex(text):
    assert codes(module(const("M", bytes_(1), hex_(text)))) == ["sema.invalid-literal"]


def test_invalid_ascii():
    assert codes(module(const("M", bytes_(2), ascii_("é!")))) == ["sema.invalid-literal"]


def test_decoders():
    assert decode_hex(" 0a FF ") == b"\x0a\xff"
    assert decode_ascii("Hi ~") == b"Hi ~"
    with pytest.raises(ValueError):
        decode_ascii("\t")


@pytest.mark.parametrize(
    "expr, code",
    [
        (op(1, "/", 0), "sema.division-by-zero"),
        (op(1, "%", op(1, "-", 1)), "sema.division-by-zero"),
        (op(1, "<<", op(0, "-", 1)), "sema.negative-shift"),
    ],
)
def test_invalid_operations(expr, code):
    assert codes(module(const("C", "u8", expr))) == [code]


def test_ill_typed_constant_is_reported_once():
    # type checking reports the bytes operand; evaluation must not crash on it
    assert codes(module(const("C", "u8", op(hex_("00"), "+", 1)))) == ["sema.type-mismatch"]
    assert codes(module(const("C", "u8", unary("-", hex_("00"))))) == ["sema.type-mismatch"]


def test_negative_zeros_count():
    m = module(format_("F", field("a", bytes_(0), expect=call("zeros", op(0, "-", 1)))))
    assert codes(m) == ["sema.negative-count"]


def test_enum_member_values():
    m = module(const("BASE", "u8", 0x10), enum("E", "u8", {"A": "BASE", "B": op("BASE", "+", 1)}))
    sema = analyze(m)
    assert sema.diagnostics == []
    assert [sema.value_of(member) for member in decls(m)[1].members] == [0x10, 0x11]


def test_enum_member_value_must_be_an_integer():
    # E.A is a value of enum E, not an integer
    assert codes(module(enum("E", "u8", {"A": 1, "B": dot("E", "A")}))) == ["sema.type-mismatch"]


def test_expected_values_and_case_labels_are_evaluated():
    m = module(
        const("V", "u8", 3),
        enum("K", "u8", {"A": 7}),
        union("U", a="u8"),
        bitfield("B", "u8", bit("x", op(2, "*", 4), expect=op("V", "-", 1))),
        format_(
            "F",
            field("k", "K"),
            field("v", "u8", expect="V"),
            field("u", "U", switch=switch("k", [("A", "a")])),
            pad(op("V", "+", 1)),
        ),
    )
    sema = analyze(m)
    assert sema.diagnostics == []
    member = decls(m)[3].members[0]
    k, v, u, padding = decls(m)[4].members
    assert (sema.value_of(member.width), sema.value_of(member.expect)) == (8, 2)
    assert sema.value_of(v.expect) == 3
    assert sema.value_of(u.switch.cases[0].value) == 7
    assert sema.value_of(padding.size) == 4


def test_lengths_are_evaluated_when_constant():
    m = module(
        const("N", "u8", 4),
        format_("F", field("n", "u8"), field("a", array("u16", op("N", "*", 2))), field("b", bytes_("n"))),
    )
    sema = analyze(m)
    assert sema.diagnostics == []
    _, a, b = decls(m)[1].members
    assert sema.value_of(a.type.count) == 8
    assert sema.value_of(b.type.length) is None  # depends on a field


@pytest.mark.parametrize(
    "member",
    [
        field("x", "u8", expect="n"),  # expect must be constant
        field("x", bytes_(1), expect=call("zeros", "n")),
    ],
)
def test_values_that_must_be_constant(member):
    m = module(format_("F", field("n", "u8"), member))
    assert codes(m) == ["sema.not-constant"]


def test_padding_size_must_be_constant():
    assert codes(module(format_("F", field("n", "u8"), pad("n")))) == ["sema.not-constant"]


def test_switch_case_values_must_be_constant():
    m = module(
        union("U", a="u8"),
        format_("F", field("k", "u8"), field("j", "u8"), field("u", "U", switch=switch("k", [("j", "a")]))),
    )
    assert codes(m) == ["sema.not-constant"]


def test_assert_uses_only_constants_size_of_and_offset_of():
    ok = format_(
        "F",
        field("n", "u8"),
        asserts=[op(op(call("offset_of", "n"), "+", call("size_of", self_())), "<=", op("N", "*", 2))],
    )
    assert codes(module(const("N", "u8", 8), ok)) == []
    bad = format_(
        "F",
        field("n", "u8"),
        field("b", bytes_("n")),
        asserts=[op("n", "==", 1), op(call("len", "b"), "==", 1)],
    )
    assert codes(module(bad)) == ["sema.not-constant", "sema.not-constant"]


def test_examples_values():
    sema = analyze(examples.data_packet())
    assert {d.name: sema.value_of(d) for d in sema.module.declarations[:2]} == {
        "MAX_PAYLOAD_SIZE": 4096,
        "PROTOCOL_VERSION": 1,
    }


def test_where_conditions_are_not_constants():
    m = module(format_("F", field("n", "u8", where=op(value(), ">", 1))))
    sema = analyze(m)
    assert sema.diagnostics == []
    assert sema.value_of(decls(m)[0].members[0].where) is None


def test_struct_used_only_for_layout_has_no_values():
    m = module(struct("S", field("a", "u8")))
    assert analyze(m).values == {}


def test_compile_time_builtins_are_checked_wherever_they_appear():
    m = module(
        format_("F", field("n", "u8"), field("b", bytes_(1), where=op(value(), "==", call("zeros", "n"))))
    )
    assert codes(m) == ["sema.not-constant"]
    m = module(format_("F", field("b", bytes_(1), where=op(value(), "==", hex_("zz")))))
    assert codes(m) == ["sema.invalid-literal"]


def _clamp(low: int, high: int, n: int) -> int:
    if low > high:
        raise InvalidArgument("empty-range", "clamp needs low <= high", index=1)
    return max(low, min(high, n))


@pytest.fixture
def clamp(monkeypatch):
    """A three-parameter compile-time built-in, to show the table is not tied to one argument."""
    params = (Param.INTEGER, Param.INTEGER, Param.INTEGER)
    monkeypatch.setitem(FUNCTIONS, "clamp", Function(params, INT, Phase.COMPILE, _clamp))


def test_builtins_with_several_parameters(clamp):
    assert const_value(const("C", "u8", call("clamp", 1, 10, op(6, "*", 3)))) == 10
    assert codes(module(const("C", "u8", call("clamp", 1, 10)))) == ["sema.arity"]
    assert codes(module(const("C", "u8", call("clamp", 1, hex_("00"), 3)))) == ["sema.type-mismatch"]
    assert codes(module(const("C", "u8", call("clamp", 9, 1, 3)))) == ["sema.empty-range"]
