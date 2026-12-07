#include "unity.h"

#include "unit/test_reader.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();

    RUN_TEST(test_open_nonexistent_file);
    RUN_TEST(test_open_file);
    RUN_TEST(test_reader_size);
    RUN_TEST(test_open_memory);
    RUN_TEST(test_reader_read_memory);
    RUN_TEST(test_open_slice_valid);
    RUN_TEST(test_open_slice_out_of_bounds);
    RUN_TEST(test_open_slice_nested_flattening);
    RUN_TEST(test_reader_null_arguments);
    RUN_TEST(test_reader_read_zero_bytes);
    RUN_TEST(test_reader_read_past_eof);

    return UNITY_END();
}