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
    last,
    module,
    op,
    pad,
    remaining,
    self_,
    string,
    struct,
    switch,
    unary,
    union,
    until,
    value,
    while_,
)

from bfsl.analysis import analyze
from bfsl.analysis.types import BOOL, BYTES, INT, EnumType
from bfsl.ir import BitfieldMember, EnumMember, Field


def codes(m) -> list[str | None]:
    return [d.code for d in analyze(m).diagnostics]


def fmt(*members, **kwargs):
    """A module with enum E, bitfield B, struct S and format F containing ``members``."""
    return module(
        enum("E", "u8", {"A": 1, "B": 2}),
        enum("E2", "u8", {"A": 1}),
        bitfield("B", "u8", bit("lo", 4), bit("hi", 4)),
        struct("S", field("version", "u8")),
        format_("F", field("n", "u8"), field("e", "E"), field("b", "B"), field("s", "S"), *members, **kwargs),
    )


def test_expression_types_are_recorded():
    m = examples.data_packet()
    sema = analyze(m)
    data_packet = decls(m)[-1]
    where = data_packet.members[3].where
    condition = data_packet.members[4].condition
    assert sema.types[where] is BOOL
    assert sema.types[where.left.left] is INT  # $value of a u16 field
    assert sema.types[condition.left] is INT  # flags.sequence_present
    assert sema.types[data_packet.members[0].expect] is BYTES


def test_member_access_resolves_to_members():
    m = examples.data_packet()
    analyze(m)
    condition = decls(m)[-1].members[4].condition
    assert isinstance(condition.left.target, BitfieldMember)
    m = examples.messages()
    sema = analyze(m)
    until_condition = decls(m)[-2].members[0].repeat.condition
    assert isinstance(until_condition.left.target, Field)  # $last.kind
    assert isinstance(until_condition.right.target, EnumMember)  # OptionKind.END
    assert sema.types[until_condition.right] == EnumType(decls(m)[6])


@pytest.mark.parametrize(
    "member",
    [
        field("x", "u8", where=op(value(), "+", 1)),  # where must be boolean
        field("x", "u8", if_="n"),  # integers are not booleans
        field("x", "u8", if_=op("n", "&&", 1)),
        field("x", "u8", if_=unary("!", "n")),
        field("x", "u8", where=op(unary("~", op(value(), ">", 0)), "==", 0)),
        field("x", "u8", where=op(unary("-", op(value(), ">", 0)), "==", 0)),
        field("x", "u8", if_=unary("-", "n")),  # -n is an integer, not a condition
        field("x", "u8", where=op("e", "==", 1)),  # enum vs integer
        field("x", "u8", where=op("e", "==", dot("E2", "A"))),  # different enums
        field("x", "u8", where=op("s", "==", "s")),  # structs cannot be compared
        field("x", "u8", where=op(op("n", "<", 1), "<", 2)),  # comparisons cannot be chained
        field("x", "u8", where=op(op(hex_("00"), "+", 1), ">", 0)),
        field("x", "u8", expect=hex_("00")),  # expect has the field's type
        field("x", "E", expect=1),
        field("x", "E", expect=dot("E2", "A")),
        field("x", bytes_(op("n", ">", 0))),  # lengths are integers
        field("x", "S", size=op("n", "==", 1)),
        field("x", array("u8", hex_("01"))),
    ],
)
def test_type_mismatches(member):
    assert codes(fmt(member)) == ["sema.type-mismatch"]


@pytest.mark.parametrize(
    "member",
    [
        field("x", "E", expect=dot("E", "B")),
        field("x", "E", where=op(value(), "!=", dot("E", "A"))),
        field("x", "S", where=op(dot(value(), "version"), "==", 1)),
        field("x", bytes_(2), expect=ascii_("ok")),
        field("x", "u8", where=op(op(dot("b", "lo"), "<<", 2), ">=", unary("~", 0))),
        field("x", "u8", if_=unary("!", op(dot("s", "version"), "==", 0))),
        field("x", "u8", where=op(unary("-", value()), "<", unary("-", 4))),
    ],
)
def test_well_typed_expressions(member):
    assert codes(fmt(member)) == []


def test_type_names_are_not_values():
    assert codes(fmt(field("x", "u8", where=op(value(), "==", "E")))) == ["sema.type-mismatch"]


@pytest.mark.parametrize(
    "member, code",
    [
        (
            field("x", "u8", where=op(dot("n", "lo"), "==", 0)),
            "sema.unknown-member",
        ),  # integers have no members
        (field("x", "u8", where=op(dot("b", "nope"), "==", 0)), "sema.unknown-member"),
        (field("x", "u8", where=op(dot("E", "C"), "==", dot("E", "A"))), "sema.unknown-member"),
    ],
)
def test_unknown_members(member, code):
    assert codes(fmt(member)) == [code]


@pytest.mark.parametrize(
    "member",
    [
        field("x", "u8", if_=op(value(), ">", 0)),  # $value only in where
        field("x", "u8", expect=value()),
        field("x", bytes_(op(remaining(), "-", 4))),  # $remaining only as the whole length
        field("x", "u8", where=op(remaining(), ">", 0)),
        field("x", array("u8"), repeat=while_(op(last(), "!=", 0))),  # $last only in until
        field("x", "u8", where=op(call("size_of", self_()), ">", 0)),  # size_of only in assert
        field("x", "u8", where=op(self_(), "==", 0)),
    ],
)
def test_misplaced_builtins(member):
    assert codes(fmt(member)) == ["sema.misplaced"]


def test_remaining_is_allowed_in_repeat_conditions_and_as_bytes_length():
    m = fmt(
        field("items", array("u16"), repeat=until(op(op(last(), "==", 0), "||", op(remaining(), "<", 2)))),
        field("rest", bytes_(remaining())),
    )
    assert codes(m) == []


@pytest.mark.parametrize(
    "where, code",
    [
        (op(call("crc", "n"), "==", 0), "sema.unknown-function"),
        (op(call("len", "n", "n"), "==", 0), "sema.arity"),
        (op(call("len", "n"), "==", 0), "sema.type-mismatch"),  # u8 is not an array
        (op(call("len", 3), "==", 0), "sema.not-a-field"),
        (call("present", "E"), "sema.not-a-field"),
        (op(call("hex", "n"), "==", hex_("00")), "sema.type-mismatch"),  # hex takes a string literal
    ],
)
def test_function_calls(where, code):
    assert codes(fmt(field("x", "u8", where=where))) == [code]


def test_valid_function_calls():
    m = fmt(
        field("items", array("u8", "n")),
        field("opt", "u8", if_=op("n", ">", 0)),
        validate=[
            op(call("len", "items"), "==", "n"),
            op(call("present", "opt"), "||", op("n", "==", 0)),
            op(hex_("00 01"), "!=", call("zeros", 2)),
        ],
        asserts=[op(call("offset_of", "e"), "==", 1), op(call("size_of", "S"), "==", call("size_of", "B"))],
    )
    assert codes(m) == []


def test_offset_of_takes_a_field_of_the_enclosing_declaration():
    m = fmt(asserts=[op(call("offset_of", "version"), "==", 0)])
    assert codes(m) == ["sema.unknown-name"]
    m = fmt(asserts=[op(call("offset_of", "S"), "==", 0)])
    assert codes(m) == ["sema.not-a-field"]


def test_switch_case_values_have_the_discriminant_type():
    m = module(
        enum("K", "u8", {"A": 1}),
        union("U", a="u8", b="u16"),
        format_(
            "F",
            field("k", "K"),
            field("t", bytes_(4)),
            field("x", "U", switch=switch("k", [("A", "a"), (2, "b")])),
            field("y", "U", switch=switch("t", [(ascii_("IHDR"), "a"), ("B", "b")])),
        ),
    )
    assert codes(m) == ["sema.type-mismatch", "sema.unknown-name"]


def test_constant_types():
    assert codes(module(const("A", "u8", 1), const("H", bytes_(2), hex_("BF 01")))) == []
    assert codes(module(const("X", "u8", hex_("00")))) == ["sema.type-mismatch"]
    assert codes(module(struct("T"), const("C", "T", 1))) == ["sema.const-type"]


def test_bare_string_literal_does_not_crash_analysis():
    # an invariant violation (reported by check_invariants), so analysis only has to survive it
    analyze(module(const("S", "u8", string("x"))))


def test_bitfield_member_clauses():
    m = module(bitfield("B", "u8", bit("a", 4, expect=0), bit("b", 4, where=op(value(), "<", 9))))
    assert codes(m) == []
    m = module(bitfield("B", "u8", bit("a", 4, expect=hex_("00")), bit("b", 4, where=value())))
    assert codes(m) == ["sema.type-mismatch", "sema.type-mismatch"]


def test_one_error_does_not_cascade():
    assert codes(fmt(field("x", "u8", where=op(op("missing", "+", 1), ">", op("n", "*", 2))))) == [
        "sema.unknown-name"
    ]


def test_padding_condition_is_a_boolean():
    assert codes(fmt(pad(1, if_=op("n", ">", 0)))) == []
    assert codes(fmt(pad(1, if_="n"))) == ["sema.type-mismatch"]


def test_arity_message_names_the_expected_count():
    [diagnostic] = analyze(fmt(field("x", "u8", where=op(call("len", "n", "n"), "==", 0)))).diagnostics
    assert diagnostic.message == "len takes 1 argument, not 2"
