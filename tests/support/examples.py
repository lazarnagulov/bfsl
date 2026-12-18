"""Specifications from the README and docs/language-design.md, as the frontends should translate them.

Each function builds a fresh, located module, so tests can modify it freely.
"""

from bfsl.ir import Module
from support.build import (
    array,
    ascii_,
    bit,
    bitfield,
    bytes_,
    call,
    const,
    dot,
    enum,
    field,
    format_,
    hex_,
    last,
    module,
    op,
    remaining,
    self_,
    struct,
    switch,
    union,
    until,
    using,
    value,
    while_,
)


def png() -> Module:
    """README, "Representative example"."""
    return module(
        enum("ColorType", "u8", {"GRAYSCALE": 0, "RGB": 2, "PALETTE": 3, "GRAYSCALE_ALPHA": 4, "RGBA": 6}),
        struct(
            "ImageHeader",
            field("width", "u32", where=op(value(), ">", 0)),
            field("height", "u32", where=op(value(), ">", 0)),
            field("bit_depth", "u8"),
            field("color_type", "ColorType"),
            field("compression", "u8", expect=0),
            field("filter", "u8", expect=0),
            field("interlace", "u8", where=op(value(), "<=", 1)),
            asserts=[op(call("size_of", self_()), "==", 13)],
        ),
        struct("RawChunk", field("content", bytes_(remaining()))),
        union("ChunkData", header="ImageHeader", other="RawChunk"),
        struct(
            "Chunk",
            field("length", "u32", where=op(value(), "<=", 0x7FFFFFFF)),
            field("chunk_type", bytes_(4)),
            field(
                "data",
                "ChunkData",
                size="length",
                switch=switch("chunk_type", [(ascii_("IHDR"), "header")], default="other"),
            ),
            field("crc", "u32", checksum=using("crc32", "chunk_type", "data")),
        ),
        format_(
            "PngFile",
            field("signature", bytes_(8), expect=hex_("89 50 4E 47 0D 0A 1A 0A")),
            field("chunks", array("Chunk"), repeat=while_(op(remaining(), ">", 0))),
            endian="big",
        ),
        file="png.bfsl",
    )


def data_packet() -> Module:
    """Language design, section 2."""
    return module(
        const("MAX_PAYLOAD_SIZE", "u16", 4096),
        const("PROTOCOL_VERSION", "u8", 1),
        enum("MessageKind", "u8", {"DATA": 1, "ACK": 2, "SYN": 3}),
        bitfield(
            "PacketFlags",
            "u8",
            bit("sequence_present", 1),
            bit("extended_mode", 1),
            bit("reserved", 6, expect=0),
        ),
        struct(
            "CommonHeader",
            field("version", "u8", expect="PROTOCOL_VERSION"),
            field("kind", "MessageKind"),
            field("reserved", "u8", where=op(value(), "==", 0)),
            asserts=[op(call("size_of", self_()), "==", 3)],
        ),
        format_(
            "DataPacket",
            field("magic", bytes_(2), expect=hex_("BF 01")),
            field("header", "CommonHeader"),
            field("flags", "PacketFlags"),
            field(
                "payload_length",
                "u16",
                where=op(op(value(), ">", 0), "&&", op(value(), "<=", "MAX_PAYLOAD_SIZE")),
            ),
            field("sequence_number", "u32", if_=op(dot("flags", "sequence_present"), "!=", 0)),
            field("payload", bytes_("payload_length")),
            field(
                "checksum",
                "u32",
                checksum=using("crc32", "header", "flags", "payload_length", "sequence_number", "payload"),
            ),
            endian="big",
            asserts=[op(call("offset_of", "payload_length"), "==", 6)],
            validate=[op(op(dot("flags", "extended_mode"), "==", 0), "||", op("payload_length", ">=", 4))],
        ),
        file="data_packet.bfsl",
    )


def messages() -> Module:
    """Language design, sections 3.5, 4.6 and 4.7: enum switch labels, `size`, `until` with `$last`."""
    return module(
        enum("PayloadKind", "u8", {"TEXT": 1, "BINARY": 2}, open=True),
        struct("TextPayload", field("encoding", "u8"), field("content", bytes_(remaining()))),
        struct("BinaryPayload", field("content", bytes_(remaining()))),
        struct("UnknownPayload", field("content", bytes_(remaining()))),
        union("Payload", text="TextPayload", binary="BinaryPayload", unknown="UnknownPayload"),
        format_(
            "Message",
            field("kind", "PayloadKind"),
            field("length", "u16"),
            field(
                "payload",
                "Payload",
                size="length",
                switch=switch("kind", [("TEXT", "text"), ("BINARY", "binary")], default="unknown"),
            ),
            field("crc", "u32"),
            endian="big",
        ),
        enum("OptionKind", "u8", {"END": 0, "NOP": 1}, open=True),
        struct("Option", field("kind", "OptionKind"), field("length", "u8"), field("data", bytes_("length"))),
        format_(
            "OptionList",
            field(
                "options",
                array("Option"),
                repeat=until(op(dot(last(), "kind"), "==", dot("OptionKind", "END"))),
            ),
        ),
        format_("CString", field("name", array("u8"), repeat=until(op(last(), "==", 0)))),
        file="messages.bfsl",
    )
