import zipfile
from pathlib import Path

from bfsl.frontends.uml.adapter import MDZIP_MODEL_ENTRY, UmlResult, load_uml, translate_xmi
from bfsl.ir import (
    ArrayType,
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
    assert fmt.loc is not None and fmt.loc.element == "c"
    assert sig.loc is not None and sig.loc.element == "a"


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
