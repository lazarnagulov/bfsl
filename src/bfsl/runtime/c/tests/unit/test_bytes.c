#include <bfsl/bytes.h>

#include "unity.h"

#include <stddef.h>
#include <stdint.h>

static bfsl_vec byte_vec(const uint8_t* data, size_t count) {
    return (bfsl_vec){.items = (void*)data, .count = count, .elem_size = sizeof(uint8_t)};
}

void test_bytes_equals_matching_contents(void) {
    static const uint8_t data[] = {0x89, 0x50, 0x4E, 0x47};
    static const uint8_t expected[] = {0x89, 0x50, 0x4E, 0x47};
    bfsl_vec vec = byte_vec(data, sizeof(data));

    TEST_ASSERT_TRUE(bfsl_bytes_equals(&vec, expected, sizeof(expected)));
}

void test_bytes_equals_different_contents(void) {
    static const uint8_t data[] = {1, 2, 3, 4};
    static const uint8_t first_differs[] = {9, 2, 3, 4};
    static const uint8_t last_differs[] = {1, 2, 3, 9};
    bfsl_vec vec = byte_vec(data, sizeof(data));

    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, first_differs, sizeof(first_differs)));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, last_differs, sizeof(last_differs)));
}

void test_bytes_equals_compares_past_zero_bytes(void) {
    static const uint8_t data[] = {1, 0, 2};
    static const uint8_t same[] = {1, 0, 2};
    static const uint8_t different[] = {1, 0, 3};
    bfsl_vec vec = byte_vec(data, sizeof(data));

    TEST_ASSERT_TRUE(bfsl_bytes_equals(&vec, same, sizeof(same)));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, different, sizeof(different)));
}

void test_bytes_equals_different_lengths(void) {
    static const uint8_t data[] = {1, 2, 3};
    static const uint8_t longer[] = {1, 2, 3, 4};
    bfsl_vec vec = byte_vec(data, sizeof(data));

    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, longer, sizeof(longer)));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, data, 2));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, NULL, 0));
}

void test_bytes_equals_empty(void) {
    static const uint8_t expected[] = {1};
    bfsl_vec vec = byte_vec(NULL, 0);

    TEST_ASSERT_TRUE(bfsl_bytes_equals(&vec, NULL, 0));
    TEST_ASSERT_TRUE(bfsl_bytes_equals(&vec, expected, 0));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, expected, sizeof(expected)));
}

void test_bytes_equals_null_vector(void) {
    static const uint8_t expected[] = {1};

    TEST_ASSERT_TRUE(bfsl_bytes_equals(NULL, NULL, 0));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(NULL, expected, sizeof(expected)));
}

void test_bytes_equals_null_storage(void) {
    static const uint8_t data[] = {1};
    bfsl_vec without_items = byte_vec(NULL, sizeof(data));
    bfsl_vec vec = byte_vec(data, sizeof(data));

    TEST_ASSERT_FALSE(bfsl_bytes_equals(&without_items, data, sizeof(data)));
    TEST_ASSERT_FALSE(bfsl_bytes_equals(&vec, NULL, sizeof(data)));
}

void run_bytes_tests(void) {
    RUN_TEST(test_bytes_equals_matching_contents);
    RUN_TEST(test_bytes_equals_different_contents);
    RUN_TEST(test_bytes_equals_compares_past_zero_bytes);
    RUN_TEST(test_bytes_equals_different_lengths);
    RUN_TEST(test_bytes_equals_empty);
    RUN_TEST(test_bytes_equals_null_vector);
    RUN_TEST(test_bytes_equals_null_storage);
}