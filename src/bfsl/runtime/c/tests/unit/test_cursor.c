#include "test_cursor.h"

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include <bfsl/cursor.h>
#include "mock/reader.h"
#include "unity.h"

#define SENTINEL 0x55u
#define FILL_BYTE 0xAA
#define MAX_WIDTH 8
#define HALF (UINT64_C(1) << 63)

typedef struct {
    bfsl_mock_reader mock;
    bfsl_cursor cursor;
} fixture;


static const uint8_t DATA[16] = {
    0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
    0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10
};

static const char* label(const char* name, uint64_t index) {
    static char buf[96];
    snprintf(buf, sizeof(buf), "%s [case %llu]", name, (unsigned long long)index);
    return buf;
}

static void fixture_open(fixture* fx, const uint8_t* data, uint64_t size) {
    bfsl_mock_reader_init(&fx->mock, data, size);
    bfsl_status st = bfsl_cursor_init(&fx->cursor, (bfsl_reader*)&fx->mock);
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT64(0, fx->cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(size, fx->cursor.total_len);
}

static void skip_ok(fixture* fx, uint64_t length) {
    bfsl_status st = bfsl_cursor_skip(&fx->cursor, length);
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
}

static void expect_skip_truncated(fixture* fx, uint64_t length) {
    uint64_t pos_before = fx->cursor.pos;
    bfsl_status st = bfsl_cursor_skip(&fx->cursor, length);
    TEST_ASSERT_EQUAL_INT(BFSL_ERR_TRUNCATED, st);
    TEST_ASSERT_EQUAL_UINT64(pos_before, fx->cursor.pos);
}

static void expect_read_bytes_truncated(fixture* fx, uint64_t length) {
    uint8_t dest[sizeof(DATA)];
    memset(dest, FILL_BYTE, sizeof(dest));
    uint64_t pos_before = fx->cursor.pos;
    uint64_t calls_before = fx->mock.read_calls;

    bfsl_status st = bfsl_cursor_read_bytes(&fx->cursor, dest, length);

    TEST_ASSERT_EQUAL_INT(BFSL_ERR_TRUNCATED, st);
    TEST_ASSERT_EQUAL_UINT64(pos_before, fx->cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(calls_before, fx->mock.read_calls);
    TEST_ASSERT_EACH_EQUAL_UINT8(FILL_BYTE, dest, sizeof(dest));
}

#define DEFINE_VALUE_TEST(test_name, read_fn, type, assert_eq, width, ...)                            \
    void test_name(void) {                                                                            \
        static const struct {                                                                         \
            uint8_t bytes[width];                                                                     \
            type expected;                                                                            \
        } cases[] = {__VA_ARGS__};                                                                    \
        for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {                               \
            fixture fx;                                                                               \
            fixture_open(&fx, cases[i].bytes, width);                                                 \
            type out = 0;                                                                             \
            bfsl_status st = read_fn(&fx.cursor, &out);                                               \
            TEST_ASSERT_EQUAL_INT_MESSAGE(BFSL_OK, st, label(#test_name, i));                         \
            assert_eq##_MESSAGE(cases[i].expected, out, label(#test_name, i));                        \
            TEST_ASSERT_EQUAL_UINT64_MESSAGE(width, fx.cursor.pos, label(#test_name, i));             \
            TEST_ASSERT_EQUAL_UINT64_MESSAGE(0, bfsl_cursor_remaining(&fx.cursor), label(#test_name, i)); \
        }                                                                                             \
    }

DEFINE_VALUE_TEST(test_read_u16_be_values, bfsl_cursor_read_u16_be, uint16_t, TEST_ASSERT_EQUAL_HEX16, 2,
    {{0x00, 0x00}, 0x0000},
    {{0x00, 0x01}, 0x0001},
    {{0x01, 0x02}, 0x0102},
    {{0x00, 0xFF}, 0x00FF},
    {{0xFF, 0x00}, 0xFF00},
    {{0x80, 0x00}, 0x8000},
    {{0xFF, 0xFF}, 0xFFFF})

DEFINE_VALUE_TEST(test_read_u16_le_values, bfsl_cursor_read_u16_le, uint16_t, TEST_ASSERT_EQUAL_HEX16, 2,
    {{0x00, 0x00}, 0x0000},
    {{0x01, 0x00}, 0x0001},
    {{0x02, 0x01}, 0x0102},
    {{0xFF, 0x00}, 0x00FF},
    {{0x00, 0xFF}, 0xFF00},
    {{0x00, 0x80}, 0x8000},
    {{0xFF, 0xFF}, 0xFFFF})

DEFINE_VALUE_TEST(test_read_u32_be_values, bfsl_cursor_read_u32_be, uint32_t, TEST_ASSERT_EQUAL_HEX32, 4,
    {{0x00, 0x00, 0x00, 0x00}, 0x00000000},
    {{0x00, 0x00, 0x00, 0x01}, 0x00000001},
    {{0x01, 0x02, 0x03, 0x04}, 0x01020304},
    {{0x00, 0x00, 0x00, 0xFF}, 0x000000FF},
    {{0xFF, 0x00, 0x00, 0x00}, 0xFF000000},
    {{0x00, 0x00, 0xFF, 0xFF}, 0x0000FFFF},
    {{0xFF, 0xFF, 0x00, 0x00}, 0xFFFF0000},
    {{0x80, 0x00, 0x00, 0x00}, 0x80000000},
    {{0xDE, 0xAD, 0xBE, 0xEF}, 0xDEADBEEF},
    {{0xFF, 0xFF, 0xFF, 0xFF}, 0xFFFFFFFF})

DEFINE_VALUE_TEST(test_read_u32_le_values, bfsl_cursor_read_u32_le, uint32_t, TEST_ASSERT_EQUAL_HEX32, 4,
    {{0x00, 0x00, 0x00, 0x00}, 0x00000000},
    {{0x01, 0x00, 0x00, 0x00}, 0x00000001},
    {{0x04, 0x03, 0x02, 0x01}, 0x01020304},
    {{0xFF, 0x00, 0x00, 0x00}, 0x000000FF},
    {{0x00, 0x00, 0x00, 0xFF}, 0xFF000000},
    {{0xFF, 0xFF, 0x00, 0x00}, 0x0000FFFF},
    {{0x00, 0x00, 0xFF, 0xFF}, 0xFFFF0000},
    {{0x00, 0x00, 0x00, 0x80}, 0x80000000},
    {{0xEF, 0xBE, 0xAD, 0xDE}, 0xDEADBEEF},
    {{0xFF, 0xFF, 0xFF, 0xFF}, 0xFFFFFFFF})

DEFINE_VALUE_TEST(test_read_u64_be_values, bfsl_cursor_read_u64_be, uint64_t, TEST_ASSERT_EQUAL_HEX64, 8,
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0x0000000000000000)},
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01}, UINT64_C(0x0000000000000001)},
    {{0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08}, UINT64_C(0x0102030405060708)},
    {{0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0x8000000000000000)},
    {{0x00, 0x00, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF}, UINT64_C(0x00000000FFFFFFFF)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0xFFFFFFFF00000000)},
    {{0xDE, 0xAD, 0xBE, 0xEF, 0xCA, 0xFE, 0xBA, 0xBE}, UINT64_C(0xDEADBEEFCAFEBABE)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, UINT64_MAX})

DEFINE_VALUE_TEST(test_read_u64_le_values, bfsl_cursor_read_u64_le, uint64_t, TEST_ASSERT_EQUAL_HEX64, 8,
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0x0000000000000000)},
    {{0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0x0000000000000001)},
    {{0x08, 0x07, 0x06, 0x05, 0x04, 0x03, 0x02, 0x01}, UINT64_C(0x0102030405060708)},
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x80}, UINT64_C(0x8000000000000000)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x00, 0x00}, UINT64_C(0x00000000FFFFFFFF)},
    {{0x00, 0x00, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF}, UINT64_C(0xFFFFFFFF00000000)},
    {{0xBE, 0xBA, 0xFE, 0xCA, 0xEF, 0xBE, 0xAD, 0xDE}, UINT64_C(0xDEADBEEFCAFEBABE)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, UINT64_MAX})

DEFINE_VALUE_TEST(test_read_i8_values, bfsl_cursor_read_i8, int8_t, TEST_ASSERT_EQUAL_INT8, 1,
    {{0x00}, 0},
    {{0x01}, 1},
    {{0x7F}, INT8_MAX},
    {{0x80}, INT8_MIN},
    {{0x81}, -127},
    {{0xFE}, -2},
    {{0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i16_be_values, bfsl_cursor_read_i16_be, int16_t, TEST_ASSERT_EQUAL_INT16, 2,
    {{0x00, 0x00}, 0},
    {{0x00, 0x01}, 1},
    {{0x00, 0x80}, 128},
    {{0x00, 0xFF}, 255},
    {{0x7F, 0xFF}, INT16_MAX},
    {{0x80, 0x00}, INT16_MIN},
    {{0x80, 0x01}, INT16_MIN + 1},
    {{0xFF, 0x00}, -256},
    {{0xFF, 0xFE}, -2},
    {{0xFF, 0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i16_le_values, bfsl_cursor_read_i16_le, int16_t, TEST_ASSERT_EQUAL_INT16, 2,
    {{0x00, 0x00}, 0},
    {{0x01, 0x00}, 1},
    {{0x80, 0x00}, 128},
    {{0xFF, 0x00}, 255},
    {{0xFF, 0x7F}, INT16_MAX},
    {{0x00, 0x80}, INT16_MIN},
    {{0x01, 0x80}, INT16_MIN + 1},
    {{0x00, 0xFF}, -256},
    {{0xFE, 0xFF}, -2},
    {{0xFF, 0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i32_be_values, bfsl_cursor_read_i32_be, int32_t, TEST_ASSERT_EQUAL_INT32, 4,
    {{0x00, 0x00, 0x00, 0x00}, 0},
    {{0x00, 0x00, 0x00, 0x01}, 1},
    {{0x00, 0x00, 0x00, 0xFF}, 255},
    {{0x00, 0x00, 0x80, 0x00}, 32768},
    {{0x00, 0x00, 0xFF, 0xFF}, 65535},
    {{0x7F, 0xFF, 0xFF, 0xFF}, INT32_MAX},
    {{0x80, 0x00, 0x00, 0x00}, INT32_MIN},
    {{0x80, 0x00, 0x00, 0x01}, INT32_MIN + 1},
    {{0xFF, 0xFF, 0x00, 0x00}, -65536},
    {{0xFF, 0xFF, 0xFF, 0x00}, -256},
    {{0xFF, 0xFF, 0xFF, 0xFE}, -2},
    {{0xFF, 0xFF, 0xFF, 0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i32_le_values, bfsl_cursor_read_i32_le, int32_t, TEST_ASSERT_EQUAL_INT32, 4,
    {{0x00, 0x00, 0x00, 0x00}, 0},
    {{0x01, 0x00, 0x00, 0x00}, 1},
    {{0xFF, 0x00, 0x00, 0x00}, 255},
    {{0x00, 0x80, 0x00, 0x00}, 32768},
    {{0xFF, 0xFF, 0x00, 0x00}, 65535},
    {{0xFF, 0xFF, 0xFF, 0x7F}, INT32_MAX},
    {{0x00, 0x00, 0x00, 0x80}, INT32_MIN},
    {{0x01, 0x00, 0x00, 0x80}, INT32_MIN + 1},
    {{0x00, 0x00, 0xFF, 0xFF}, -65536},
    {{0x00, 0xFF, 0xFF, 0xFF}, -256},
    {{0xFE, 0xFF, 0xFF, 0xFF}, -2},
    {{0xFF, 0xFF, 0xFF, 0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i64_be_values, bfsl_cursor_read_i64_be, int64_t, TEST_ASSERT_EQUAL_INT64, 8,
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, 0},
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01}, 1},
    {{0x00, 0x00, 0x00, 0x00, 0x80, 0x00, 0x00, 0x00}, INT64_C(2147483648)},
    {{0x00, 0x00, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF}, INT64_C(4294967295)},
    {{0x7F, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, INT64_MAX},
    {{0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, INT64_MIN},
    {{0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01}, INT64_MIN + 1},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0x80, 0x00, 0x00, 0x00}, INT64_C(-2147483648)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x00, 0x00}, INT64_C(-4294967296)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFE}, -2},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, -1})

DEFINE_VALUE_TEST(test_read_i64_le_values, bfsl_cursor_read_i64_le, int64_t, TEST_ASSERT_EQUAL_INT64, 8,
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, 0},
    {{0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00}, 1},
    {{0x00, 0x00, 0x00, 0x80, 0x00, 0x00, 0x00, 0x00}, INT64_C(2147483648)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0x00, 0x00, 0x00, 0x00}, INT64_C(4294967295)},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x7F}, INT64_MAX},
    {{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x80}, INT64_MIN},
    {{0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x80}, INT64_MIN + 1},
    {{0x00, 0x00, 0x00, 0x80, 0xFF, 0xFF, 0xFF, 0xFF}, INT64_C(-2147483648)},
    {{0x00, 0x00, 0x00, 0x00, 0xFF, 0xFF, 0xFF, 0xFF}, INT64_C(-4294967296)},
    {{0xFE, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, -2},
    {{0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF}, -1})

#define EXPECT_FRESH_READ(fn, type, assert_eq, expected)                \
    do {                                                                \
        fixture fx_;                                                    \
        fixture_open(&fx_, data, sizeof(data));                         \
        type out_ = 0;                                                  \
        TEST_ASSERT_EQUAL_INT(BFSL_OK, fn(&fx_.cursor, &out_));         \
        assert_eq((expected), out_);                                    \
    } while (0)

void test_read_endianness_is_opposite(void) {
    static const uint8_t data[8] = {0x80, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01};

    EXPECT_FRESH_READ(bfsl_cursor_read_u16_be, uint16_t, TEST_ASSERT_EQUAL_HEX16, 0x8000);
    EXPECT_FRESH_READ(bfsl_cursor_read_u16_le, uint16_t, TEST_ASSERT_EQUAL_HEX16, 0x0080);
    EXPECT_FRESH_READ(bfsl_cursor_read_u32_be, uint32_t, TEST_ASSERT_EQUAL_HEX32, 0x80000000);
    EXPECT_FRESH_READ(bfsl_cursor_read_u32_le, uint32_t, TEST_ASSERT_EQUAL_HEX32, 0x00000080);
    EXPECT_FRESH_READ(bfsl_cursor_read_u64_be, uint64_t, TEST_ASSERT_EQUAL_HEX64, UINT64_C(0x8000000000000001));
    EXPECT_FRESH_READ(bfsl_cursor_read_u64_le, uint64_t, TEST_ASSERT_EQUAL_HEX64, UINT64_C(0x0100000000000080));

    EXPECT_FRESH_READ(bfsl_cursor_read_i16_be, int16_t, TEST_ASSERT_EQUAL_INT16, INT16_MIN);
    EXPECT_FRESH_READ(bfsl_cursor_read_i16_le, int16_t, TEST_ASSERT_EQUAL_INT16, 128);
    EXPECT_FRESH_READ(bfsl_cursor_read_i32_be, int32_t, TEST_ASSERT_EQUAL_INT32, INT32_MIN);
    EXPECT_FRESH_READ(bfsl_cursor_read_i32_le, int32_t, TEST_ASSERT_EQUAL_INT32, 128);
    EXPECT_FRESH_READ(bfsl_cursor_read_i64_be, int64_t, TEST_ASSERT_EQUAL_INT64, INT64_MIN + 1);
    EXPECT_FRESH_READ(bfsl_cursor_read_i64_le, int64_t, TEST_ASSERT_EQUAL_INT64, INT64_C(0x0100000000000080));
}

typedef bfsl_status (*scalar_read_fn)(bfsl_cursor* cursor, uint64_t* out);

typedef struct {
    const char* name;
    size_t width;
    scalar_read_fn read;
    uint64_t pattern_value;
} scalar_reader;

#define DEFINE_ADAPTER(suffix, type)                                          \
    static bfsl_status adapt_##suffix(bfsl_cursor* cursor, uint64_t* out) {   \
        type value = (type)*out;                                              \
        bfsl_status st = bfsl_cursor_read_##suffix(cursor, &value);           \
        *out = (uint64_t)value;                                               \
        return st;                                                            \
    }

DEFINE_ADAPTER(u16_be, uint16_t)
DEFINE_ADAPTER(u16_le, uint16_t)
DEFINE_ADAPTER(i16_be, int16_t)
DEFINE_ADAPTER(i16_le, int16_t)
DEFINE_ADAPTER(u32_be, uint32_t)
DEFINE_ADAPTER(u32_le, uint32_t)
DEFINE_ADAPTER(i32_be, int32_t)
DEFINE_ADAPTER(i32_le, int32_t)
DEFINE_ADAPTER(u64_be, uint64_t)
DEFINE_ADAPTER(u64_le, uint64_t)
DEFINE_ADAPTER(i64_be, int64_t)
DEFINE_ADAPTER(i64_le, int64_t)

static const scalar_reader SCALAR_READERS[] = {
    {"u16_be", 2, adapt_u16_be, UINT64_C(0x0102)},
    {"u16_le", 2, adapt_u16_le, UINT64_C(0x0201)},
    {"i16_be", 2, adapt_i16_be, UINT64_C(0x0102)},
    {"i16_le", 2, adapt_i16_le, UINT64_C(0x0201)},
    {"u32_be", 4, adapt_u32_be, UINT64_C(0x01020304)},
    {"u32_le", 4, adapt_u32_le, UINT64_C(0x04030201)},
    {"i32_be", 4, adapt_i32_be, UINT64_C(0x01020304)},
    {"i32_le", 4, adapt_i32_le, UINT64_C(0x04030201)},
    {"u64_be", 8, adapt_u64_be, UINT64_C(0x0102030405060708)},
    {"u64_le", 8, adapt_u64_le, UINT64_C(0x0807060504030201)},
    {"i64_be", 8, adapt_i64_be, UINT64_C(0x0102030405060708)},
    {"i64_le", 8, adapt_i64_le, UINT64_C(0x0807060504030201)},
};

#define SCALAR_READER_COUNT (sizeof(SCALAR_READERS) / sizeof(SCALAR_READERS[0]))

#define FOR_EACH_SCALAR(sr) \
    for (const scalar_reader* sr = SCALAR_READERS; sr < SCALAR_READERS + SCALAR_READER_COUNT; sr++)

static void assert_scalar_fails(const scalar_reader* sr, fixture* fx, bfsl_status expected, uint64_t expected_pos, const char* msg) {
    uint64_t out = SENTINEL;
    bfsl_status st = sr->read(&fx->cursor, &out);

    TEST_ASSERT_EQUAL_INT_MESSAGE(expected, st, msg);
    TEST_ASSERT_EQUAL_UINT64_MESSAGE(SENTINEL, out, msg);
    TEST_ASSERT_EQUAL_UINT64_MESSAGE(expected_pos, fx->cursor.pos, msg);
}

static void assert_scalar_reads_pattern(const scalar_reader* sr, fixture* fx, uint64_t expected_pos) {
    uint64_t out = SENTINEL;
    bfsl_status st = sr->read(&fx->cursor, &out);

    TEST_ASSERT_EQUAL_INT_MESSAGE(BFSL_OK, st, sr->name);
    TEST_ASSERT_EQUAL_UINT64_MESSAGE(sr->pattern_value, out, sr->name);
    TEST_ASSERT_EQUAL_UINT64_MESSAGE(expected_pos, fx->cursor.pos, sr->name);
}

void test_read_scalar_truncated_input(void) {
    FOR_EACH_SCALAR(sr) {
        for (size_t available = 0; available < sr->width; available++) {
            const char* msg = label(sr->name, available);
            fixture fx;
            fixture_open(&fx, DATA, available);

            assert_scalar_fails(sr, &fx, BFSL_ERR_TRUNCATED, 0, msg);
            TEST_ASSERT_EQUAL_UINT64_MESSAGE(0, fx.mock.read_calls, msg);

            uint8_t tail[MAX_WIDTH] = {0};
            bfsl_status st = bfsl_cursor_read_bytes(&fx.cursor, tail, available);
            TEST_ASSERT_EQUAL_INT_MESSAGE(BFSL_OK, st, msg);
            if (available > 0) TEST_ASSERT_EQUAL_UINT8_ARRAY_MESSAGE(DATA, tail, available, msg);
            TEST_ASSERT_EQUAL_UINT64_MESSAGE(available, fx.cursor.pos, msg);
        }
    }
}

void test_read_scalar_truncated_after_advancing(void) {
    FOR_EACH_SCALAR(sr) {
        uint64_t start = sizeof(DATA) - (sr->width - 1);
        fixture fx;
        fixture_open(&fx, DATA, sizeof(DATA));
        skip_ok(&fx, start);

        assert_scalar_fails(sr, &fx, BFSL_ERR_TRUNCATED, start, sr->name);
        TEST_ASSERT_EQUAL_UINT64_MESSAGE(0, fx.mock.read_calls, sr->name);

        uint8_t tail[MAX_WIDTH] = {0};
        bfsl_status st = bfsl_cursor_read_bytes(&fx.cursor, tail, sr->width - 1);
        TEST_ASSERT_EQUAL_INT_MESSAGE(BFSL_OK, st, sr->name);
        TEST_ASSERT_EQUAL_UINT8_ARRAY_MESSAGE(DATA + start, tail, sr->width - 1, sr->name);
        TEST_ASSERT_EQUAL_UINT64_MESSAGE(sizeof(DATA), fx.cursor.pos, sr->name);
    }
}

void test_read_scalar_short_read_from_reader(void) {
    FOR_EACH_SCALAR(sr) {
        fixture fx;
        fixture_open(&fx, DATA, sizeof(DATA));
        fx.mock.max_bytes_per_read = sr->width - 1;

        assert_scalar_fails(sr, &fx, BFSL_ERR_TRUNCATED, 0, sr->name);
        TEST_ASSERT_EQUAL_UINT64_MESSAGE(1, fx.mock.read_calls, sr->name);

        fx.mock.max_bytes_per_read = 0;
        assert_scalar_reads_pattern(sr, &fx, sr->width);
    }
}

void test_read_bytes_truncated_input(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));

    expect_read_bytes_truncated(&fx, sizeof(DATA) + 1);
    expect_read_bytes_truncated(&fx, UINT64_MAX);

    uint8_t dest[sizeof(DATA)];
    bfsl_status st = bfsl_cursor_read_bytes(&fx.cursor, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT8_ARRAY(DATA, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);

    expect_read_bytes_truncated(&fx, 1);
}

void test_read_bytes_truncated_after_advancing(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));
    skip_ok(&fx, 10);

    expect_read_bytes_truncated(&fx, 7);
    expect_read_bytes_truncated(&fx, UINT64_MAX);

    uint8_t dest[6];
    bfsl_status st = bfsl_cursor_read_bytes(&fx.cursor, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT8_ARRAY(DATA + 10, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);

    fixture wrap;
    fixture_open(&wrap, DATA, sizeof(DATA));
    skip_ok(&wrap, 1);
    expect_read_bytes_truncated(&wrap, UINT64_MAX);
}

void test_read_bytes_short_read_from_reader(void) {
    uint8_t dest[8];
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));
    fx.mock.max_bytes_per_read = 3;

    bfsl_status st = bfsl_cursor_read_bytes(&fx.cursor, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_INT(BFSL_ERR_TRUNCATED, st);
    TEST_ASSERT_EQUAL_UINT64(0, fx.cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(1, fx.mock.read_calls);

    fx.mock.max_bytes_per_read = 0;
    st = bfsl_cursor_read_bytes(&fx.cursor, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT8_ARRAY(DATA, dest, sizeof(dest));
    TEST_ASSERT_EQUAL_UINT64(sizeof(dest), fx.cursor.pos);
}

void test_skip_to_exact_end(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));

    skip_ok(&fx, sizeof(DATA));
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, 0);
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);
}

void test_skip_one_past_end(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));

    expect_skip_truncated(&fx, sizeof(DATA) + 1);
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, 10);
    expect_skip_truncated(&fx, 7);
    TEST_ASSERT_EQUAL_UINT64(6, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, 6);
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);
    expect_skip_truncated(&fx, 1);
}

void test_skip_zero_at_boundaries(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));
    skip_ok(&fx, 0);
    TEST_ASSERT_EQUAL_UINT64(0, fx.cursor.pos);
    skip_ok(&fx, sizeof(DATA));
    skip_ok(&fx, 0);
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), fx.cursor.pos);

    fixture empty;
    fixture_open(&empty, DATA, 0);
    skip_ok(&empty, 0);
    TEST_ASSERT_EQUAL_UINT64(0, empty.cursor.pos);
    expect_skip_truncated(&empty, 1);
}

void test_skip_uint64_max_length(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));

    expect_skip_truncated(&fx, UINT64_MAX);

    skip_ok(&fx, 1);
    expect_skip_truncated(&fx, UINT64_MAX);

    skip_ok(&fx, sizeof(DATA) - 1);
    expect_skip_truncated(&fx, UINT64_MAX);

    fixture empty;
    fixture_open(&empty, DATA, 0);
    expect_skip_truncated(&empty, UINT64_MAX);
}

void test_skip_with_huge_total_len(void) {
    fixture fx;
    fixture_open(&fx, DATA, UINT64_MAX);
    TEST_ASSERT_EQUAL_UINT64(UINT64_MAX, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, UINT64_MAX - 1);
    TEST_ASSERT_EQUAL_UINT64(UINT64_MAX - 1, fx.cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(1, bfsl_cursor_remaining(&fx.cursor));

    expect_skip_truncated(&fx, 2);
    skip_ok(&fx, 1);
    TEST_ASSERT_EQUAL_UINT64(UINT64_MAX, fx.cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));

    expect_skip_truncated(&fx, 1);
    expect_skip_truncated(&fx, UINT64_MAX);
    skip_ok(&fx, 0);
    TEST_ASSERT_EQUAL_UINT64(0, fx.mock.read_calls);

    fixture halves;
    fixture_open(&halves, DATA, UINT64_MAX);
    skip_ok(&halves, HALF);
    TEST_ASSERT_EQUAL_UINT64(HALF, halves.cursor.pos);
    expect_skip_truncated(&halves, HALF);
    skip_ok(&halves, HALF - 1);
    TEST_ASSERT_EQUAL_UINT64(UINT64_MAX, halves.cursor.pos);
    TEST_ASSERT_EQUAL_UINT64(0, halves.mock.read_calls);
}

void test_remaining_at_boundaries(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA), bfsl_cursor_remaining(&fx.cursor));

    uint16_t u16 = 0;
    bfsl_status st = bfsl_cursor_read_u16_be(&fx.cursor, &u16);
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT64(sizeof(DATA) - 2, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, sizeof(DATA) - 3);
    TEST_ASSERT_EQUAL_UINT64(1, bfsl_cursor_remaining(&fx.cursor));

    uint8_t last = 0;
    st = bfsl_cursor_read_bytes(&fx.cursor, &last, 1);
    TEST_ASSERT_EQUAL_INT(BFSL_OK, st);
    TEST_ASSERT_EQUAL_UINT8(DATA[sizeof(DATA) - 1], last);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));

    fixture empty;
    fixture_open(&empty, DATA, 0);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&empty.cursor));

    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(NULL));
}

void test_remaining_with_huge_total_len(void) {
    fixture fx;
    fixture_open(&fx, DATA, UINT64_MAX);
    TEST_ASSERT_EQUAL_UINT64(UINT64_MAX, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, HALF);
    TEST_ASSERT_EQUAL_UINT64(HALF - 1, bfsl_cursor_remaining(&fx.cursor));

    skip_ok(&fx, HALF - 1);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));
    TEST_ASSERT_EQUAL_UINT64(0, fx.mock.read_calls);
}

void test_remaining_never_underflows(void) {
    fixture fx;
    fixture_open(&fx, DATA, sizeof(DATA));

    fx.cursor.pos = sizeof(DATA);
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));
    fx.cursor.pos = sizeof(DATA) + 1;
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));
    fx.cursor.pos = HALF;
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));
    fx.cursor.pos = UINT64_MAX;
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&fx.cursor));

    fixture huge;
    fixture_open(&huge, DATA, UINT64_MAX);
    huge.cursor.pos = UINT64_MAX;
    TEST_ASSERT_EQUAL_UINT64(0, bfsl_cursor_remaining(&huge.cursor));
}

void run_cursor_tests(void) {
    RUN_TEST(test_read_u16_be_values);
    RUN_TEST(test_read_u16_le_values);
    RUN_TEST(test_read_u32_be_values);
    RUN_TEST(test_read_u32_le_values);
    RUN_TEST(test_read_u64_be_values);
    RUN_TEST(test_read_u64_le_values);
    RUN_TEST(test_read_i8_values);
    RUN_TEST(test_read_i16_be_values);
    RUN_TEST(test_read_i16_le_values);
    RUN_TEST(test_read_i32_be_values);
    RUN_TEST(test_read_i32_le_values);
    RUN_TEST(test_read_i64_be_values);
    RUN_TEST(test_read_i64_le_values);
    RUN_TEST(test_read_endianness_is_opposite);

    RUN_TEST(test_read_scalar_truncated_input);
    RUN_TEST(test_read_scalar_truncated_after_advancing);
    RUN_TEST(test_read_scalar_short_read_from_reader);
    RUN_TEST(test_read_bytes_truncated_input);
    RUN_TEST(test_read_bytes_truncated_after_advancing);
    RUN_TEST(test_read_bytes_short_read_from_reader);

    RUN_TEST(test_skip_to_exact_end);
    RUN_TEST(test_skip_one_past_end);
    RUN_TEST(test_skip_zero_at_boundaries);
    RUN_TEST(test_skip_uint64_max_length);
    RUN_TEST(test_skip_with_huge_total_len);

    RUN_TEST(test_remaining_at_boundaries);
    RUN_TEST(test_remaining_with_huge_total_len);
    RUN_TEST(test_remaining_never_underflows);
}