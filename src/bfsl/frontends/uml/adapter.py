"""XMI to IR adapter: translate a UML model that uses the BFSL profile into the common IR.

The input is a MagicDraw project (``.mdzip``) or a plain XMI document. The model is read as
XML; only elements with a BFSL stereotype are translated. The mapping from stereotypes and
tagged values to IR nodes is described in ``uml/README.md``:

- ``«BFSLFormat»``/``«BFSLStruct»`` classes become :class:`FormatDecl`/:class:`StructDecl`; their
  attributes, in order, become fields (``«BFSLField»``, ``«BFSLChecksum»``) and padding
  (``«BFSLPadding»``), and their ``«BFSLValidation»``/``«BFSLAssertion»`` constraints become
  ``validations``/``assertions``.
- ``«BFSLUnion»`` classes become :class:`UnionDecl`; each attribute is one alternative.
- ``«BFSLBitfield»`` classes become :class:`BitfieldDecl` with ``«BFSLBitfieldMember»`` members.
- ``«BFSLEnum»`` enumerations become :class:`EnumDecl`; literal values come from ``«BFSLEnumValue»``.
- ``«BFSLConst»`` attributes become top-level :class:`ConstDecl` nodes.

Declarations are emitted in document order. Every node gets a :class:`SourceLocation` whose
``element`` is the ``xmi:id`` of the UML element it came from. Problems in the model are
reported as diagnostics (codes ``uml.*``); the caller runs ``check_invariants`` on the result.
"""

from __future__ import annotations

import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from bfsl.diagnostics import Diagnostic
from bfsl.frontends.uml.expressions import ExpressionError, parse_expression
from bfsl.ir import (
    ArrayType,
    BitfieldDecl,
    BitfieldMember,
    BitOrder,
    BytesType,
    Checksum,
    ConstDecl,
    Decl,
    Endian,
    EnumDecl,
    EnumMember,
    Expr,
    Field,
    FormatDecl,
    IntKind,
    IntType,
    Module,
    NamedType,
    Node,
    Padding,
    Ref,
    Repeat,
    RepeatKind,
    SourceLocation,
    StructDecl,
    Switch,
    SwitchCase,
    TypeRef,
    UnionAlternative,
    UnionDecl,
    walk,
)

MDZIP_MODEL_ENTRY = "com.nomagic.magicdraw.uml_model.model"

_DECLARATION_STEREOTYPES = ("BFSLFormat", "BFSLStruct", "BFSLUnion", "BFSLBitfield", "BFSLEnum", "BFSLConst")
_MEMBER_STEREOTYPES = ("BFSLField", "BFSLChecksum", "BFSLPadding")
_INT_KINDS = {kind.value: kind for kind in IntKind}


@dataclass
class UmlResult:
    """The translated module and the problems found while translating it."""

    module: Module
    diagnostics: list[Diagnostic] = field(default_factory=list)


def load_uml(path: str | Path) -> UmlResult:
    """Read a ``.mdzip`` project or an XMI file and translate it to IR."""
    path = Path(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            data = archive.read(MDZIP_MODEL_ENTRY)
    else:
        data = path.read_bytes()
    return translate_xmi(data, file=str(path))


def translate_xmi(data: str | bytes, file: str | None = None) -> UmlResult:
    """Translate an XMI document to IR."""
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError as error:
        diagnostic = Diagnostic.error(f"not a valid XMI document: {error}", SourceLocation(file), "uml.xml")
        return UmlResult(Module(loc=SourceLocation(file)), [diagnostic])
    return _Translator(root, file).translate()


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _namespace(tag: str) -> str:
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


class _Translator:
    def __init__(self, root: ElementTree.Element, file: str | None) -> None:
        self.root = root
        self.file = file
        self.xmi = _namespace(root.tag)
        self.diagnostics: list[Diagnostic] = []
        self.by_id: dict[str, ElementTree.Element] = {}
        self.parent: dict[ElementTree.Element, ElementTree.Element] = {}
        # xmi:id of a model element -> (stereotype name, stereotype application element)
        self.stereotypes: dict[str, tuple[str, ElementTree.Element]] = {}
        self._index()

    # --- reading the XMI -------------------------------------------------------------------

    def attr(self, element: ElementTree.Element, name: str) -> str | None:
        return element.get(f"{{{self.xmi}}}{name}")

    def _index(self) -> None:
        for parent in self.root.iter():
            for child in parent:
                self.parent[child] = parent
        for element in self.root.iter():
            element_id = self.attr(element, "id")
            if element_id is not None:
                self.by_id[element_id] = element
        for application in self.root:
            if not _namespace(application.tag).endswith("/BFSL.xmi"):
                continue
            stereotype = _local(application.tag)
            base = next((value for key, value in application.attrib.items() if key.startswith("base_")), None)
            if base is None:
                continue
            if base in self.stereotypes and self.stereotypes[base][0] != stereotype:
                self.error(
                    self.by_id.get(base),
                    f"element has both «{self.stereotypes[base][0]}» and «{stereotype}»",
                    "uml.stereotype-conflict",
                )
                continue
            self.stereotypes[base] = (stereotype, application)

    def stereotype_of(self, element: ElementTree.Element) -> str | None:
        element_id = self.attr(element, "id")
        entry = self.stereotypes.get(element_id) if element_id is not None else None
        return entry[0] if entry else None

    def tag(self, element: ElementTree.Element, name: str) -> str | None:
        """A single-valued tagged value of the element's BFSL stereotype."""
        values = self.tags(element, name)
        return values[0] if values else None

    def tags(self, element: ElementTree.Element, name: str) -> list[str]:
        """All values of a tagged value (MagicDraw writes single values as attributes and
        multiple values as child elements)."""
        element_id = self.attr(element, "id")
        entry = self.stereotypes.get(element_id) if element_id is not None else None
        if entry is None:
            return []
        application = entry[1]
        if name in application.attrib:
            return [application.attrib[name]]
        return [child.text or "" for child in application if _local(child.tag) == name]

    def tag_refs(self, element: ElementTree.Element, name: str) -> list[ElementTree.Element]:
        """The elements referenced by a reference-typed tagged value."""
        element_id = self.attr(element, "id")
        entry = self.stereotypes.get(element_id) if element_id is not None else None
        if entry is None:
            return []
        application = entry[1]
        ids = application.get(name, "").split()
        ids += [
            ref for child in application if _local(child.tag) == name if (ref := self.attr(child, "idref"))
        ]
        found = []
        for ref_id in ids:
            target = self.by_id.get(ref_id)
            if target is None:
                self.error(
                    element, f"tag '{name}' refers to a missing element {ref_id}", "uml.missing-reference"
                )
            else:
                found.append(target)
        return found

    def children(self, element: ElementTree.Element, tag: str) -> Iterator[ElementTree.Element]:
        return (child for child in element if child.tag == tag)

    def name(self, element: ElementTree.Element | None) -> str:
        return element.get("name", "") if element is not None else ""

    def type_name(self, prop: ElementTree.Element) -> str | None:
        """The name of a property's UML type, whether local (``type`` attribute) or in a
        used module (``<type href>`` with MagicDraw's ``referenceExtension``)."""
        type_id = prop.get("type")
        if type_id is not None:
            target = self.by_id.get(type_id)
            return self.name(target) if target is not None else None
        type_element = next(self.children(prop, "type"), None)
        if type_element is None:
            return None
        href = type_element.get("href", "")
        target = self.by_id.get(href.rsplit("#", 1)[-1])
        if target is not None:
            return self.name(target)
        for extension in type_element.iter():
            if _local(extension.tag) == "referenceExtension" and extension.get("referentPath"):
                return extension.get("referentPath", "").rsplit("::", 1)[-1]
        return None

    # --- diagnostics and locations ---------------------------------------------------------

    def location(self, element: ElementTree.Element | None) -> SourceLocation:
        element_id = self.attr(element, "id") if element is not None else None
        return SourceLocation(self.file, element=element_id)

    def error(self, element: ElementTree.Element | None, message: str, code: str) -> None:
        name = self.name(element)
        prefix = f"'{name}': " if name else ""
        self.diagnostics.append(Diagnostic.error(prefix + message, self.location(element), code))

    def located[N: Node](self, node: N, element: ElementTree.Element | None) -> N:
        loc = self.location(element)
        for child in walk(node):
            if child.loc is None:
                child.loc = loc
        return node

    def expression(self, element: ElementTree.Element, tag: str, text: str | None = None) -> Expr | None:
        """Parse the expression in a tagged value; ``None`` (and a diagnostic) if it is invalid."""
        if text is None:
            text = self.tag(element, tag)
        if text is None:
            return None
        try:
            return parse_expression(text)
        except ExpressionError as error:
            self.error(element, f"tag '{tag}': {error}", "uml.expression")
            return None

    def required(self, element: ElementTree.Element, tag: str) -> str | None:
        value = self.tag(element, tag)
        if value is None or not value.strip():
            stereotype = self.stereotype_of(element)
            self.error(element, f"«{stereotype}» needs a value for tag '{tag}'", "uml.missing-tag")
            return None
        return value

    def enum_tag[E: (Endian, IntKind, BitOrder, RepeatKind)](
        self, element: ElementTree.Element, tag: str, kind: type[E], required: bool = False
    ) -> E | None:
        value = self.required(element, tag) if required else self.tag(element, tag)
        if value is None:
            return None
        try:
            return kind(value)
        except ValueError:
            self.error(element, f"tag '{tag}' has an unknown value {value!r}", "uml.tag-value")
            return None

    # --- translation -----------------------------------------------------------------------

    def translate(self) -> UmlResult:
        declarations: list[Decl] = []
        for element in self.root.iter():
            stereotype = self.stereotype_of(element)
            if stereotype not in _DECLARATION_STEREOTYPES:
                continue
            decl = self.declaration(element, stereotype)
            if decl is not None:
                declarations.append(self.located(decl, element))
        module = Module(declarations=declarations, loc=SourceLocation(self.file))
        return UmlResult(module, self.diagnostics)

    def declaration(self, element: ElementTree.Element, stereotype: str) -> Decl | None:
        name = self.name(element)
        match stereotype:
            case "BFSLFormat" | "BFSLStruct":
                cls = FormatDecl if stereotype == "BFSLFormat" else StructDecl
                validations, assertions = self.constraints(element)
                return cls(
                    name=name,
                    endian=self.enum_tag(element, "endian", Endian),
                    members=self.members(element),
                    validations=validations,
                    assertions=assertions,
                )
            case "BFSLUnion":
                alternatives = []
                for prop in self.children(element, "ownedAttribute"):
                    alt_type = self.base_type(prop)
                    if alt_type is not None:
                        alternative = UnionAlternative(name=self.name(prop), type=alt_type)
                        alternatives.append(self.located(alternative, prop))
                return UnionDecl(name=name, alternatives=alternatives)
            case "BFSLBitfield":
                storage = self.enum_tag(element, "storage", IntKind, required=True)
                bit_order = self.enum_tag(element, "bitOrder", BitOrder, required=True)
                members = [
                    member
                    for prop in self.children(element, "ownedAttribute")
                    if (member := self.bit_member(prop))
                ]
                if storage is None or bit_order is None:
                    return None
                return BitfieldDecl(name=name, storage=storage, bit_order=bit_order, members=members)
            case "BFSLEnum":
                underlying = self.enum_tag(element, "underlying", IntKind, required=True)
                is_open = (self.tag(element, "open") or "false").strip().lower() == "true"
                members = [
                    m for lit in self.children(element, "ownedLiteral") if (m := self.enum_member(lit))
                ]
                if underlying is None:
                    return None
                return EnumDecl(name=name, underlying=underlying, open=is_open, members=members)
            case "BFSLConst":
                const_type = self.base_type(element)
                value = self.expression(element, "value", self.required(element, "value"))
                if const_type is None or value is None:
                    return None
                return ConstDecl(name=name, type=const_type, value=value)
        return None

    def base_type(self, prop: ElementTree.Element) -> TypeRef | None:
        """The IR type of a property, from its UML type (``bytes`` needs the ``length`` tag)."""
        type_name = self.type_name(prop)
        if not type_name:
            self.error(prop, "attribute has no type", "uml.missing-type")
            return None
        if type_name in _INT_KINDS:
            return IntType(kind=_INT_KINDS[type_name])
        if type_name == "bytes":
            length = self.expression(prop, "length", self.required(prop, "length"))
            return BytesType(length=length) if length is not None else None
        return NamedType(name=type_name)

    def members(self, element: ElementTree.Element) -> list[Field | Padding]:
        members: list[Field | Padding] = []
        for prop in self.children(element, "ownedAttribute"):
            stereotype = self.stereotype_of(prop)
            if stereotype == "BFSLConst":
                continue  # translated as a top-level constant
            if stereotype not in _MEMBER_STEREOTYPES:
                self.error(
                    prop,
                    "attribute needs «BFSLField», «BFSLChecksum» or «BFSLPadding»",
                    "uml.missing-stereotype",
                )
                continue
            member = self.padding(prop) if stereotype == "BFSLPadding" else self.field(prop, stereotype)
            if member is not None:
                members.append(self.located(member, prop))
        return members

    def padding(self, prop: ElementTree.Element) -> Padding | None:
        size = self.expression(prop, "size", self.required(prop, "size"))
        return Padding(size=size) if size is not None else None

    def field(self, prop: ElementTree.Element, stereotype: str) -> Field | None:
        field_type = self.base_type(prop)
        if field_type is None:
            return None
        if self.tag(prop, "length") is not None and not isinstance(field_type, BytesType):
            self.error(prop, "tag 'length' is only for fields of type bytes", "uml.unused-tag")
        result = Field(
            name=self.name(prop),
            type=field_type,
            endian=self.enum_tag(prop, "endian", Endian),
            condition=self.expression(prop, "condition"),
        )
        if stereotype == "BFSLChecksum":
            algorithm = self.required(prop, "algorithm")
            covers = [Ref(name=self.name(target)) for target in self.tag_refs(prop, "covers")]
            if algorithm is not None:
                result.checksum = Checksum(algorithm=algorithm, covers=covers)
            return result
        result.size = self.expression(prop, "size")
        result.expect = self.expression(prop, "expect")
        result.where = self.expression(prop, "where")
        count = self.tag(prop, "count")
        repeat_kind = self.enum_tag(prop, "repeatKind", RepeatKind)
        if count is not None or repeat_kind is not None:
            count_expr = self.expression(prop, "count", count) if count is not None else None
            result.type = ArrayType(element=field_type, count=count_expr)
        if repeat_kind is not None:
            condition = self.expression(prop, "repeatCondition", self.required(prop, "repeatCondition"))
            if condition is not None:
                result.repeat = Repeat(kind=repeat_kind, condition=condition)
        result.switch = self.switch(prop)
        return result

    def switch(self, prop: ElementTree.Element) -> Switch | None:
        cases_text = self.tags(prop, "switchCases")
        default = self.tag(prop, "switchDefault")
        if self.tag(prop, "switchOn") is None:
            if cases_text or default is not None:
                self.error(prop, "switch cases need the tag 'switchOn'", "uml.missing-tag")
            return None
        discriminant = self.expression(prop, "switchOn")
        cases = []
        for text in cases_text:
            value_text, arrow, alternative = text.rpartition("=>")
            if not arrow or not alternative.strip():
                self.error(
                    prop, f"switch case {text!r} must look like '<value> => <alternative>'", "uml.switch-case"
                )
                continue
            value = self.expression(prop, "switchCases", value_text)
            if value is not None:
                cases.append(SwitchCase(value=value, alternative=Ref(name=alternative.strip())))
        if discriminant is None:
            return None
        return Switch(
            discriminant=discriminant,
            cases=cases,
            default=Ref(name=default.strip()) if default is not None else None,
        )

    def bit_member(self, prop: ElementTree.Element) -> BitfieldMember | None:
        if self.stereotype_of(prop) != "BFSLBitfieldMember":
            self.error(prop, "a bitfield attribute needs «BFSLBitfieldMember»", "uml.missing-stereotype")
            return None
        width = self.expression(prop, "width", self.required(prop, "width"))
        if width is None:
            return None
        member = BitfieldMember(
            name=self.name(prop),
            width=width,
            expect=self.expression(prop, "expect"),
            where=self.expression(prop, "where"),
        )
        return self.located(member, prop)

    def enum_member(self, literal: ElementTree.Element) -> EnumMember | None:
        if self.stereotype_of(literal) != "BFSLEnumValue":
            self.error(
                literal, "an enum literal needs «BFSLEnumValue» with a value", "uml.missing-stereotype"
            )
            return None
        value = self.expression(literal, "value", self.required(literal, "value"))
        if value is None:
            return None
        return self.located(EnumMember(name=self.name(literal), value=value), literal)

    def constraints(self, element: ElementTree.Element) -> tuple[list[Expr], list[Expr]]:
        """``«BFSLValidation»`` and ``«BFSLAssertion»`` constraints owned by or constraining ``element``."""
        validations: list[Expr] = []
        assertions: list[Expr] = []
        for constraint_id, (stereotype, _) in self.stereotypes.items():
            if stereotype not in ("BFSLValidation", "BFSLAssertion"):
                continue
            constraint = self.by_id.get(constraint_id)
            if constraint is None or self.constrained(constraint) is not element:
                continue
            body = next(
                (b.text for spec in self.children(constraint, "specification") for b in spec.iter("body")),
                None,
            )
            if not body or not body.strip():
                self.error(constraint, "constraint has no body expression", "uml.missing-tag")
                continue
            expr = self.expression(constraint, "specification", body)
            if expr is not None:
                target = validations if stereotype == "BFSLValidation" else assertions
                target.append(self.located(expr, constraint))
        return validations, assertions

    def constrained(self, constraint: ElementTree.Element) -> ElementTree.Element | None:
        """The element a constraint applies to: its ``constrainedElement``, else its owner."""
        for ref in self.children(constraint, "constrainedElement"):
            ref_id = self.attr(ref, "idref")
            if ref_id is not None and ref_id in self.by_id:
                return self.by_id[ref_id]
        return self.parent.get(constraint)
