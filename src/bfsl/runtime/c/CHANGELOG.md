# Changelog

All notable changes to the BFSL C Runtime are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.2.0] - 2027-01-02

### Added

- `bfsl_crc32_reader_ranges()` in `<bfsl/crc32.h>`: one CRC-32 over several half-open `[start, end)` reader ranges, processed in array order. Overlapping bytes are counted each time, empty ranges are not read, and a reversed range is rejected with `BFSL_ERR_INVALID_ARGUMENT`.
- `bfsl_bytes_equals()` in `<bfsl/bytes.h>`: compares the contents of a byte vector with an expected byte sequence.

## [0.1.0] - 2026-12-13

### Added

- Readers over a file, a memory buffer, or a slice of another reader, with partial reads reported through `BFSL_EOF` and `bytes_read`.
- Cursor for bounds-checked decoding of 8-, 16-, 32- and 64-bit signed and unsigned integers (big- and little-endian), raw blocks, and skipping.
- Bit field extraction with LSB or MSB offset convention, and sign extension of 1–63 bit fields.
- CRC-32 with an incremental API and a checksum over a single reader range.
- Growable array with optional per-element cleanup, diagnostic record, and `bfsl_status_string()`.
- Umbrella header `<bfsl/runtime.h>` and the `bfsl::runtime` CMake target (C17).