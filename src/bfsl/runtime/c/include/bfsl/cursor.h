#ifndef BFSL_CURSOR_H
#define BFSL_CURSOR_H

#include <bfsl/reader.h>
#include <stdint.h>

typedef struct {
    bfsl_reader* reader;
    uint64_t pos;
    uint64_t total_len;
} bfsl_cursor;

bfsl_status bfsl_cursor_init(bfsl_cursor* cursor, bfsl_reader* reader);

bfsl_status bfsl_cursor_read_u8(bfsl_cursor* cursor, uint8_t *out);
bfsl_status bfsl_cursor_read_i8(bfsl_cursor* cursor, int8_t *out);

bfsl_status bfsl_cursor_read_u16_be(bfsl_cursor* cursor, uint16_t *out);
bfsl_status bfsl_cursor_read_u16_le(bfsl_cursor* cursor, uint16_t *out);
bfsl_status bfsl_cursor_read_u32_be(bfsl_cursor* cursor, uint32_t *out);
bfsl_status bfsl_cursor_read_u32_le(bfsl_cursor* cursor, uint32_t *out);
bfsl_status bfsl_cursor_read_u64_be(bfsl_cursor* cursor, uint64_t *out);
bfsl_status bfsl_cursor_read_u64_le(bfsl_cursor* cursor, uint64_t *out);

bfsl_status bfsl_cursor_read_i16_be(bfsl_cursor* cursor, int16_t *out);
bfsl_status bfsl_cursor_read_i16_le(bfsl_cursor* cursor, int16_t *out);
bfsl_status bfsl_cursor_read_i32_be(bfsl_cursor* cursor, int32_t *out);
bfsl_status bfsl_cursor_read_i32_le(bfsl_cursor* cursor, int32_t *out);
bfsl_status bfsl_cursor_read_i64_be(bfsl_cursor* cursor, int64_t *out);
bfsl_status bfsl_cursor_read_i64_le(bfsl_cursor* cursor, int64_t *out);

bfsl_status bfsl_cursor_read_bytes(bfsl_cursor* cursor, void* destination, uint64_t length); 
bfsl_status bfsl_cursor_skip(bfsl_cursor* cursor, uint64_t length);

uint64_t bfsl_cursor_remaining(bfsl_cursor* cursor);

#endif // BFSL_CURSOR_H
