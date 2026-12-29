"""Code completion"""

import re
from collections.abc import Iterable
from typing import Any

from lsprotocol.types import CompletionItem, CompletionItemKind
from textx import TextXSyntaxError

from bfsl import ir
from bfsl.analysis.functions import FUNCTIONS, Param
from bfsl.analysis.resolve import CHECKSUM_ALGORITHMS
from bfsl.editor.outline import declared_name, symbol_kind
from bfsl.frontends.text import translate_text
from bfsl.frontends.text.language import metamodel

_WORD_BEFORE_CURSOR = re.compile(r"\$?\w*\Z")
_COMMENT_OR_STRING = re.compile(r'//.*|"[^"]*"')
_DECLARATION = re.compile(r"\b(const|enum|bitfield|struct|union|format)\s+\w+")
_FIELD = re.compile(r"[{};]\s*(\w+)\s*:\s*(\w+)")  # name and type

# The text before a cursor where only some names fit.
_AFTER_USING = re.compile(r"\busing\s+\Z")
_IN_COVERS = re.compile(r"\bcovers\s*=\s*\[[^\]]*\Z")
_AFTER_ARROW = re.compile(r"=>\s*\Z")
_AFTER_DOT = re.compile(r"(\$?\w+(?:\.\w+)*)\.\Z")
_CASE_VALUE = re.compile(r"\bswitch\s+(\$?\w+(?:\.\w+)*)\s*\{(?:[^{};]*;)*\s*\Z")
_ARGUMENT = re.compile(r"\b(\w+)\s*\(\s*\Z")


def word_before(text: str, offset: int) -> str:
    """The part of a word, with its ``$``, that is already written before ``offset``."""
    match = _WORD_BEFORE_CURSOR.search(text[:offset])
    return match.group() if match else ""


def complete(text: str, valid_text: str, offset: int) -> list[CompletionItem]:
    """What can be written at ``offset``. Declarations are taken from ``valid_text``, which has no errors."""
    before = text[: offset - len(word_before(text, offset))]  # without the word that is being typed
    skipped = list(_COMMENT_OR_STRING.finditer(before))
    if skipped and skipped[-1].end() == len(before) and skipped[-1].group().startswith("//"):
        return []  # in a comment

    rules = _expected_rules(before)
    words = dict.fromkeys(getattr(rule, "to_match", "") for rule in rules)
    items = [CompletionItem(word, kind=CompletionItemKind.Keyword) for word in words if word.isidentifier()]
    if any(rule.rule_name == "ID" for rule in rules):
        items += _Names(_COMMENT_OR_STRING.sub(" ", before), valid_text).find(words)
    return items


def _expected_rules(before: str) -> list[Any]:
    """What the parser expects after ``before``."""
    try:
        # no rule accepts `@`, so the parser stops there and reports what it expected instead
        metamodel().model_from_str(before + "@")
    except TextXSyntaxError as error:
        cursor = (before.count("\n") + 1, len(before.split("\n")[-1]) + 1)
        if (error.line, error.col) == cursor:  # otherwise there is an error above the cursor
            return error.expected_rules or []
    return []


class _Names:
    """The names that fit after ``before``, the text up to the cursor without comments and strings."""

    def __init__(self, before: str, valid_text: str) -> None:
        self.before = before
        self.declarations = {decl.name: decl for decl in translate_text(valid_text).module.declarations}

        # The declaration around the cursor is unfinished, so its fields are read from the text.
        self.fields: dict[str, str] = {}  # name -> type, for the fields before the cursor
        self.current_type = ""  # of the field that is being written
        started = list(_DECLARATION.finditer(before))
        if started and started[-1][1] in ("struct", "format"):
            body = before[started[-1].start() :]
            self.fields = dict(_FIELD.findall(body[: body.rfind(";") + 1]))
            self.current_type = next((type for _, type in reversed(_FIELD.findall(body))), "")

    def find(self, expected: Iterable[str]) -> list[CompletionItem]:
        if _AFTER_USING.search(self.before):
            return [CompletionItem(name, kind=CompletionItemKind.Value) for name in CHECKSUM_ALGORITHMS]
        if _IN_COVERS.search(self.before):
            return self.field_items()
        if _AFTER_ARROW.search(self.before):
            return _members(self.declarations.get(self.current_type))
        if match := _AFTER_DOT.search(self.before):
            return self.members_after_dot(match[1])
        if "bytes" in expected:
            return self.types()
        if "Self" in expected:  # only an expression can start with it
            return self.expression()
        return []  # a new name

    def types(self) -> list[CompletionItem]:
        return _items(
            d for d in self.declarations.values() if not isinstance(d, (ir.ConstDecl, ir.FormatDecl))
        )

    def expression(self) -> list[CompletionItem]:
        if (match := _ARGUMENT.search(self.before)) and match[1] in FUNCTIONS:
            parameter = FUNCTIONS[match[1]].params[0]
            if parameter is Param.TYPE:
                return self.types()
            if parameter in (Param.FIELD, Param.SEQUENCE):
                return self.field_items()

        if match := _CASE_VALUE.search(self.before):  # a constant, so not a field
            discriminant = self.type_of(match[1])
            names = _members(discriminant) if isinstance(discriminant, ir.EnumDecl) else []
        else:
            names = self.field_items()
        return [
            *names,
            *_items(d for d in self.declarations.values() if isinstance(d, (ir.ConstDecl, ir.EnumDecl))),
            *(CompletionItem(name, kind=CompletionItemKind.Function) for name in FUNCTIONS),
            *(CompletionItem(value.value, kind=CompletionItemKind.Variable) for value in ir.BuiltinValue),
        ]

    def field_items(self) -> list[CompletionItem]:
        return [CompletionItem(name, kind=CompletionItemKind.Field) for name in self.fields]

    def members_after_dot(self, path: str) -> list[CompletionItem]:
        enum = self.declarations.get(path)
        if path not in self.fields and isinstance(enum, ir.EnumDecl):
            return _members(enum)
        decl = self.type_of(path)
        return _members(decl) if isinstance(decl, (ir.StructDecl, ir.BitfieldDecl)) else []

    def type_of(self, path: str) -> ir.Decl | None:
        """The declared type of ``field``, ``$last`` or ``field.member``."""
        first, *members = path.split(".")
        name = self.current_type if first == "$last" else self.fields.get(first, "")
        for member in members:
            decl = self.declarations.get(name)
            nodes = {declared_name(node): node for node in ir.children(decl)} if decl else {}
            name = getattr(getattr(nodes.get(member), "type", None), "name", "")
        return self.declarations.get(name)


def _members(decl: ir.Decl | None) -> list[CompletionItem]:
    return _items(ir.children(decl)) if decl else []


def _items(nodes: Iterable[ir.Node]) -> list[CompletionItem]:
    """An item for each node that declares a name, with the same icon as in the outline."""
    return [
        CompletionItem(name, kind=CompletionItemKind[symbol_kind(node).name])
        for node in nodes
        if (name := declared_name(node)) is not None
    ]
