#include <bfsl/cursor.h>

#define MAX_SCALAR_WIDTH 8

typedef enum {
    BFSL_ENDIAN_BIG,
    BFSL_ENDIAN_LITTLE
} bfsl_endian;

bfsl_status bfsl_cursor_read_bytes(bfsl_cursor* cursor, void* dest, uint64_t length) {
    if (!cursor || !cursor->reader || (!dest && length > 0)) return BFSL_ERR_INVALID_ARGUMENT;
    if (length == 0) return BFSL_OK;
    if (length > cursor->total_len - cursor->pos)
        return BFSL_ERR_TRUNCATED;

    size_t wanted = (size_t)length;
    if((uint64_t)wanted != length)
        return BFSL_ERR_TOO_LARGE;

    size_t bytes_read = 0;
    bfsl_status status = bfsl_reader_read(cursor->reader, cursor->pos, dest, wanted, &bytes_read);
    if (status != BFSL_OK)
        return status;
    if (bytes_read != wanted)
        return BFSL_ERR_TRUNCATED;

    cursor->pos += length;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_init(bfsl_cursor* cursor, bfsl_reader* reader) {
    if (!cursor || !reader) return BFSL_ERR_INVALID_ARGUMENT;
    cursor->pos = 0;
    cursor->reader = reader;
    cursor->total_len = 0;
    return bfsl_reader_size(reader, &cursor->total_len);
}

static uint64_t bfsl_cursor__assemble_scalar(const uint8_t* buf, size_t width, bfsl_endian order) {
    uint64_t value = 0;
    for (size_t i = 0; i < width; i++) {
        size_t index = (order == BFSL_ENDIAN_BIG) ? i : width - 1 - i;
        value = (value << 8) | buf[index];
    }
    return value;
}

static bfsl_status bfsl_cursor__read_scalar(bfsl_cursor* cursor, size_t width, bfsl_endian order, uint64_t* value) {
    uint8_t buf[MAX_SCALAR_WIDTH];
    bfsl_status st = bfsl_cursor_read_bytes(cursor, buf, width);
    if (st != BFSL_OK) return st;

    *value = bfsl_cursor__assemble_scalar(buf, width, order);
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u8(bfsl_cursor* cursor, uint8_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint8_t buf = 0;
    bfsl_status st = bfsl_cursor_read_bytes(cursor, &buf, 1);
    if (st != BFSL_OK) return st;

    *out = buf;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i8(bfsl_cursor* cursor, int8_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint8_t buf = 0;
    bfsl_status st = bfsl_cursor_read_u8(cursor, &buf);
    if (st != BFSL_OK) return st;

    *out = (int8_t)buf;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u16_be(bfsl_cursor* cursor, uint16_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = (uint16_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u16_le(bfsl_cursor* cursor, uint16_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = (uint16_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u32_be(bfsl_cursor* cursor, uint32_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = (uint32_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u32_le(bfsl_cursor* cursor, uint32_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = (uint32_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u64_be(bfsl_cursor* cursor, uint64_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_u64_le(bfsl_cursor* cursor, uint64_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i16_be(bfsl_cursor* cursor, int16_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = (int16_t)(uint16_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i16_le(bfsl_cursor* cursor, int16_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = (int16_t)(uint16_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i32_be(bfsl_cursor* cursor, int32_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = (int32_t)(uint32_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i32_le(bfsl_cursor* cursor, int32_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = (int32_t)(uint32_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i64_be(bfsl_cursor* cursor, int64_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_BIG, &value);
    if (st != BFSL_OK) return st;

    *out = (int64_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_read_i64_le(bfsl_cursor* cursor, int64_t* out) {
    if (!out) return BFSL_ERR_INVALID_ARGUMENT;
    uint64_t value = 0;
    bfsl_status st = bfsl_cursor__read_scalar(cursor, sizeof(*out), BFSL_ENDIAN_LITTLE, &value);
    if (st != BFSL_OK) return st;

    *out = (int64_t)value;
    return BFSL_OK;
}

bfsl_status bfsl_cursor_skip(bfsl_cursor* cursor, uint64_t length) {
    if (!cursor) return BFSL_ERR_INVALID_ARGUMENT;
    if (length > cursor->total_len - cursor->pos) return BFSL_ERR_TRUNCATED;

    cursor->pos += length;
    return BFSL_OK;
}

uint64_t bfsl_cursor_remaining(bfsl_cursor* cursor) {
    if (!cursor || cursor->pos > cursor->total_len) return 0;
    return cursor->total_len - cursor->pos;
}

bfsl_status bfsl_cursor_peek(const bfsl_cursor* cursor, void* dest, uint64_t length) {
    if (!cursor || !cursor->reader || (!dest && length > 0)) return BFSL_ERR_INVALID_ARGUMENT;
    if (length == 0) return BFSL_OK;
    if (length > cursor->total_len - cursor->pos)
        return BFSL_ERR_TRUNCATED;

    size_t wanted = (size_t)length;
    if ((uint64_t)wanted != length)
        return BFSL_ERR_TOO_LARGE;

    size_t bytes_read = 0;
    bfsl_status status = bfsl_reader_read(cursor->reader, cursor->pos, dest, wanted, &bytes_read);
    if (status != BFSL_OK)
        return status;
    if (bytes_read != wanted)
        return BFSL_ERR_TRUNCATED;

    return BFSL_OK;
}