from bfsl.diagnostics import Diagnostic
from bfsl.ir import (
    BinaryOp,
    ConstDecl,
    EnumDecl,
    Expr,
    Field,
    IntKind,
    IntLiteral,
    IntType,
    Module,
    Name,
    NamedType,
    Ref,
    SourceLocation,
    StructDecl,
    TypeRef,
    children,
    dump,
    equivalent,
    walk,
)


def test_int_kind_properties():
    assert (IntKind.U16.bits, IntKind.U16.size, IntKind.U16.signed) == (16, 2, False)
    assert (IntKind.I64.bits, IntKind.I64.size, IntKind.I64.signed) == (64, 8, True)


def test_enums_are_their_source_spelling():
    assert IntKind("u8") is IntKind.U8
    assert BinaryOp.SHL == "<<" and str(BinaryOp.SHL) == "<<"
    assert f"{IntKind.I32}" == "i32"


def test_references_are_both_refs_and_expressions_or_types():
    assert isinstance(Name(name="x"), Ref) and isinstance(Name(name="x"), Expr)
    assert isinstance(NamedType(name="T"), Ref) and isinstance(NamedType(name="T"), TypeRef)


def test_walk_is_depth_first_in_source_order():
    const = ConstDecl(name="N", type=IntType(kind=IntKind.U8), value=IntLiteral(value=1))
    field = Field(name="f", type=IntType(kind=IntKind.U8))
    module = Module(declarations=[const, StructDecl(name="S", members=[field])])
    kinds = [type(node).__name__ for node in walk(module)]
    assert kinds == ["Module", "ConstDecl", "IntType", "IntLiteral", "StructDecl", "Field", "IntType"]


def test_resolved_targets_are_not_children():
    enum = EnumDecl(name="E", underlying=IntKind.U8)
    ref = NamedType(name="E", target=enum)
    assert list(children(ref)) == []
    module = Module(declarations=[enum, StructDecl(name="S", members=[Field(name="f", type=ref)])])
    assert sum(node is enum for node in walk(module)) == 1


def test_nodes_compare_by_identity():
    a, b = IntLiteral(value=1), IntLiteral(value=1)
    assert a != b
    assert {a: "a", b: "b"}[a] == "a"


def test_equivalent_ignores_locations_and_targets(png_module, located):
    text = located(png_module(), "png.bfsl")
    uml = png_module()
    for node in walk(uml):
        node.loc = SourceLocation("png.xmi", element="_id")
    next(n for n in walk(uml) if isinstance(n, NamedType)).target = uml.declarations[0]
    assert equivalent(text, uml)


def test_equivalent_detects_differences(png_module):
    other = png_module()
    other.declarations[0].open = True
    assert not equivalent(png_module(), other)


def test_dump_uses_source_spelling():
    assert dump(Field(name="f", type=IntType(kind=IntKind.U16), loc=SourceLocation("a.bfsl", 1, 1))) == {
        "node": "Field",
        "name": "f",
        "type": {"node": "IntType", "kind": "u16"},
        "size": None,
        "endian": None,
        "expect": None,
        "where": None,
        "switch": None,
        "repeat": None,
        "checksum": None,
        "condition": None,
    }
    assert type(dump(IntKind.U16)) is str


def test_source_location_str():
    assert str(SourceLocation("spec.bfsl", 3, 7)) == "spec.bfsl:3:7"
    assert str(SourceLocation("spec.xmi", element="_17_0")) == "spec.xmi [_17_0]"
    assert str(SourceLocation()) == "<unknown>"


def test_diagnostic_str():
    diagnostic = Diagnostic.error("bad", SourceLocation("spec.bfsl", 3, 7), "x.code")
    assert str(diagnostic) == "spec.bfsl:3:7: error: bad [x.code]"
