from collections.abc import Callable
from pathlib import Path

import pytest

from bfsl.frontends.text import TextResult, load_text, translate_text
from bfsl.ir import (
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitOrder,
    Builtin,
    BuiltinValue,
    BytesType,
    Call,
    ConstDecl,
    Endian,
    EnumDecl,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    MemberAccess,
    Module,
    Name,
    Padding,
    Ref,
    SelfRef,
    SourceLocation,
    StringLiteral,
    StructDecl,
    Unary,
    UnaryOp,
    UnionDecl,
    check_invariants,
    dump,
    equivalent,
    walk,
)

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "text"


def translate(text: str) -> Module:
    result = translate_text(text, file="spec.bfsl")
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    return result.module


def expression(text: str) -> Expr:
    """Translate an expression written as the where constraint of a field."""
    struct = translate(f"struct S {{ x: u8 where {text}; }}").declarations[0]
    assert isinstance(struct, StructDecl)
    field = struct.members[0]
    assert isinstance(field, Field) and field.where is not None
    return field.where


def binary(op: BinaryOp, left: Expr, right: Expr) -> Binary:
    return Binary(op=op, left=left, right=right)


def test_png_example_translates_to_the_reference_ir(png_module: Callable[[], Module]) -> None:
    result = load_text(FIXTURES / "png.bfsl")

    assert result.diagnostics == []
    assert equivalent(result.module, png_module()), dump(result.module)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.bfsl")), ids=lambda path: path.stem)
def test_documentation_examples_satisfy_the_invariants(path: Path) -> None:
    result = load_text(path)

    assert result.diagnostics == []
    assert check_invariants(result.module) == []


def test_every_node_has_a_source_location_in_the_document() -> None:
    path = FIXTURES / "message.bfsl"
    module = load_text(path).module

    for node in walk(module):
        assert node.loc is not None and node.loc.file == str(path)
        assert node.loc.line is not None and node.loc.column is not None
        assert node.loc.end_line is not None and node.loc.end_column is not None


def test_locations_span_the_text_of_the_node() -> None:
    module = translate("struct S {\n    a: u8;\n    b: bytes[a - 1] endian big;\n}\n")
    struct = module.declarations[0]
    assert isinstance(struct, StructDecl)
    field = struct.members[1]
    assert isinstance(field, Field)

    assert struct.loc == SourceLocation("spec.bfsl", 1, 1, 4, 2)
    assert field.loc == SourceLocation("spec.bfsl", 3, 5, 3, 32)
    assert isinstance(field.type, BytesType)
    assert field.type.loc == SourceLocation("spec.bfsl", 3, 8, 3, 20)
    assert field.type.length.loc == SourceLocation("spec.bfsl", 3, 14, 3, 19)


def test_declarations() -> None:
    module = translate(
        """
        const MAX: u16 = 0x1000;
        enum Kind: u8 open { A = 1; }
        bitfield Flags: u8 { bit_order lsb_first; ready: bits[1]; reserved: bits[7] expect 0; }
        struct Item { endian little; value: u16; }
        union Choice { item: Item; raw: bytes[2]; }
        format F { endian big; kind: Kind; }
        """
    )
    const, enum, bitfield, struct, union, fmt = module.declarations

    assert isinstance(const, ConstDecl) and equivalent(const.value, IntLiteral(value=4096))
    assert isinstance(enum, EnumDecl) and (enum.underlying, enum.open) == (IntKind.U8, True)
    assert isinstance(bitfield, BitfieldDecl)
    assert (bitfield.storage, bitfield.bit_order) == (IntKind.U8, BitOrder.LSB_FIRST)
    assert [member.name for member in bitfield.members] == ["ready", "reserved"]
    assert isinstance(struct, StructDecl) and struct.endian is Endian.LITTLE
    assert isinstance(union, UnionDecl) and [alt.name for alt in union.alternatives] == ["item", "raw"]
    assert isinstance(fmt, FormatDecl) and fmt.endian is Endian.BIG


def test_if_block_gives_each_member_its_own_condition() -> None:
    module = translate("struct S { n: u8; if n != 0 { a: u8; pad[1]; } b: u8; }")
    struct = module.declarations[0]
    assert isinstance(struct, StructDecl)
    n, a, padding, b = struct.members
    condition = binary(BinaryOp.NE, Name(name="n"), IntLiteral(value=0))

    assert isinstance(a, Field) and isinstance(padding, Padding)
    assert a.condition is not None and padding.condition is not None
    assert equivalent(a.condition, condition) and equivalent(padding.condition, condition)
    assert a.condition is not padding.condition
    assert isinstance(n, Field) and isinstance(b, Field)
    assert n.condition is None and b.condition is None


def test_switch_and_checksum_refer_to_names() -> None:
    module = translate(
        """
        struct A { x: u8; }
        union U { a: A; other: bytes[$remaining]; }
        struct S {
            kind: u8;
            body: U switch kind { 1 => a; default => other; };
            crc: u32 using crc32 { covers = [kind, body]; }
        }
        """
    )
    struct = module.declarations[2]
    assert isinstance(struct, StructDecl)
    _, body, crc = struct.members
    assert isinstance(body, Field) and body.switch is not None
    assert isinstance(crc, Field) and crc.checksum is not None

    assert [dump(case.alternative) for case in body.switch.cases] == [dump(Ref(name="a"))]
    assert body.switch.default is not None and body.switch.default.name == "other"
    assert [ref.name for ref in crc.checksum.covers] == ["kind", "body"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("42", IntLiteral(value=42)),
        ("0xBF01", IntLiteral(value=0xBF01)),
        ("$remaining", Builtin(value=BuiltinValue.REMAINING)),
        ('hex("BF 01")', Call(function="hex", args=[StringLiteral(value="BF 01")])),
        ("size_of(Self)", Call(function="size_of", args=[SelfRef()])),
        ("OptionKind.END", MemberAccess(operand=Name(name="OptionKind"), member="END")),
        (
            "a.b.c",
            MemberAccess(operand=MemberAccess(operand=Name(name="a"), member="b"), member="c"),
        ),
        ("-x", Unary(op=UnaryOp.NEG, operand=Name(name="x"))),
        ("!present(f)", Unary(op=UnaryOp.NOT, operand=Call(function="present", args=[Name(name="f")]))),
        (
            "a - b - c",
            binary(BinaryOp.SUB, binary(BinaryOp.SUB, Name(name="a"), Name(name="b")), Name(name="c")),
        ),
        (
            "a + b * c",
            binary(BinaryOp.ADD, Name(name="a"), binary(BinaryOp.MUL, Name(name="b"), Name(name="c"))),
        ),
        (
            "(a + b) * c",
            binary(BinaryOp.MUL, binary(BinaryOp.ADD, Name(name="a"), Name(name="b")), Name(name="c")),
        ),
        (
            "($value & 0xF0) == 0 || $value <= 1",
            binary(
                BinaryOp.OR,
                binary(
                    BinaryOp.EQ,
                    binary(BinaryOp.BIT_AND, Builtin(value=BuiltinValue.VALUE), IntLiteral(value=0xF0)),
                    IntLiteral(value=0),
                ),
                binary(BinaryOp.LE, Builtin(value=BuiltinValue.VALUE), IntLiteral(value=1)),
            ),
        ),
    ],
)
def test_expressions(text: str, expected: Expr) -> None:
    assert equivalent(expression(text), expected), dump(expression(text))


def test_binary_location_spans_its_operands() -> None:
    result = expression("a - b - c")

    assert result.loc == SourceLocation("spec.bfsl", 1, 24, 1, 33)
    assert isinstance(result, Binary)
    assert result.left.loc == SourceLocation("spec.bfsl", 1, 24, 1, 29)


def test_names_in_clauses_have_their_own_location() -> None:
    module = translate(
        "union U { a: bytes[1]; b: bytes[2]; }\n"
        "struct S {\n"
        "    k: u8;\n"
        "    u: U switch k { 1 => a; default => b; };\n"
        "    crc: u32 using crc32 { covers = [k, u]; }\n"
        "}\n"
    )
    struct = module.declarations[1]
    assert isinstance(struct, StructDecl)
    _, u, crc = struct.members
    assert isinstance(u, Field) and u.switch is not None and u.switch.default is not None
    assert isinstance(crc, Field) and crc.checksum is not None

    assert u.switch.cases[0].alternative.loc == SourceLocation("spec.bfsl", 4, 26, 4, 27)
    assert u.switch.default.loc == SourceLocation("spec.bfsl", 4, 40, 4, 41)
    assert [ref.loc for ref in crc.checksum.covers] == [
        SourceLocation("spec.bfsl", 5, 38, 5, 39),
        SourceLocation("spec.bfsl", 5, 41, 5, 42),
    ]


def test_parentheses_are_part_of_the_location() -> None:
    result = expression("(a + 1) * 2")

    assert result.loc == SourceLocation("spec.bfsl", 1, 24, 1, 35)
    assert isinstance(result, Binary)
    assert result.left.loc == SourceLocation("spec.bfsl", 1, 24, 1, 31)


@pytest.mark.parametrize(
    ("text", "code", "line", "column"),
    [
        ("struct S {\n    a: u8\n}", "text.syntax", 3, 1),
        ("struct S {\n    a: Missing;\n}", "text.semantic", 2, 8),
    ],
)
def test_errors_become_diagnostics(text: str, code: str, line: int, column: int) -> None:
    result = translate_text(text, file="spec.bfsl")

    assert isinstance(result, TextResult)
    [diagnostic] = result.diagnostics
    assert (diagnostic.code, diagnostic.location) == (code, SourceLocation("spec.bfsl", line, column))
    assert result.module.declarations == []


def test_member_access_locations() -> None:
    result = translate_text("const C: bytes[1] = a.b.c;", file="spec.bfsl").module.declarations[0]
    assert isinstance(result, ConstDecl) and isinstance(result.value, MemberAccess)
    assert result.value.loc == SourceLocation("spec.bfsl", 1, 21, 1, 26)
    assert result.value.operand.loc == SourceLocation("spec.bfsl", 1, 21, 1, 24)


@pytest.mark.parametrize("text", ["", "\n  \n"])
def test_empty_document(text: str) -> None:
    result = translate_text(text)
    assert result.module.declarations == []
    assert result.diagnostics == []


def test_integer_types() -> None:
    module = translate("const C: i32 = -1;")
    const = module.declarations[0]

    assert isinstance(const, ConstDecl) and isinstance(const.type, IntType)
    assert const.type.kind is IntKind.I32
