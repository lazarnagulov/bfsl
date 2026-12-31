import pytest

from bfsl.editor.completion import complete

INT_TYPES = ["u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64"]
DECLARATIONS = ["const", "enum", "bitfield", "struct", "union", "format"]
VALUES = ["hex", "ascii", "zeros", "size_of", "offset_of", "len", "present", "$value", "$remaining", "$last"]

SPEC = """\
const LIMIT: u32 = 16;
enum Kind: u8 { TEXT = 1; BINARY = 2; }
bitfield Flags: u8 { bit_order msb_first; ack: bits[1]; rest: bits[7]; }
struct Header { length: u32; flags: Flags; kind: Kind; }
union Payload { text: Header; other: Header; }
"""
TYPES = ["Kind", "Flags", "Header", "Payload"]
MAIN = "format Main { endian big; kind: Kind; header: Header; data: bytes[4]; "


def labels(text: str) -> list[str]:
    """The labels at the `|` in ``text``, with the declarations of ``SPEC``."""
    return [item.label for item in complete(text.replace("|", ""), SPEC, text.index("|"))]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("|", DECLARATIONS),
        ("struct A { x: u8; } |", DECLARATIONS),
        ("struct A { x: u8; | }", ["pad", "if", "assert", "validate"]),
        ("struct A { endian | }", ["little", "big"]),
        ("struct A {\n    endian |\n}", ["little", "big"]),
        ("bitfield B: u8 { |", ["bit_order"]),
        ("struct A { x: u8; c: u32 using crc32 { |", ["covers"]),
        ('const A: bytes[1] = ascii("//"); con|', DECLARATIONS),
    ],
)
def test_keywords(text: str, expected: list[str]) -> None:
    assert labels(text) == expected


def test_clauses_of_a_field() -> None:
    assert {"size", "endian", "where", "expect", "switch"} <= set(labels("struct A { x: u8 | }"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("struct A { x: |", [*INT_TYPES, "bytes", *TYPES]),
        ("struct A { x: u| }", [*INT_TYPES, "bytes", *TYPES]),  # the editor filters by the typed letters
        ("const A: |", [*INT_TYPES, "bytes"]),
        (MAIN + "x: u32 using |", ["crc32"]),
        (MAIN + "x: u32 using crc32 { covers = [kind, |", ["kind", "header", "data"]),
        (MAIN + "x: Payload switch kind { TEXT => |", ["text", "other"]),
        (MAIN + "x: Payload switch kind { TEXT => text; default => |", ["text", "other"]),
        (MAIN + "validate { Kind.|", ["TEXT", "BINARY"]),
        (MAIN + "validate { header.|", ["length", "flags", "kind"]),
        (MAIN + "validate { header.flags.a|", ["ack", "rest"]),
        (MAIN + "x: Header[] until $last.|", ["length", "flags", "kind"]),
        (MAIN + "validate { data.|", []),
        (MAIN + "validate { kind.|", []),  # a value of an enum has no members
        (MAIN + "validate { len(|", ["Self", "kind", "header", "data"]),
        (MAIN + "assert size_of(|", ["Self", *TYPES]),
    ],
)
def test_names(text: str, expected: list[str]) -> None:
    assert labels(text) == expected


@pytest.mark.parametrize(
    ("text", "names"),
    [
        (MAIN + "x: u8 where |", ["kind", "header", "data"]),  # `x` itself is `$value`
        (MAIN + "x: u8 where $|", ["kind", "header", "data"]),
        (MAIN + "// y: u8;\n x: bytes[|", ["kind", "header", "data"]),
        (MAIN + "if (kind == Kind.TEXT) { extra: u8; x: bytes[|", ["kind", "header", "data", "extra"]),
        (MAIN + "x: Payload switch kind { |", ["TEXT", "BINARY"]),
        (MAIN + "x: Payload switch header.kind { TEXT => text; |", ["TEXT", "BINARY"]),
        (MAIN + "} const A: u32 = |", []),
    ],
)
def test_expressions(text: str, names: list[str]) -> None:
    expected = [*names, "LIMIT", "Kind", *VALUES]
    assert [label for label in labels(text) if label not in ("Self", "default")] == expected


@pytest.mark.parametrize(
    "text",
    [
        "// a comment |",
        "struct A { x: u8; // comment |\n}",
        'const A: bytes[1] = ascii("st|',
        "struct |",  # a new name
        "struct A { x: ; }\nstruct B { y: |",  # an error above the cursor
    ],
)
def test_nothing_fits(text: str) -> None:
    assert labels(text) == []
