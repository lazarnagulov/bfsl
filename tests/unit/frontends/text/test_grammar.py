from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from textx import TextXError

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "text"

Parse = Callable[[str], Any]


def rule(obj: Any) -> str:
    """Name of the grammar rule that produced a model object."""
    return type(obj).__name__


@pytest.mark.parametrize(
    "path",
    sorted(FIXTURES.glob("*.bfsl")),
    ids=lambda path: path.stem,
)
def test_documentation_examples_parse(metamodel: Any, path: Path) -> None:
    model = metamodel.model_from_file(str(path))

    assert model.declarations


def test_message_example_from_old_readme(metamodel: Any) -> None:
    model = metamodel.model_from_file(str(FIXTURES / "message.bfsl"))
    declarations = {declaration.name: declaration for declaration in model.declarations}

    assert [rule(declaration) for declaration in model.declarations] == [
        "EnumDecl",
        "BitfieldDecl",
        "StructDecl",
        "StructDecl",
        "StructDecl",
        "UnionDecl",
        "FormatDecl",
    ]
    message = declarations["Message"]
    assert message.endian == "big"
    payload = message.members[-1]
    assert payload.type.ref is declarations["Payload"]
    assert payload.switch.discriminant.name == "kind"
    assert [case.alternative.name for case in payload.switch.cases] == ["text", "binary"]
    assert payload.switch.default.name == "unknown"


def test_declarations(parse: Parse) -> None:
    model = parse(
        """
        const MAX: u16 = 4096;
        const MAGIC: bytes[2] = hex("BF 01");
        enum Kind: u8 open { A = 1; B = 2; }
        bitfield Flags: u16 {
            bit_order lsb_first;
            ready: bits[1];
            mode: bits[3] where $value < 5;
            reserved: bits[12] expect 0;
        }
        """
    )
    const, magic, enum, bitfield = model.declarations

    assert (const.name, const.type.kind, const.value.value) == ("MAX", "u16", 4096)
    assert (rule(magic.type), magic.value.function) == ("BytesType", "hex")
    assert (enum.underlying, enum.open, [member.name for member in enum.members]) == ("u8", True, ["A", "B"])
    assert (bitfield.storage, bitfield.bit_order) == ("u16", "lsb_first")
    assert [member.width.value for member in bitfield.members] == [1, 3, 12]


def test_fields(parse: Parse) -> None:
    model = parse(
        """
        enum Kind: u8 { A = 1; }
        struct Item { value: u8; }
        format F {
            endian little;
            kind: Kind;
            count: u16 endian big;
            items: Item[count];
            rest: Item[] while $remaining > 0;
            pad[2];
            if count != 0 { extra: u8; pad[1]; }
            crc: u32 using crc32 { covers = [kind, count]; }
            assert size_of(Item) == 1;
            validate { count > 0; }
        }
        """
    )
    kind, count, items, rest, padding, conditional, crc = model.declarations[2].members
    declaration = model.declarations[2]

    assert declaration.endian == "little"
    assert rule(kind.type.ref) == "EnumDecl"
    assert count.endian == "big"
    assert (rule(items.type), items.type.count.name) == ("ArrayType", "count")
    assert rest.type.count is None
    assert rest.repeat.kind == "while"
    assert (rule(padding), padding.size.value) == ("Padding", 2)
    assert [rule(member) for member in conditional.members] == ["Field", "Padding"]
    assert crc.checksum.algorithm == "crc32"
    assert [ref.name for ref in crc.checksum.covers] == ["kind", "count"]
    assert len(declaration.assertions) == 1
    assert len(declaration.validations) == 1


@pytest.mark.parametrize(("text", "value"), [("4096", 4096), ("0xBF01", 0xBF01), ("0X10", 16)])
def test_integer_literal_is_converted_to_int(expression: Parse, text: str, value: int) -> None:
    literal = expression(text)

    assert (rule(literal), literal.value) == ("IntLiteral", value)


def test_string_literal_drops_quotes(expression: Parse) -> None:
    call = expression('hex("BF 01")')

    assert (rule(call), call.function) == ("Call", "hex")
    assert [argument.value for argument in call.arguments] == ["BF 01"]


@pytest.mark.parametrize("name", ["value", "remaining", "last"])
def test_builtin_values(expression: Parse, name: str) -> None:
    builtin = expression(f"${name}")

    assert (rule(builtin), builtin.value) == ("Builtin", f"${name}")


def test_levels_without_an_operator_are_removed(expression: Parse) -> None:
    assert rule(expression("x")) == "Name"
    assert rule(expression("(x)").expression) == "Name"


def test_member_access(expression: Parse) -> None:
    comparison = expression("$last.kind == OptionKind.END")
    left, right = comparison.left, comparison.right

    assert (rule(left), left.operand.value) == ("MemberAccess", "$last")
    assert [member.name for member in left.members] == ["kind"]
    assert right.operand.name == "OptionKind"
    assert [member.name for member in right.members] == ["END"]


def test_multiplication_binds_tighter_than_addition(expression: Parse) -> None:
    additive = expression("a + b * c")

    assert (rule(additive), additive.operators) == ("Additive", ["+"])
    assert rule(additive.operands[1]) == "Multiplicative"


@pytest.mark.parametrize("text", ["a-b", "a - b", "a -b"])
def test_binary_minus_keeps_its_operator(expression: Parse, text: str) -> None:
    additive = expression(text)

    assert (rule(additive), additive.operators) == ("Additive", ["-"])
    assert [operand.name for operand in additive.operands] == ["a", "b"]


def test_comparison(expression: Parse) -> None:
    comparison = expression("a <= b + 1")

    assert (rule(comparison), comparison.operator) == ("Comparison", "<=")
    assert (rule(comparison.left), rule(comparison.right)) == ("Name", "Additive")


def test_and_binds_tighter_than_or(expression: Parse) -> None:
    disjunction = expression("a > 0 && b > 0 || c == 1")

    assert (rule(disjunction), disjunction.operators) == ("Or", ["||"])
    assert [rule(operand) for operand in disjunction.operands] == ["And", "Comparison"]


@pytest.mark.parametrize(
    ("text", "level", "operator"),
    [
        ("a | b", "BitOr", "|"),
        ("a || b", "Or", "||"),
        ("a & b", "BitAnd", "&"),
        ("a && b", "And", "&&"),
    ],
)
def test_bitwise_and_logical_operators_are_distinct(
    expression: Parse, text: str, level: str, operator: str
) -> None:
    result = expression(text)

    assert (rule(result), result.operators) == (level, [operator])


def test_names_may_start_with_a_keyword(parse: Parse) -> None:
    model = parse("struct S { sizes: u8; bytes_count: u8; iffy: u8; }")

    assert [field.name for field in model.declarations[0].members] == ["sizes", "bytes_count", "iffy"]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("struct S { size: u8; }", id="keyword-as-name"),
        pytest.param("struct S { a: u8 expect 1 where $value > 0; }", id="expect-and-where"),
        pytest.param("struct S { a: u8; if a != 0 { if a != 1 { b: u8; } } }", id="nested-if"),
        pytest.param("struct S { a: u8 where 0 < $value < 4; }", id="chained-comparison"),
        pytest.param("struct S { a: u8 where a == b + c == d; }", id="chained-equality"),
        pytest.param("struct S { a: bits[3]; }", id="bits-outside-bitfield"),
        pytest.param("struct S { a: u8 where $foo > 0; }", id="unknown-builtin"),
        pytest.param("struct S { a: u8; validate { a > 0; } validate { a > 1; } }", id="two-validate-blocks"),
        pytest.param("struct S { a: Missing; }", id="unknown-type"),
        pytest.param("bitfield B: u8 { a: bits[8]; }", id="bitfield-without-bit-order"),
        pytest.param("struct S { a: bytes[2] expect hex('BF 01'); }", id="single-quoted-string"),
        pytest.param("struct S { a: u8 where 12abc > 0; }", id="malformed-integer"),
        pytest.param("struct S { a: u8 where a b; }", id="missing-operator"),
        pytest.param("struct S { a: u8; b: u8; assert a + b a * 3; }", id="assert-two-expressions"),
        pytest.param("struct S { a: u8; validate { 2 + 3 5 * 4; } }", id="validate-two-expressions"),
        pytest.param("struct S { a: u8; b: u8 where a.b c; }", id="member-access-without-dot"),
        pytest.param("format F { a: u8; }", id="format-without-endian"),
        pytest.param("struct S { a: u8; } const C: S = 1;", id="const-of-struct-type"),
        pytest.param("const C: u8[2] = 1;", id="const-of-array-type"),
        pytest.param("bitfield B: i8 { bit_order msb_first; a: bits[8]; }", id="signed-bitfield-storage"),
        pytest.param("struct S { a: bytes[2][3]; }", id="array-of-bytes"),
    ],
)
def test_invalid_specifications_are_rejected(parse: Parse, text: str) -> None:
    with pytest.raises(TextXError):
        parse(text)
