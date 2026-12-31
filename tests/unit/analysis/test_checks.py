import pytest
from support import examples
from support.build import (
    array,
    ascii_,
    bit,
    bitfield,
    bytes_,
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
    remaining,
    struct,
    switch,
    unary,
    union,
    using,
    value,
    while_,
)

from bfsl.analysis import analyze


def codes(m) -> list[str | None]:
    return [d.code for d in analyze(m).diagnostics]


@pytest.mark.parametrize("example", [examples.png, examples.data_packet, examples.messages])
def test_examples_pass_the_semantic_checks(example):
    assert analyze(example()).diagnostics == []


# --- enums ---


def test_enum_values_must_fit_the_underlying_type():
    assert codes(module(enum("E", "u8", {"A": 0, "B": 255}))) == []
    assert codes(module(enum("E", "i8", {"A": unary("-", 128), "B": 127}))) == []
    m = module(enum("E", "u8", {"A": 0, "B": 256}))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.out-of-range"
    assert diagnostic.location == decls(m)[0].members[1].value.loc
    assert "'B'" in diagnostic.message and "u8" in diagnostic.message
    assert codes(module(enum("E", "u8", {"A": unary("-", 1)}))) == ["sema.out-of-range"]


def test_enum_values_must_be_distinct():
    m = module(const("ONE", "u8", 1), enum("E", "u8", {"A": 1, "B": 2, "C": "ONE"}))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.duplicate-value"
    assert diagnostic.location == decls(m)[1].members[2].value.loc
    assert "'C'" in diagnostic.message and "'A'" in diagnostic.message


def test_same_value_in_two_enums_is_fine():
    assert codes(module(enum("E", "u8", {"A": 1}), enum("F", "u8", {"B": 1}))) == []


# --- unions and switch ---


def _union_module(*members, kind="u8"):
    return module(
        enum("K", "u8", {"A": 1, "B": 2}),
        union("U", a="u8", b="u16"),
        format_("F", field("k", kind), *members),
    )


def test_switch_needs_a_union_field():
    m = _union_module(field("x", "u16", switch=switch("k", [(1, "a")])))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.switch-not-union"
    assert diagnostic.location == decls(m)[2].members[1].type.loc
    assert codes(_union_module(field("x", "K", switch=switch("k", [(1, "a")])))) == ["sema.switch-not-union"]


def test_switch_on_an_unknown_type_is_reported_once():
    assert codes(_union_module(field("x", "Missing", switch=switch("k", [(1, "a")])))) == [
        "sema.unknown-name"
    ]


@pytest.mark.parametrize(
    "decls_",
    [
        [union("U", a="u8"), format_("F", field("x", "U"))],
        [union("U", a="u8"), format_("F", field("n", "u8"), field("xs", array("U", "n")))],
        [union("U", a="u8"), union("V", inner="U")],
        [union("U", a="u8"), union("V", many=array("U", 2))],
    ],
)
def test_union_needs_a_switch(decls_):
    assert codes(module(*decls_)) == ["sema.union-needs-switch"]


@pytest.mark.parametrize("discriminant", [op("k", ">", 0), "s"])
def test_discriminant_is_an_integer_an_enum_or_bytes(discriminant):
    m = module(
        struct("S", field("v", "u8")),
        union("U", a="u8"),
        format_(
            "F", field("k", "u8"), field("s", "S"), field("x", "U", switch=switch(discriminant, [(1, "a")]))
        ),
    )
    assert "sema.type-mismatch" in codes(m)


def test_well_formed_switches():
    m = _union_module(field("x", "U", switch=switch("k", [("A", "a"), ("B", "b")], default="a")), kind="K")
    assert codes(m) == []
    m = module(
        union("U", a="u8", b="u16"),
        format_("F", field("t", bytes_(4)), field("x", "U", switch=switch("t", [(ascii_("IHDR"), "a")]))),
    )
    assert codes(m) == []


@pytest.mark.parametrize(
    "cases, kind",
    [
        ([(1, "a"), (2, "b"), (1, "b")], "u8"),
        ([(1, "a"), (op(0, "+", 1), "b")], "u8"),  # same value, written differently
        ([("A", "a"), ("A", "b")], "K"),
    ],
)
def test_duplicate_case_values(cases, kind):
    m = _union_module(field("x", "U", switch=switch("k", cases)), kind=kind)
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.duplicate-case"
    assert diagnostic.location == decls(m)[2].members[1].switch.cases[-1].value.loc


def test_duplicate_bytes_case_values():
    m = module(
        union("U", a="u8", b="u16"),
        format_(
            "F",
            field("t", bytes_(2)),
            field("x", "U", switch=switch("t", [(hex_("49 48"), "a"), (ascii_("IH"), "b")])),
        ),
    )
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.duplicate-case"
    assert 'hex("49 48")' in diagnostic.message


def test_case_values_that_can_never_match():
    m = _union_module(field("x", "U", switch=switch("k", [(1, "a"), (256, "b")])))
    assert codes(m) == ["sema.out-of-range"]
    m = module(
        union("U", a="u8"),
        format_("F", field("t", bytes_(4)), field("x", "U", switch=switch("t", [(ascii_("IHD"), "a")]))),
    )
    assert codes(m) == ["sema.length-mismatch"]
    m = module(
        bitfield("B", "u8", bit("kind", 2), bit("rest", 6)),
        union("U", a="u8"),
        format_("F", field("b", "B"), field("x", "U", switch=switch(dot("b", "kind"), [(3, "a"), (4, "a")]))),
    )
    assert codes(m) == ["sema.out-of-range"]


# --- field constraints and modifiers ---


@pytest.mark.parametrize(
    "member, code",
    [
        (field("x", "u8", expect=256), "sema.out-of-range"),
        (field("x", "i8", expect=unary("-", 129)), "sema.out-of-range"),
        (field("x", "u16", expect=unary("-", 1)), "sema.out-of-range"),
        (field("x", bytes_(2), expect=hex_("55 AA 00")), "sema.length-mismatch"),
        (field("x", bytes_("N"), expect=ascii_("abc")), "sema.length-mismatch"),  # N = 4
    ],
)
def test_expected_values_must_fit_the_field(member, code):
    m = module(const("N", "u8", 4), format_("F", member))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == code
    assert diagnostic.location == decls(m)[1].members[0].expect.loc


@pytest.mark.parametrize(
    "member",
    [
        field("x", "u8", expect=255),
        field("x", "i8", expect=unary("-", 128)),
        field("x", bytes_(2), expect=hex_("55 AA")),
        field("x", bytes_("N"), expect=ascii_("abcd")),
        field("n", "u8", where=op(value(), "<", 300)),  # `where` conditions are not range-checked
    ],
)
def test_expected_values_that_fit(member):
    assert codes(module(const("N", "u8", 4), format_("F", member))) == []


def test_bitfield_member_expected_values_must_fit_the_width():
    assert codes(module(bitfield("B", "u8", bit("a", 4, expect=15), bit("b", 4)))) == []
    m = module(bitfield("B", "u8", bit("a", 4, expect=16), bit("b", 4)))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.out-of-range"
    assert "bits[4]" in diagnostic.message


@pytest.mark.parametrize("type_", ["E", "B"])
def test_size_is_not_allowed_on_enum_and_bitfield_fields(type_):
    m = module(
        enum("E", "u8", {"A": 1}),
        bitfield("B", "u8", bit("a", 8)),
        format_("F", field("x", type_, size=1)),
    )
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.size-not-allowed"
    assert diagnostic.location == decls(m)[2].members[0].size.loc


def test_size_is_allowed_on_struct_union_and_array_fields():
    m = module(
        struct("S", field("rest", bytes_(remaining()))),
        union("U", a="S"),
        format_(
            "F",
            field("n", "u8"),
            field("s", "S", size="n"),
            field("u", "U", size="n", switch=switch("n", [(1, "a")])),
            field("xs", array("u8"), size="n", repeat=while_(op(remaining(), ">", 0))),
        ),
    )
    assert codes(m) == []


def test_endian_does_not_apply_to_bytes():
    assert codes(module(format_("F", field("x", "u16", endian="little")))) == []
    assert codes(module(format_("F", field("x", array("u16", 2), endian="little")))) == []
    assert codes(module(format_("F", field("x", bytes_(2), endian="little")))) == [
        "sema.endian-not-applicable"
    ]


@pytest.mark.parametrize("type_, ok", [("u32", True), ("u16", False), ("i32", False), (bytes_(4), False)])
def test_checksum_field_has_the_algorithm_type(type_, ok):
    m = module(format_("F", field("a", "u8"), field("crc", type_, checksum=using("crc32", "a"))))
    assert codes(m) == ([] if ok else ["sema.checksum-type"])


def test_unknown_checksum_algorithm_is_reported_once():
    m = module(format_("F", field("a", "u8"), field("crc", "u16", checksum=using("md5", "a"))))
    assert codes(m) == ["sema.unknown-checksum"]


# --- $remaining ---


def test_remaining_bytes_must_be_last():
    m = module(format_("F", field("rest", bytes_(remaining())), field("crc", "u32")))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.remaining-not-last"
    assert diagnostic.location == decls(m)[0].members[0].loc
    assert "'rest'" in diagnostic.message and "'crc'" in diagnostic.message
    assert codes(module(format_("F", field("rest", bytes_(remaining())), pad(1)))) == [
        "sema.remaining-not-last"
    ]


def test_types_that_end_with_remaining_bytes_must_be_last():
    payload = struct("Payload", field("kind", "u8"), field("rest", bytes_(remaining())))
    m = module(payload, format_("F", field("p", "Payload"), field("crc", "u32")))
    assert codes(m) == ["sema.remaining-not-last"]
    m = module(
        struct("Payload", field("rest", bytes_(remaining()))),
        union("U", a="u8", p="Payload"),
        format_("F", field("k", "u8"), field("u", "U", switch=switch("k", [(1, "a")])), field("crc", "u32")),
    )
    assert codes(m) == ["sema.remaining-not-last"]


def test_size_bounds_the_remaining_bytes():
    m = module(
        struct("Payload", field("rest", bytes_(remaining()))),
        format_("F", field("n", "u8"), field("p", "Payload", size="n"), field("crc", "u32")),
    )
    assert codes(m) == []


def test_recursive_types_do_not_loop():
    m = module(
        struct("A", field("n", "u8"), field("b", "B", if_=op("n", "!=", 0))), struct("B", field("a", "A"))
    )
    analyze(m)
