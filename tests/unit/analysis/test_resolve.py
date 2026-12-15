import pytest
from support import examples
from support.build import (
    array,
    bit,
    bitfield,
    bytes_,
    const,
    decls,
    enum,
    field,
    format_,
    module,
    op,
    pad,
    struct,
    switch,
    union,
    using,
)

from bfsl.analysis import analyze
from bfsl.ir import ConstDecl, EnumMember, Field, Name, NamedType, UnionAlternative, walk


def codes(m) -> list[str | None]:
    return [d.code for d in analyze(m).diagnostics]


@pytest.mark.parametrize("example", [examples.png, examples.data_packet, examples.messages])
def test_examples_resolve_every_reference(example):
    m = example()
    assert analyze(m).diagnostics == []
    unresolved = [n.name for n in walk(m) if isinstance(n, (Name, NamedType)) and n.target is None]
    assert unresolved == []


def test_references_point_at_their_declarations():
    m = examples.png()
    color_type, image_header, _, chunk_data, chunk, _ = decls(m)
    analyze(m)
    assert image_header.members[3].type.target is color_type
    length, chunk_type, data, crc = chunk.members
    assert data.type.target is chunk_data
    assert data.size.target is length
    assert data.switch.discriminant.target is chunk_type
    assert data.switch.cases[0].alternative.target is chunk_data.alternatives[0]
    assert data.switch.default.target is chunk_data.alternatives[1]
    assert [ref.target for ref in crc.checksum.covers] == [chunk_type, data]


def test_switch_case_names_resolve_to_members_of_the_discriminant_enum():
    m = examples.messages()
    analyze(m)
    kind_enum = decls(m)[0]
    payload = decls(m)[5].members[2]
    assert [case.value.target for case in payload.switch.cases] == kind_enum.members


def test_constants_can_be_used_before_they_are_declared():
    m = module(format_("F", field("data", bytes_("N"))), const("N", "u8", 4))
    assert codes(m) == []
    assert isinstance(decls(m)[0].members[0].type.length.target, ConstDecl)


def test_visible_field_shadows_a_constant():
    m = module(const("n", "u8", 4), format_("F", field("n", "u8"), field("data", bytes_("n"))))
    assert codes(m) == []
    assert isinstance(decls(m)[1].members[1].type.length.target, Field)


def test_unknown_name_is_reported_at_the_reference():
    m = module(format_("F", field("data", bytes_("missing"))))
    [diagnostic] = analyze(m).diagnostics
    assert diagnostic.code == "sema.unknown-name"
    assert "missing" in diagnostic.message
    assert diagnostic.location == decls(m)[0].members[0].type.length.loc


def test_unknown_type():
    assert codes(module(format_("F", field("x", "Missing")))) == ["sema.unknown-name"]


@pytest.mark.parametrize(
    "decls",
    [
        [const("C", "u8", 1), format_("F", field("x", "C"))],
        [format_("G", field("a", "u8")), format_("F", field("x", "G"))],
    ],
)
def test_constants_and_formats_are_not_field_types(decls):
    assert codes(module(*decls)) == ["sema.not-a-type"]


def test_field_used_before_it_is_declared():
    m = module(format_("F", field("data", bytes_("length")), field("length", "u8")))
    assert codes(m) == ["sema.use-before-declaration"]


def test_validate_can_use_every_field():
    m = module(format_("F", field("a", "u8"), field("b", "u8"), validate=[op("a", "<", "b")]))
    assert codes(m) == []


@pytest.mark.parametrize(
    "decls",
    [
        [const("A", "u8", 1), struct("A")],
        [format_("F", field("x", "u8"), field("x", "u16"))],
    ],
)
def test_duplicate_names(decls):
    assert codes(module(*decls)) == ["sema.duplicate-name"]


def test_same_member_name_in_two_enums_is_fine():
    assert codes(module(enum("E", "u8", {"A": 1}), enum("E2", "u8", {"A": 1}))) == []


def test_duplicate_members_and_alternatives():
    e = enum("E", "u8", {"A": 1})
    e.members.append(enum("tmp", "u8", {"A": 2}).members[0])
    b = bitfield("B", "u8", bit("x", 4), bit("x", 4))
    u = union("U", a="u8")
    u.alternatives.append(union("tmp", a="u16").alternatives[0])
    assert codes(module(e, b, u)) == ["sema.duplicate-name"] * 3


@pytest.mark.parametrize("name", ["size", "bytes", "u8", "Self"])
def test_keywords_cannot_be_names(name):
    assert codes(module(format_("F", field(name, "u8")))) == ["sema.reserved-name"]


def test_switch_alternatives_must_exist():
    m = module(
        union("U", a="u8"),
        format_("F", field("k", "u8"), field("x", "U", switch=switch("k", [(1, "a"), (2, "nope")]))),
    )
    assert codes(m) == ["sema.unknown-name"]


def test_checksum_covers_earlier_fields_only():
    m = module(
        format_(
            "F",
            field("a", "u8"),
            field("crc", "u32", checksum=using("crc32", "a", "crc", "b", "nope")),
            field("b", "u8"),
        )
    )
    assert codes(m) == ["sema.checksum-covers-itself", "sema.use-before-declaration", "sema.unknown-name"]


def test_unknown_checksum_algorithm():
    m = module(format_("F", field("a", "u8"), field("crc", "u32", checksum=using("md5", "a"))))
    assert codes(m) == ["sema.unknown-checksum"]


def test_owners_are_recorded():
    m = examples.png()
    sema = analyze(m)
    chunk_data, chunk = decls(m)[3], decls(m)[4]
    assert sema.owner[chunk.members[0]] is chunk
    assert sema.owner[chunk_data.alternatives[0]] is chunk_data
    assert all(isinstance(n, (Field, EnumMember, UnionAlternative)) for n in sema.owner)


def test_array_count_names_are_resolved():
    m = module(format_("F", field("n", "u8"), field("items", array("u16", "n"))))
    assert codes(m) == []
    assert decls(m)[0].members[1].type.count.target is decls(m)[0].members[0]


def test_padding_size_and_condition_are_resolved():
    m = module(format_("F", field("n", "u8"), pad(1, if_=op("n", "!=", 0))))
    assert codes(m) == []
    assert decls(m)[0].members[1].condition.left.target is decls(m)[0].members[0]
    m = module(
        format_("F", pad(1, if_=op("missing", "!=", 0)), pad("n", if_=op("n", "!=", 0)), field("n", "u8"))
    )
    assert codes(m) == ["sema.unknown-name", "sema.use-before-declaration", "sema.use-before-declaration"]
