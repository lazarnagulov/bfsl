#ifndef BFSL_READER_TEST_H
#define BFSL_READER_TEST_H

void test_open_nonexistent_file(void);
void test_open_file(void);
void test_reader_size(void);
void test_open_memory(void);
void test_reader_read_memory(void);
void test_open_slice_valid(void);
void test_open_slice_out_of_bounds(void);
void test_open_slice_nested_flattening(void);
void test_reader_null_arguments(void);
void test_reader_read_zero_bytes(void);
void test_reader_read_past_eof(void);

void run_reader_tests(void);

#endif // BFSL_READER_TEST_H
