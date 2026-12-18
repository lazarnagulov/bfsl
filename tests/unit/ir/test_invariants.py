from typing import cast

import pytest

from bfsl.diagnostics import Severity
from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitfieldMember,
    BitOrder,
    Builtin,
    BuiltinValue,
    BytesType,
    Call,
    Checksum,
    Endian,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    Module,
    Name,
    NamedType,
    Ref,
    Repeat,
    RepeatKind,
    SourceLocation,
    StringLiteral,
    StructDecl,
    Switch,
    SwitchCase,
    Unary,
    UnaryOp,
    UnionAlternative,
    UnionDecl,
    check_invariants,
)
from bfsl.ir.nodes import ConstDecl, Expr


def u8() -> IntType:
    return IntType(kind=IntKind.U8)


def codes(module) -> list[str | None]:
    return [d.code for d in check_invariants(module)]


def where_clause() -> Expr:
    return Binary(
        op=BinaryOp.GT,
        left=Builtin(value=BuiltinValue.VALUE),
        right=IntLiteral(value=0),
    )


def test_png_example_is_valid(png):
    assert check_invariants(png) == []


def test_conditional_fields_are_valid(build):
    flags = Field(name="flags", type=u8())
    condition = Binary(op=BinaryOp.NE, left=Name(name="flags"), right=IntLiteral(value=0))
    seq = Field(name="seq", type=IntType(kind=IntKind.U32), condition=condition)
    assert codes(build(flags, seq)) == []


def test_root_must_be_a_module():
    assert codes(StructDecl(name="S")) == ["ir.node-type"]


def test_violations_are_errors_with_the_node_location(build):
    field = Field(name="1bad", type=u8(), loc=SourceLocation("spec.bfsl", 4, 5))
    [diagnostic] = check_invariants(build(field))
    assert diagnostic.severity is Severity.ERROR
    assert diagnostic.location == SourceLocation("spec.bfsl", 4, 5)


def test_missing_location_is_reported_at_the_parent_location():
    module = Module(
        loc=SourceLocation("spec.bfsl", 1, 1),
        declarations=[StructDecl(name="S", loc=SourceLocation("spec.bfsl", 2, 1), members=[])],
    )
    struct = cast(StructDecl, module.declarations[0])
    struct.members.append(Field(name="f", type=u8(), loc=None))
    cast(Field, struct.members[0]).type.loc = SourceLocation("spec.bfsl", 3, 8)
    [diagnostic] = check_invariants(module)
    assert diagnostic.code == "ir.missing-location"
    assert diagnostic.location == SourceLocation("spec.bfsl", 2, 1)


@pytest.mark.parametrize(
    "node",
    [
        ConstDecl(name="C", type=u8(), value=IntLiteral(value=1)),
        Field(name="f", type=IntLiteral(value=1)),  # ty: ignore[invalid-argument-type]
        Field(
            name="f",
            type=u8(),
            expect=Binary(op="==", left=IntLiteral(value=1), right=IntLiteral(value=1)),  # ty: ignore[invalid-argument-type]
        ),
        Field(name="f", type=u8(), expect=IntLiteral(value=True)),
        Field(name="f", type=u8(), endian="big"),  # ty: ignore[invalid-argument-type]
    ],
)
def test_attributes_must_have_their_annotated_type(build, node):
    assert codes(build(node)) == ["ir.node-type"]


def test_ir_must_be_a_tree(build):
    condition = Binary(op=BinaryOp.NE, left=Name(name="flags"), right=IntLiteral(value=0))
    a = Field(name="a", type=u8(), condition=condition)
    b = Field(name="b", type=u8(), condition=condition)
    assert codes(build(Field(name="flags", type=u8()), a, b)) == ["ir.shared-node"]


@pytest.mark.parametrize("name", ["", "1st", "$value", "a-b", "a b"])
def test_names_must_be_identifiers(build, name):
    assert codes(build(Field(name=name, type=u8()))) == ["ir.invalid-name"]


def test_reference_names_must_be_identifiers(build):
    assert codes(build(Field(name="f", type=NamedType(name="$T")))) == ["ir.invalid-name"]


_CLAUSES = {
    "expect": lambda: IntLiteral(value=1),
    "where": lambda: Binary(
        op=BinaryOp.GT, left=Builtin(value=BuiltinValue.VALUE), right=IntLiteral(value=0)
    ),
    "size": lambda: IntLiteral(value=4),
    "switch": lambda: Switch(
        discriminant=Name(name="kind"),
        cases=[SwitchCase(value=IntLiteral(value=1), alternative=Ref(name="one"))],
        default=Ref(name="other"),
    ),
    "repeat": lambda: Repeat(kind=RepeatKind.UNTIL, condition=Name(name="done")),
    "checksum": lambda: Checksum(algorithm="crc32", covers=[Ref(name="kind")]),
}


@pytest.mark.parametrize(
    "a, b",
    [
        ("expect", "where"),
        ("repeat", "expect"),
        ("repeat", "where"),
        ("repeat", "switch"),
        ("repeat", "checksum"),
        ("switch", "expect"),
        ("switch", "where"),
        ("switch", "checksum"),
        ("checksum", "expect"),
        ("checksum", "where"),
        ("checksum", "size"),
    ],
)
def test_conflicting_field_clauses(build, a, b):
    if "repeat" in (a, b):
        field_type = ArrayType(element=u8())
    elif "size" in (a, b):
        field_type = NamedType(name="T")
    else:
        field_type = u8()

    field = Field(name="f", type=field_type)

    setattr(field, a, _CLAUSES[a]())
    setattr(field, b, _CLAUSES[b]())

    assert codes(build(field)) == ["ir.modifier-conflict"]


@pytest.mark.parametrize("field_type", [u8(), BytesType(length=IntLiteral(value=4))])
def test_size_is_not_allowed_on_integer_and_bytes_fields(build, field_type):
    assert codes(build(Field(name="f", type=field_type, size=IntLiteral(value=4)))) == ["ir.size-not-allowed"]


def test_size_is_allowed_on_arrays_and_named_types(build):
    array = Field(name="a", type=ArrayType(element=u8(), count=IntLiteral(value=2)), size=IntLiteral(value=4))
    named = Field(name="s", type=NamedType(name="S"), size=IntLiteral(value=4))
    assert codes(build(array, named)) == []


def test_switch_needs_a_case(build):
    switch = Switch(discriminant=Name(name="kind"), default=Ref(name="other"))
    assert codes(build(Field(name="f", type=NamedType(name="U"), switch=switch))) == ["ir.empty-switch"]


def test_checksum_covers_a_field(build):
    checksum = Checksum(algorithm="crc32", covers=[])
    assert codes(build(Field(name="crc", type=IntType(kind=IntKind.U32), checksum=checksum))) == [
        "ir.empty-covers"
    ]


def test_unary_minus(build):
    expect = Unary(op=UnaryOp.NEG, operand=IntLiteral(value=1))
    assert codes(build(Field(name="f", type=IntType(kind=IntKind.I8), expect=expect))) == []


def test_bitfield_member_cannot_have_expect_and_where(located):
    member = BitfieldMember(
        name="m",
        width=IntLiteral(value=8),
        expect=IntLiteral(value=0),
        where=where_clause(),
    )
    bitfield = BitfieldDecl(
        name="B",
        storage=IntKind.U8,
        bit_order=BitOrder.MSB_FIRST,
        members=[member],
    )
    assert codes(located(Module(declarations=[bitfield]))) == ["ir.modifier-conflict"]


def test_repeat_needs_an_array_without_count(build):
    field = Field(
        name="f",
        type=ArrayType(element=u8(), count=IntLiteral(value=4)),
        repeat=Repeat(kind=RepeatKind.WHILE, condition=where_clause()),
    )
    assert codes(build(field)) == ["ir.repeat-array"]


def test_array_without_count_needs_repeat(build):
    assert codes(build(Field(name="f", type=ArrayType(element=u8())))) == ["ir.repeat-array"]


def test_array_without_count_only_as_field_type(located):
    union = UnionDecl(name="U", alternatives=[UnionAlternative(name="a", type=ArrayType(element=u8()))])
    assert codes(located(Module(declarations=[union]))) == ["ir.repeat-array"]


@pytest.mark.parametrize(
    "element",
    [
        BytesType(length=IntLiteral(value=2)),
        ArrayType(element=IntType(kind=IntKind.U8), count=IntLiteral(value=2)),
    ],
)
def test_array_elements_are_integers_or_named_types(build, element):
    field = Field(name="f", type=ArrayType(element=element, count=IntLiteral(value=3)))
    assert codes(build(field)) == ["ir.array-element"]


def test_string_literals_only_in_hex_and_ascii(build):
    def two_bytes(name, expect):
        return Field(name=name, type=BytesType(length=IntLiteral(value=2)), expect=expect)

    ok = two_bytes("a", Call(function="hex", args=[StringLiteral(value="BF 01")]))
    bare = two_bytes("b", StringLiteral(value="BF 01"))
    zeros = two_bytes("c", Call(function="zeros", args=[StringLiteral(value="2")]))
    assert codes(build(ok, bare, zeros)) == ["ir.string-literal", "ir.string-literal"]


def test_format_must_declare_endian(located):
    with_endian = FormatDecl(name="F", endian=Endian.BIG, members=[Field(name="a", type=u8())])
    without_endian = FormatDecl(name="G", members=[Field(name="a", type=u8())])
    assert codes(located(Module(declarations=[with_endian, without_endian]))) == ["ir.format-endian"]


@pytest.mark.parametrize(
    ("const_type", "expected"),
    [
        (u8(), []),
        (BytesType(length=IntLiteral(value=2)), []),
        (NamedType(name="S"), ["ir.const-type"]),
        (ArrayType(element=u8(), count=IntLiteral(value=2)), ["ir.const-type"]),
    ],
)
def test_constants_have_primitive_types(located, const_type, expected):
    const = ConstDecl(name="C", type=const_type, value=IntLiteral(value=1))
    assert codes(located(Module(declarations=[const]))) == expected


@pytest.mark.parametrize(("storage", "expected"), [(IntKind.U8, []), (IntKind.I8, ["ir.bitfield-storage"])])
def test_bitfield_storage_is_unsigned(located, storage, expected):
    member = BitfieldMember(name="m", width=IntLiteral(value=8))
    bitfield = BitfieldDecl(name="B", storage=storage, bit_order=BitOrder.MSB_FIRST, members=[member])
    assert codes(located(Module(declarations=[bitfield]))) == expected
