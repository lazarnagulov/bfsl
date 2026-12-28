import pytest

from bfsl.editor.outline import find_symbols

SPEC = """\
const LIMIT: u32 = 16;
enum Kind: u8 { TEXT = 1; BINARY = 2; }
bitfield Flags: u8 { bit_order msb_first; ack: bits[1]; rest: bits[7]; }
struct Header { flags: Flags; pad[2]; if (flags.ack == 1) { extra: u8; } }
union Payload { header: Header; other: Header; }
format Main { endian big; kind: Kind; }
"""


def test_declarations_and_members() -> None:
    assert [(s.name, [c.name for c in s.children]) for s in find_symbols(SPEC)] == [
        ("LIMIT", []),
        ("Kind", ["TEXT", "BINARY"]),
        ("Flags", ["ack", "rest"]),
        ("Header", ["flags", "extra"]),
        ("Payload", ["header", "other"]),
        ("Main", ["kind"]),
    ]


@pytest.mark.parametrize("text", ["", "struct A { x: }"])
def test_no_symbols(text: str) -> None:
    assert find_symbols(text) == []
