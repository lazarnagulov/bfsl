import zipfile
from pathlib import Path

from bfsl.frontends.uml.adapter import MDZIP_MODEL_ENTRY, UmlResult, load_uml, translate_xmi
from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    BitfieldDecl,
    BitOrder,
    ConstDecl,
    Endian,
    EnumDecl,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    Name,
    NamedType,
    Padding,
    StructDecl,
    check_invariants,
    equivalent,
    walk,
)

HEAD = (
    "<xmi:XMI xmlns:uml='http://www.omg.org/spec/UML/20110701' "
    "xmlns:xmi='http://www.omg.org/spec/XMI/20110701' "
    "xmlns:BFSL='http://www.magicdraw.com/schemas/BFSL.xmi'>"
    "<uml:Model xmi:type='uml:Model' xmi:id='model' name='Data'>"
    "<packagedElement xmi:type='uml:PrimitiveType' xmi:id='u8' name='u8'/>"
    "<packagedElement xmi:type='uml:PrimitiveType' xmi:id='u16' name='u16'/>"
    "<packagedElement xmi:type='uml:PrimitiveType' xmi:id='bytes' name='bytes'/>"
)


def xmi(elements: str, applications: str) -> UmlResult:
    return translate_xmi(f"{HEAD}{elements}</uml:Model>{applications}</xmi:XMI>", file="m.xmi")


def prop(pid: str, name: str, type_id: str) -> str:
    return f"<ownedAttribute xmi:type='uml:Property' xmi:id='{pid}' name='{name}' type='{type_id}'/>"


def cls(cid: str, name: str, body: str) -> str:
    return f"<packagedElement xmi:type='uml:Class' xmi:id='{cid}' name='{name}'>{body}</packagedElement>"


def codes(result: UmlResult) -> list[str | None]:
    return [d.code for d in result.diagnostics]


# --- the README PNG example ----------------------------------------------------------------------


def test_png_example_matches_reference_ir(png_mdzip: Path, png_module) -> None:
    result = load_uml(png_mdzip)
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    assert equivalent(result.module, png_module())


def test_png_example_locations_point_at_uml_elements(png_mdzip: Path) -> None:
    module = load_uml(png_mdzip).module
    for node in walk(module):
        assert node.loc is not None and node.loc.file == str(png_mdzip)
    png_file = module.declarations[-1]
    assert png_file.loc is not None and png_file.loc.element is not None


def test_reads_plain_xmi(png_mdzip: Path, tmp_path: Path, png_module) -> None:
    plain = tmp_path / "png.xmi"
    plain.write_bytes(zipfile.ZipFile(png_mdzip).read(MDZIP_MODEL_ENTRY))
    assert equivalent(load_uml(plain).module, png_module())


# --- individual mappings -------------------------------------------------------------------------


def test_format_fields_and_padding() -> None:
    result = xmi(
        cls("c", "Packet", prop("a", "sig", "bytes") + prop("b", "len", "u16") + prop("p", "pad", "u8")),
        "<BFSL:BFSLFormat base_Class='c' endian='little'/>"
        "<BFSL:BFSLField base_Property='a' length='2' expect='hex(&quot;BF 01&quot;)'/>"
        "<BFSL:BFSLField base_Property='b' endian='big' condition='present(sig)'/>"
        "<BFSL:BFSLPadding base_Property='p' size='3'/>",
    )
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    (fmt,) = result.module.declarations
    assert isinstance(fmt, FormatDecl) and fmt.name == "Packet" and fmt.endian is Endian.LITTLE
    sig, length, pad = fmt.members
    assert isinstance(sig, Field) and sig.expect is not None
    assert isinstance(length, Field) and length.endian is Endian.BIG and length.condition is not None
    assert isinstance(pad, Padding) and isinstance(pad.size, IntLiteral) and pad.size.value == 3
    assert pad.condition is None
    assert fmt.loc is not None and fmt.loc.element == "c"
    assert sig.loc is not None and sig.loc.element == "a"


def test_conditional_padding() -> None:
    # struct S { n: u8; if n != 0 { a: u8; pad[1]; } }
    result = xmi(
        cls("s", "S", prop("n", "n", "u8") + prop("a", "a", "u8") + prop("p", "pad", "u8")),
        "<BFSL:BFSLStruct base_Class='s'/>"
        "<BFSL:BFSLField base_Property='n'/>"
        "<BFSL:BFSLField base_Property='a' condition='n != 0'/>"
        "<BFSL:BFSLPadding base_Property='p' size='1' condition='n != 0'/>",
    )
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    (struct,) = result.module.declarations
    assert isinstance(struct, StructDecl)
    _, a, pad = struct.members
    expected = Binary(op=BinaryOp.NE, left=Name(name="n"), right=IntLiteral(value=0))
    assert isinstance(a, Field) and a.condition is not None and equivalent(a.condition, expected)
    assert isinstance(pad, Padding) and pad.condition is not None and equivalent(pad.condition, expected)
    assert pad.condition.loc is not None and pad.condition.loc.element == "p"


def test_reports_invalid_padding_condition() -> None:
    result = xmi(
        cls("s", "S", prop("p", "pad", "u8")),
        "<BFSL:BFSLStruct base_Class='s'/><BFSL:BFSLPadding base_Property='p' size='1' condition='n !='/>",
    )
    assert codes(result) == ["uml.expression"]


def test_fixed_count_array() -> None:
    result = xmi(
        cls("c", "S", prop("a", "items", "u8")),
        "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLField base_Property='a' count='n'/>",
    )
    (struct,) = result.module.declarations
    assert isinstance(struct, StructDecl) and struct.endian is None
    field = struct.members[0]
    assert isinstance(field, Field) and isinstance(field.type, ArrayType)
    assert isinstance(field.type.count, Name) and field.type.count.name == "n"


def test_enum_bitfield_and_constant() -> None:
    enum = (
        "<packagedElement xmi:type='uml:Enumeration' xmi:id='e' name='Kind'>"
        "<ownedLiteral xmi:type='uml:EnumerationLiteral' xmi:id='l1' name='A'/>"
        "<ownedLiteral xmi:type='uml:EnumerationLiteral' xmi:id='l2' name='B'/></packagedElement>"
    )
    bits = cls("b", "Flags", prop("w1", "x", "u8") + prop("w2", "y", "u8"))
    consts = cls("k", "Constants", prop("m", "MAX", "u16"))
    result = xmi(
        enum + bits + consts,
        "<BFSL:BFSLEnum base_Enumeration='e' underlying='u8' open='true'/>"
        "<BFSL:BFSLEnumValue base_EnumerationLiteral='l1' value='1'/>"
        "<BFSL:BFSLEnumValue base_EnumerationLiteral='l2' value='0x10'/>"
        "<BFSL:BFSLBitfield base_Class='b' storage='u8' bitOrder='lsb_first'/>"
        "<BFSL:BFSLBitfieldMember base_Property='w1' width='3' where='$value != 0'/>"
        "<BFSL:BFSLBitfieldMember base_Property='w2' width='5'/>"
        "<BFSL:BFSLConst base_Property='m' value='4096'/>",
    )
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    enum_decl, bitfield, const = result.module.declarations
    assert isinstance(enum_decl, EnumDecl) and enum_decl.open and enum_decl.underlying is IntKind.U8
    values = [m.value for m in enum_decl.members]
    assert all(isinstance(v, IntLiteral) for v in values)
    assert [(m.name, m.value.value) for m in enum_decl.members if isinstance(m.value, IntLiteral)] == [
        ("A", 1),
        ("B", 16),
    ]
    assert isinstance(bitfield, BitfieldDecl) and bitfield.bit_order is BitOrder.LSB_FIRST
    assert [m.name for m in bitfield.members] == ["x", "y"]
    assert isinstance(const, ConstDecl) and const.name == "MAX"


def test_named_type_reference() -> None:
    result = xmi(
        cls("h", "Header", prop("a", "v", "u8")) + cls("c", "File", prop("b", "header", "h")),
        "<BFSL:BFSLStruct base_Class='h'/><BFSL:BFSLField base_Property='a'/>"
        "<BFSL:BFSLFormat base_Class='c'/><BFSL:BFSLField base_Property='b'/>",
    )
    file_decl = result.module.declarations[1]
    assert isinstance(file_decl, FormatDecl)
    field = file_decl.members[0]
    assert isinstance(field, Field)
    assert isinstance(field.type, NamedType) and field.type.name == "Header"


# --- problems in the model -----------------------------------------------------------------------


def test_reports_attribute_without_stereotype() -> None:
    result = xmi(cls("c", "S", prop("a", "x", "u8")), "<BFSL:BFSLStruct base_Class='c'/>")
    assert codes(result) == ["uml.missing-stereotype"]
    assert result.diagnostics[0].location is not None and result.diagnostics[0].location.element == "a"


def test_reports_bytes_without_length() -> None:
    result = xmi(
        cls("c", "S", prop("a", "x", "bytes")),
        "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLField base_Property='a'/>",
    )
    assert codes(result) == ["uml.missing-tag"]


def test_reports_invalid_expression() -> None:
    result = xmi(
        cls("c", "S", prop("a", "x", "u8")),
        "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLField base_Property='a' where='$value &gt;'/>",
    )
    assert codes(result) == ["uml.expression"]
    assert "where" in result.diagnostics[0].message


def test_reports_unknown_enum_value() -> None:
    result = xmi(cls("c", "S", ""), "<BFSL:BFSLStruct base_Class='c' endian='middle'/>")
    assert codes(result) == ["uml.tag-value"]


def test_reports_bad_switch_case() -> None:
    result = xmi(
        cls("c", "S", prop("a", "x", "u8")),
        "<BFSL:BFSLStruct base_Class='c'/>"
        "<BFSL:BFSLField base_Property='a' switchOn='k'><switchCases>1</switchCases></BFSL:BFSLField>",
    )
    assert codes(result) == ["uml.switch-case"]


def test_reports_invalid_xml() -> None:
    result = translate_xmi("<not xml", file="bad.xmi")
    assert codes(result) == ["uml.xml"]


def test_class_owned_association_end_is_a_field() -> None:
    # A composition Header -> File drawn in a diagram: the end is an ownedAttribute of File that
    # points at an Association, and the Association lists it as a memberEnd.
    end = (
        "<ownedAttribute xmi:type='uml:Property' xmi:id='end' name='header' type='h' "
        "aggregation='composite' association='as'/>"
    )
    association = (
        "<packagedElement xmi:type='uml:Association' xmi:id='as'>"
        "<memberEnd xmi:idref='end'/><memberEnd xmi:idref='other'/>"
        "<ownedEnd xmi:type='uml:Property' xmi:id='other' type='c' association='as'/>"
        "</packagedElement>"
    )
    result = xmi(
        cls("h", "Header", prop("a", "v", "u8"))
        + cls("c", "File", prop("b", "magic", "u8") + end)
        + association,
        "<BFSL:BFSLStruct base_Class='h'/><BFSL:BFSLField base_Property='a'/>"
        "<BFSL:BFSLFormat base_Class='c' endian='big'/><BFSL:BFSLField base_Property='b'/>"
        "<BFSL:BFSLField base_Property='end'/>",
    )
    assert result.diagnostics == []
    assert check_invariants(result.module) == []
    file_decl = result.module.declarations[1]
    assert isinstance(file_decl, FormatDecl)
    assert [m.name for m in file_decl.members if isinstance(m, Field)] == ["magic", "header"]
    header = file_decl.members[1]
    assert isinstance(header, Field) and isinstance(header.type, NamedType) and header.type.name == "Header"
    assert header.loc is not None and header.loc.element == "end"


def rule(rid: str, constrained: str, body: str) -> str:
    return (
        f"<ownedRule xmi:type='uml:Constraint' xmi:id='{rid}'><constrainedElement xmi:idref='{constrained}'/>"
        f"<specification xmi:type='uml:OpaqueExpression' xmi:id='{rid}_spec'>"
        f"<body>{body}</body></specification>"
        "</ownedRule>"
    )


def test_constraints_keep_owned_rule_order() -> None:
    # The stereotype applications are written in the opposite order to the ownedRule elements.
    rules = rule("r1", "c", "a == 1") + rule("r2", "c", "a == 2") + rule("r3", "c", "size_of(Self) == 1")
    result = xmi(
        cls("c", "S", prop("a", "a", "u8") + rules),
        "<BFSL:BFSLAssertion base_Constraint='r3'/>"
        "<BFSL:BFSLValidation base_Constraint='r2'/><BFSL:BFSLValidation base_Constraint='r1'/>"
        "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLField base_Property='a'/>",
    )
    assert result.diagnostics == []
    (struct,) = result.module.declarations
    assert isinstance(struct, StructDecl)
    assert [
        v.right.value for v in struct.validations if isinstance(v, Binary) and isinstance(v.right, IntLiteral)
    ] == [
        1,
        2,
    ]
    assert len(struct.assertions) == 1
    assert struct.validations[0].loc is not None and struct.validations[0].loc.element == "r1"


def test_constraint_owned_elsewhere_applies_to_constrained_element() -> None:
    result = xmi(
        cls("c", "S", prop("a", "a", "u8")) + cls("k", "Rules", rule("r1", "c", "a != 0")),
        "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLField base_Property='a'/>"
        "<BFSL:BFSLValidation base_Constraint='r1'/>",
    )
    (struct,) = result.module.declarations
    assert isinstance(struct, StructDecl) and len(struct.validations) == 1


def test_reports_two_stereotypes_on_one_element() -> None:
    result = xmi(cls("c", "S", ""), "<BFSL:BFSLStruct base_Class='c'/><BFSL:BFSLFormat base_Class='c'/>")
    assert codes(result) == ["uml.stereotype-conflict"]
    (decl,) = result.module.declarations
    assert isinstance(decl, StructDecl)
