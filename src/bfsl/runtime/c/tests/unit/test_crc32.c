#include <bfsl/crc32.h>

#include "mock/reader.h"
#include "unity.h"

#include <stddef.h>
#include <stdint.h>

typedef struct {
    bfsl_mock_reader mock;
} crc32_fixture;

static bfsl_reader* fixture_reader(crc32_fixture* fx) {
    return (bfsl_reader*)&fx->mock;
}

static void fixture_open(crc32_fixture* fx, const uint8_t* data, uint64_t size) {
    bfsl_mock_reader_init(&fx->mock, data, size);
}

void test_crc32_known_vectors(void) {
    static const char quick_brown_fox[] = "The quick brown fox jumps over the lazy dog";
    static const struct {
        const char* data;
        size_t length;
        uint32_t expected;
    } cases[] = {
        {"", 0, UINT32_C(0x00000000)},
        {"123456789", 9, UINT32_C(0xCBF43926)},
        {quick_brown_fox, sizeof(quick_brown_fox) - 1, UINT32_C(0x414FA339)}
    };

    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        uint32_t state = bfsl_crc32_init();
        state = bfsl_crc32_update(state, cases[i].data, cases[i].length);

        TEST_ASSERT_EQUAL_HEX32_MESSAGE(
            cases[i].expected,
            bfsl_crc32_finalize(state),
            "CRC-32 reference vector"
        );
    }
}

void test_crc32_incremental_updates(void) {
    static const uint8_t data[] = "123456789";
    const size_t length = sizeof(data) - 1;

    uint32_t whole = bfsl_crc32_finalize(bfsl_crc32_update(bfsl_crc32_init(), data, length));

    uint32_t split_state = bfsl_crc32_init();
    split_state = bfsl_crc32_update(split_state, data, 2);
    split_state = bfsl_crc32_update(split_state, NULL, 0);
    split_state = bfsl_crc32_update(split_state, data + 2, 3);
    split_state = bfsl_crc32_update(split_state, data + 5, 4);
    uint32_t split = bfsl_crc32_finalize(split_state);

    uint32_t byte_state = bfsl_crc32_init();
    for (size_t i = 0; i < length; i++) {
        byte_state = bfsl_crc32_update(byte_state, data + i, 1);
    }
    uint32_t byte_by_byte = bfsl_crc32_finalize(byte_state);

    TEST_ASSERT_EQUAL_HEX32(UINT32_C(0xCBF43926), whole);
    TEST_ASSERT_EQUAL_HEX32(whole, split);
    TEST_ASSERT_EQUAL_HEX32(whole, byte_by_byte);
}

void test_crc32_incremental_updates_from_single_byte_reads(void) {
    static const uint8_t data[] = "123456789";
    const size_t length = sizeof(data) - 1;
    crc32_fixture fx;
    fixture_open(&fx, data, length);

    uint32_t state = bfsl_crc32_init();
    for (uint64_t offset = 0; offset < length; offset++) {
        uint8_t byte = 0;
        size_t bytes_read = 0;

        TEST_ASSERT_EQUAL_INT(BFSL_OK, bfsl_reader_read(fixture_reader(&fx), offset, &byte, 1, &bytes_read));
        TEST_ASSERT_EQUAL_UINT(1, bytes_read);
        state = bfsl_crc32_update(state, &byte, bytes_read);
    }

    TEST_ASSERT_EQUAL_HEX32(UINT32_C(0xCBF43926), bfsl_crc32_finalize(state));
    TEST_ASSERT_EQUAL_UINT64(length, fx.mock.read_calls);
}

void test_crc32_reader_range(void) {
    static const uint8_t data[] = "xx123456789yy";
    crc32_fixture fx;
    fixture_open(&fx, data, sizeof(data) - 1);

    uint32_t crc = 0;
    bfsl_status status = bfsl_crc32_reader_range(fixture_reader(&fx), 2, 9, &crc);

    TEST_ASSERT_EQUAL_INT(BFSL_OK, status);
    TEST_ASSERT_EQUAL_HEX32(UINT32_C(0xCBF43926), crc);
    TEST_ASSERT_EQUAL_UINT64(1, fx.mock.read_calls);
}

void test_crc32_reader_range_short_read(void) {
    static const uint8_t data[] = "123456789";
    crc32_fixture fx;
    fixture_open(&fx, data, sizeof(data) - 1);
    fx.mock.max_bytes_per_read = 3;

    uint32_t crc = 0;
    bfsl_status status = bfsl_crc32_reader_range(fixture_reader(&fx), 0, sizeof(data) - 1, &crc);

    TEST_ASSERT_EQUAL_INT(BFSL_ERR_TRUNCATED, status);
    TEST_ASSERT_EQUAL_UINT64(1, fx.mock.read_calls);
}

void test_crc32_reader_range_empty(void) {
    crc32_fixture fx;
    fixture_open(&fx, NULL, 0);

    uint32_t crc = UINT32_MAX;
    bfsl_status status = bfsl_crc32_reader_range(fixture_reader(&fx), 0, 0, &crc);

    TEST_ASSERT_EQUAL_INT(BFSL_OK, status);
    TEST_ASSERT_EQUAL_HEX32(UINT32_C(0x00000000), crc);
    TEST_ASSERT_EQUAL_UINT64(0, fx.mock.read_calls);
}

void test_crc32_reader_range_out_of_bounds(void) {
    static const uint8_t data[] = "123456789";
    crc32_fixture fx;
    fixture_open(&fx, data, sizeof(data) - 1);

    uint32_t crc = 0;
    bfsl_status status = bfsl_crc32_reader_range(fixture_reader(&fx), 8, 2, &crc);

    TEST_ASSERT_EQUAL_INT(BFSL_EOF, status);
    TEST_ASSERT_EQUAL_UINT64(1, fx.mock.read_calls);

    status = bfsl_crc32_reader_range(fixture_reader(&fx), sizeof(data), 1, &crc);

    TEST_ASSERT_EQUAL_INT(BFSL_EOF, status);
    TEST_ASSERT_EQUAL_UINT64(2, fx.mock.read_calls);
}

void test_crc32_reader_range_invalid_arguments(void) {
    uint32_t crc = 0;

    TEST_ASSERT_EQUAL_INT(BFSL_ERR_INVALID_ARGUMENT, bfsl_crc32_reader_range(NULL, 0, 1, &crc));

    static const uint8_t data[] = "data";
    crc32_fixture fx;
    fixture_open(&fx, data, sizeof(data) - 1);

    TEST_ASSERT_EQUAL_INT(BFSL_ERR_INVALID_ARGUMENT, bfsl_crc32_reader_range(fixture_reader(&fx), 0, 1, NULL));
}

void run_crc32_tests(void) {
    RUN_TEST(test_crc32_known_vectors);
    RUN_TEST(test_crc32_incremental_updates);
    RUN_TEST(test_crc32_incremental_updates_from_single_byte_reads);
    RUN_TEST(test_crc32_reader_range);
    RUN_TEST(test_crc32_reader_range_short_read);
    RUN_TEST(test_crc32_reader_range_empty);
    RUN_TEST(test_crc32_reader_range_out_of_bounds);
    RUN_TEST(test_crc32_reader_range_invalid_arguments);
}
