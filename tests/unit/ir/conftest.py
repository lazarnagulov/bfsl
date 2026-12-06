"""IR builders shared by the IR tests."""

from collections.abc import Callable
from typing import cast

import pytest

from bfsl.ir import (
    ArrayType,
    Binary,
    BinaryOp,
    Builtin,
    BuiltinValue,
    BytesType,
    Call,
    Checksum,
    Endian,
    EnumDecl,
    EnumMember,
    Field,
    FormatDecl,
    IntKind,
    IntLiteral,
    IntType,
    Module,
    Name,
    NamedType,
    Node,
    Ref,
    Repeat,
    RepeatKind,
    SelfRef,
    SourceLocation,
    StringLiteral,
    StructDecl,
    Switch,
    SwitchCase,
    UnionAlternative,
    UnionDecl,
    walk,
)
from bfsl.ir.nodes import Padding


def located(root: Node, file: str = "test.bfsl") -> Node:
    """Give every node without a location a distinct one, in walk order."""
    for line, node in enumerate(walk(root), start=1):
        if node.loc is None:
            node.loc = SourceLocation(file, line, 1)
    return root


def png_module() -> Module:
    """The PNG example from the README, as the text frontend should translate it."""

    def u(kind: IntKind) -> IntType:
        return IntType(kind=kind)

    def value_cmp(op: BinaryOp, n: int) -> Binary:
        return Binary(op=op, left=Builtin(value=BuiltinValue.VALUE), right=IntLiteral(value=n))

    color_type = EnumDecl(
        name="ColorType",
        underlying=IntKind.U8,
        members=[
            EnumMember(name=name, value=IntLiteral(value=v))
            for name, v in [("GRAYSCALE", 0), ("RGB", 2), ("PALETTE", 3), ("GRAYSCALE_ALPHA", 4), ("RGBA", 6)]
        ],
    )
    image_header = StructDecl(
        name="ImageHeader",
        members=[
            Field(name="width", type=u(IntKind.U32), where=value_cmp(BinaryOp.GT, 0)),
            Field(name="height", type=u(IntKind.U32), where=value_cmp(BinaryOp.GT, 0)),
            Field(name="bit_depth", type=u(IntKind.U8)),
            Field(name="color_type", type=NamedType(name="ColorType")),
            Field(name="compression", type=u(IntKind.U8), expect=IntLiteral(value=0)),
            Field(name="filter", type=u(IntKind.U8), expect=IntLiteral(value=0)),
            Field(name="interlace", type=u(IntKind.U8), where=value_cmp(BinaryOp.LE, 1)),
        ],
        assertions=[
            Binary(
                op=BinaryOp.EQ,
                left=Call(function="size_of", args=[SelfRef()]),
                right=IntLiteral(value=13),
            )
        ],
    )
    raw_chunk = StructDecl(
        name="RawChunk",
        members=[Field(name="content", type=BytesType(length=Builtin(value=BuiltinValue.REMAINING)))],
    )
    chunk_data = UnionDecl(
        name="ChunkData",
        alternatives=[
            UnionAlternative(name="header", type=NamedType(name="ImageHeader")),
            UnionAlternative(name="other", type=NamedType(name="RawChunk")),
        ],
    )
    chunk = StructDecl(
        name="Chunk",
        members=[
            Field(name="length", type=u(IntKind.U32), where=value_cmp(BinaryOp.LE, 0x7FFFFFFF)),
            Field(name="chunk_type", type=BytesType(length=IntLiteral(value=4))),
            Field(
                name="data",
                type=NamedType(name="ChunkData"),
                size=Name(name="length"),
                switch=Switch(
                    discriminant=Name(name="chunk_type"),
                    cases=[
                        SwitchCase(
                            value=Call(function="ascii", args=[StringLiteral(value="IHDR")]),
                            alternative=Ref(name="header"),
                        )
                    ],
                    default=Ref(name="other"),
                ),
            ),
            Field(
                name="crc",
                type=u(IntKind.U32),
                checksum=Checksum(algorithm="crc32", covers=[Ref(name="chunk_type"), Ref(name="data")]),
            ),
        ],
    )
    png_file = FormatDecl(
        name="PngFile",
        endian=Endian.BIG,
        members=[
            Field(
                name="signature",
                type=BytesType(length=IntLiteral(value=8)),
                expect=Call(function="hex", args=[StringLiteral(value="89 50 4E 47 0D 0A 1A 0A")]),
            ),
            Field(
                name="chunks",
                type=ArrayType(element=NamedType(name="Chunk")),
                repeat=Repeat(
                    kind=RepeatKind.WHILE,
                    condition=Binary(
                        op=BinaryOp.GT, left=Builtin(value=BuiltinValue.REMAINING), right=IntLiteral(value=0)
                    ),
                ),
            ),
        ],
    )
    return Module(declarations=[color_type, image_header, raw_chunk, chunk_data, chunk, png_file])


@pytest.fixture
def png() -> Module:
    return cast(Module, located(png_module(), "png.bfsl"))


@pytest.fixture(name="png_module")
def png_module_fixture() -> Callable[[], Module]:
    """Build a fresh, unlocated PNG module on each call."""
    return png_module


@pytest.fixture(name="located")
def located_fixture() -> Callable[..., Node]:
    return located


@pytest.fixture
def build() -> Callable[..., Module]:
    """Wrap fields in a located ``struct S`` inside a module."""

    def _build(*members: Field | Padding) -> Module:
        return cast(Module, located(Module(declarations=[StructDecl(name="S", members=list(members))])))

    return _build
