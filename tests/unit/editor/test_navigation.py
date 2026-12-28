import pytest

from bfsl.editor.navigation import find_definition, find_references

SPEC = """\
const LIMIT: u32 = 16;
enum Kind: u8 { TEXT = 1; BINARY = 2; }
bitfield Flags: u8 { bit_order msb_first; ack: bits[1]; rest: bits[7]; }
struct Header { length: u32 where $value < LIMIT; flags: Flags; assert size_of(Self) == 5; }
struct Outer { header: Header; }
union Payload { text: Header; other: Header; }
format Main {
    endian big;
    kind: Kind;
    header: Outer;
    if (header.header.flags.ack) == 1 { extra: u8; more: u8; }
    payload: Payload switch kind { TEXT => text; Kind.BINARY => other; default => other; };
    items: Header[] until $last.length == 0;
    crc: u32 using crc32 { covers = [kind, payload]; }
    validate { (kind) == Kind.TEXT; }
}
"""


def position(context: str, name: str) -> tuple[int, int]:
    """Line and column of the last ``name`` inside the only occurrence of ``context``."""
    assert SPEC.count(context) == 1
    offset = SPEC.index(context) + context.rindex(name)
    return SPEC.count("\n", 0, offset) + 1, offset - SPEC.rfind("\n", 0, offset)


@pytest.mark.parametrize(
    ("use", "name", "declaration"),
    [
        ("$value < LIMIT", "LIMIT", "LIMIT: u32"),
        ("kind: Kind", "Kind", "Kind: u8"),
        ("flags: Flags", "Flags", "Flags: u8"),
        ("payload: Payload", "Payload", "Payload {"),
        ("items: Header", "Header", "Header { length"),
        ("size_of(Self", "Self", "Header { length"),
        ("(header", "header", "header: Outer"),
        ("(header.header", "header", "header: Header"),
        ("(header.header.flags", "flags", "flags: Flags"),
        ("(header.header.flags.ack", "ack", "ack: bits"),
        ("switch kind", "kind", "kind: Kind"),
        ("TEXT =>", "TEXT", "TEXT = 1"),
        ("Kind.BINARY", "Kind", "Kind: u8"),
        ("Kind.BINARY", "BINARY", "BINARY = 2"),
        ("=> text", "text", "text: Header"),
        ("default => other", "other", "other: Header"),
        ("$last.length", "length", "length: u32"),
        ("[kind, payload", "payload", "payload: Payload"),
        ("(kind)", "kind", "kind: Kind"),
        ("extra: u8", "extra", "extra: u8"),  # a declaration leads to itself
    ],
)
def test_definition(use: str, name: str, declaration: str) -> None:
    declared = declaration.replace(":", " ").split()[0]
    loc = find_definition(SPEC, SPEC, *position(use, name))
    assert loc is not None
    assert (loc.line, loc.column) == position(declaration, declared)
    assert loc.end_column == position(declaration, declared)[1] + len(declared)


@pytest.mark.parametrize(
    ("context", "word"), [("endian big", "endian"), ("u32 = 16", "16"), ("crc32", "crc32")]
)
def test_text_that_is_not_a_name(context: str, word: str) -> None:
    assert find_definition(SPEC, SPEC, *position(context, word)) is None


@pytest.mark.parametrize(
    "text", ["", "struct A { x: }", "struct A { x: Missing; }", "const A: u8 = missing.name;"]
)
def test_unknown_names(text: str) -> None:
    assert find_definition(text, text, 1, 16) is None


def test_references() -> None:
    uses = [("kind: Kind", "kind"), ("switch kind", "kind"), ("[kind", "kind"), ("(kind", "kind")]
    expected = [position(*use) for use in uses]
    for start in expected:  # the same from every place
        assert [(loc.line, loc.column) for loc in find_references(SPEC, SPEC, *start)] == expected

    without_declaration = find_references(SPEC, SPEC, *expected[1], include_declaration=False)
    assert [(loc.line, loc.column) for loc in without_declaration] == expected[1:]


def test_condition_of_several_fields_is_one_reference() -> None:
    expected = [position("ack: bits", "ack"), position("flags.ack", "ack")]
    found = find_references(SPEC, SPEC, *expected[0])
    assert [(loc.line, loc.column) for loc in found] == expected


def test_same_name_in_another_struct_is_not_a_reference() -> None:
    text = "struct A { n: u8; x: bytes[n]; }\nstruct B { n: u8; x: bytes[n]; }"
    assert [(loc.line, loc.column) for loc in find_references(text, text, 2, 12)] == [(2, 12), (2, 28)]


def test_references_of_text_that_is_not_a_name() -> None:
    assert find_references(SPEC, SPEC, *position("endian big", "endian")) == []


VALID = """\
struct A { x: u8; }
struct B { x: u8; }
struct C {
    a: A;
    b: B;
}
"""


@pytest.mark.parametrize(
    ("text", "line", "expected"),
    [
        (VALID.replace("struct C", "struct New { q:\nstruct C"), 5, 1),  # a line added before the use
        ("struct New { q:\n" + VALID, 5, 2),  # before the declaration too
        (VALID.replace("struct B { x: u8; }\n", "").replace("}\n", "}\n}\n", 1), 4, 1),
        (VALID.replace("struct B { x: u8; }\n", "").replace("b: B;", "b: "), 3, None),
        (VALID.replace("struct A { x", "struct A { "), 4, None),  # the declaration is edited
        (VALID.replace("a: A;", "a: A"), 4, None),  # the line itself is edited
        (VALID + "struct New { q:", 4, 1),
    ],
)
def test_definition_while_the_document_has_errors(text: str, line: int, expected: int | None) -> None:
    assert text.split("\n")[line - 1].startswith("    a: A")
    loc = find_definition(text, VALID, line, 8)
    assert (loc.line if loc else None) == expected


def test_references_while_the_document_has_errors() -> None:
    text = VALID.replace("struct C", "struct New { q:\nstruct C")
    assert [loc.line for loc in find_references(text, VALID, 1, 8)] == [1, 5]
