#include <stdint.h>

#include <bfsl/bitfield.h>
#include "unity.h"

static void assert_extract(
    uint64_t raw,
    uint8_t storage_bits,
    uint8_t bit_offset,
    uint8_t width,
    bfsl_bit_order bit_order,
    uint64_t expected
) {
    uint64_t out = 0;

    TEST_ASSERT_TRUE(bfsl_extract_bits(raw, storage_bits, bit_offset, width, bit_order, &out));
    TEST_ASSERT_EQUAL_HEX64(expected, out);
}

static void assert_extract_invalid(
    uint64_t raw,
    uint8_t storage_bits,
    uint8_t bit_offset,
    uint8_t width,
    bfsl_bit_order bit_order
) {
    const uint64_t sentinel = UINT64_C(0xA5A5A5A5A5A5A5A5);
    uint64_t out = sentinel;

    TEST_ASSERT_FALSE(bfsl_extract_bits(raw, storage_bits, bit_offset, width, bit_order, &out));
    TEST_ASSERT_EQUAL_HEX64(sentinel, out);
}

void test_extract_bits_u16_orders(void) {
    const uint64_t raw = UINT64_C(0xB6D2);

    assert_extract(raw, 16, 0, 4, BFSL_BIT_ORDER_MSB, 0xB);
    assert_extract(raw, 16, 4, 4, BFSL_BIT_ORDER_MSB, 0x6);
    assert_extract(raw, 16, 8, 4, BFSL_BIT_ORDER_MSB, 0xD);
    assert_extract(raw, 16, 12, 4, BFSL_BIT_ORDER_MSB, 0x2);

    assert_extract(raw, 16, 0, 4, BFSL_BIT_ORDER_LSB, 0x2);
    assert_extract(raw, 16, 4, 4, BFSL_BIT_ORDER_LSB, 0xD);
    assert_extract(raw, 16, 8, 4, BFSL_BIT_ORDER_LSB, 0x6);
    assert_extract(raw, 16, 12, 4, BFSL_BIT_ORDER_LSB, 0xB);
}

void test_extract_bits_u32_orders(void) {
    const uint64_t raw = UINT64_C(0xD3A5C76E);

    assert_extract(raw, 32, 4, 8, BFSL_BIT_ORDER_MSB, 0x3A);
    assert_extract(raw, 32, 8, 12, BFSL_BIT_ORDER_MSB, 0xA5C);

    assert_extract(raw, 32, 4, 8, BFSL_BIT_ORDER_LSB, 0x76);
    assert_extract(raw, 32, 8, 12, BFSL_BIT_ORDER_LSB, 0x5C7);
}

void test_extract_bits_width_boundaries(void) {
    const uint64_t one_bit_raw = UINT64_MAX;

    assert_extract(one_bit_raw, 1, 0, 1, BFSL_BIT_ORDER_LSB, 1);
    assert_extract(one_bit_raw, 1, 0, 1, BFSL_BIT_ORDER_MSB, 1);

    const uint64_t u16 = UINT64_C(0xFFFF000000001234);
    assert_extract(u16, 16, 0, 16, BFSL_BIT_ORDER_LSB, 0x1234);
    assert_extract(u16, 16, 0, 16, BFSL_BIT_ORDER_MSB, 0x1234);

    const uint64_t u32 = UINT64_C(0xFFFFFFFF89ABCDEF);
    assert_extract(u32, 32, 0, 32, BFSL_BIT_ORDER_LSB, UINT64_C(0x89ABCDEF));
    assert_extract(u32, 32, 0, 32, BFSL_BIT_ORDER_MSB, UINT64_C(0x89ABCDEF));

    const uint64_t u64 = UINT64_C(0xFEDCBA9876543210);
    assert_extract(u64, 64, 0, 64, BFSL_BIT_ORDER_LSB, u64);
    assert_extract(u64, 64, 0, 64, BFSL_BIT_ORDER_MSB, u64);

    assert_extract(UINT64_C(0x8001), 16, 0, 1, BFSL_BIT_ORDER_LSB, 1);
    assert_extract(UINT64_C(0x8001), 16, 15, 1, BFSL_BIT_ORDER_LSB, 1);
    assert_extract(UINT64_C(0x8001), 16, 0, 1, BFSL_BIT_ORDER_MSB, 1);
    assert_extract(UINT64_C(0x8001), 16, 15, 1, BFSL_BIT_ORDER_MSB, 1);
}

void test_extract_bits_invalid_arguments(void) {
    TEST_ASSERT_FALSE(bfsl_extract_bits(0, 16, 0, 1, BFSL_BIT_ORDER_LSB, NULL));
}

void test_extract_bits_invalid_ranges(void) {
    assert_extract_invalid(0, 16, 0, 0, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 0, 0, 1, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 65, 0, 1, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 16, 0, 17, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 64, 0, 65, BFSL_BIT_ORDER_LSB);

    assert_extract_invalid(0, 16, 15, 2, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 16, 15, 2, BFSL_BIT_ORDER_MSB);
    assert_extract_invalid(0, 16, 16, 1, BFSL_BIT_ORDER_LSB);
    assert_extract_invalid(0, 16, 16, 1, BFSL_BIT_ORDER_MSB);
}

void test_sign_extend_values(void) {
    static const struct {
        uint64_t value;
        uint8_t width;
        int64_t expected;
    } cases[] = {
        {0x0,  4,  0},
        {0x7,  4,  7},
        {0x8,  4, -8},
        {0x9,  4, -7},
        {0xF,  4, -1},
        {0x1F, 4, -1},
        {0x0,  1,  0},
        {0x1,  1, -1},
        {0x7F, 8,  127},
        {0x80, 8, -128},
        {0xFF, 8, -1},
        {0x7FF, 12, 2047},
        {0x800, 12, -2048},
        {0xFFF, 12, -1}
    };

    for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
        TEST_ASSERT_EQUAL_INT64(
            cases[i].expected,
            bfsl_sign_extend(cases[i].value, cases[i].width)
        );
    }
}

void test_sign_extend_width_63_and_64(void) {
    TEST_ASSERT_EQUAL_INT64(INT64_C(4611686018427387903), bfsl_sign_extend(UINT64_C(0x3FFFFFFFFFFFFFFF), 63));
    TEST_ASSERT_EQUAL_INT64(-INT64_C(4611686018427387904), bfsl_sign_extend(UINT64_C(0x4000000000000000), 63));
    TEST_ASSERT_EQUAL_INT64(-1, bfsl_sign_extend(UINT64_MAX, 63));

    TEST_ASSERT_EQUAL_INT64(INT64_MAX, bfsl_sign_extend(UINT64_C(0x7FFFFFFFFFFFFFFF), 64));
    TEST_ASSERT_EQUAL_INT64(INT64_MIN, bfsl_sign_extend(UINT64_C(0x8000000000000000), 64));
    TEST_ASSERT_EQUAL_INT64(-1, bfsl_sign_extend(UINT64_MAX, 64));
}

void run_bitfield_tests(void) {
    RUN_TEST(test_extract_bits_u16_orders);
    RUN_TEST(test_extract_bits_u32_orders);
    RUN_TEST(test_extract_bits_width_boundaries);
    RUN_TEST(test_extract_bits_invalid_arguments);
    RUN_TEST(test_extract_bits_invalid_ranges);
    RUN_TEST(test_sign_extend_values);
    RUN_TEST(test_sign_extend_width_63_and_64);
}
