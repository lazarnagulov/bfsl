#include "unity.h"
#include <bfsl/reader.h>
#include <string.h>

#ifndef BFSL_TEST_DATA_DIR
#error "BFSL_TEST_DATA_DIR must be defined by CMake"
#endif

static void test_data_path(char* buffer, size_t buffer_size, const char* filename) {
    int result = snprintf(
        buffer,
        buffer_size,
        "%s/%s",
        BFSL_TEST_DATA_DIR,
        filename
    );

    TEST_ASSERT_TRUE(result >= 0);
    TEST_ASSERT_TRUE((size_t)result < buffer_size);
}

void test_open_nonexistent_file(void) {
    bfsl_reader* reader = NULL;
    bfsl_status status = bfsl_reader_open_file(&reader, "does-not-exist");

    TEST_ASSERT_EQUAL(BFSL_ERR_NOT_FOUND, status);
    TEST_ASSERT_NULL(reader);
}

void test_open_file(void) {
    char path[512];
    test_data_path(path, sizeof(path), "basic.bin");

    bfsl_reader* reader = NULL;
    bfsl_status status = bfsl_reader_open_file(&reader, path);

    TEST_ASSERT_EQUAL(BFSL_OK, status);
    TEST_ASSERT_NOT_NULL(reader);
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_reader_size(void) {
    char path[512];
    test_data_path(path, sizeof(path), "basic.bin");

    bfsl_reader* reader = NULL;
    uint64_t size = 0;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_file(&reader, path));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_size(reader, &size));
    TEST_ASSERT_EQUAL(256, size);
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_open_memory(void) {
    const char* data = "Hello, BFSL Memory!";
    bfsl_reader* reader = NULL;
    uint64_t size = 0;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&reader, data, strlen(data)));
    TEST_ASSERT_NOT_NULL(reader);
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_size(reader, &size));
    TEST_ASSERT_EQUAL(strlen(data), size);
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_reader_read_memory(void) {
    const uint8_t test_data[] = {0x00, 0x01, 0x02, 0x03, 0x04, 0x05};
    bfsl_reader* reader = NULL;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&reader, test_data, sizeof(test_data)));

    uint8_t buffer[4] = {0};
    size_t bytes_read = 0;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_read(reader, 2, buffer, 3, &bytes_read));
    TEST_ASSERT_EQUAL(3, bytes_read);
    TEST_ASSERT_EQUAL_HEX8(0x02, buffer[0]);
    TEST_ASSERT_EQUAL_HEX8(0x03, buffer[1]);
    TEST_ASSERT_EQUAL_HEX8(0x04, buffer[2]);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_open_slice_valid(void) {
    const char* data = "0123456789ABCDEF";
    bfsl_reader* parent = NULL;
    bfsl_reader* slice = NULL;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&parent, data, strlen(data)));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_slice(&slice, parent, 4, 6));
    TEST_ASSERT_NOT_NULL(slice);

    uint64_t size = 0;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_size(slice, &size));
    TEST_ASSERT_EQUAL(6, size);

    char buffer[8] = {0};
    size_t bytes_read = 0;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_read(slice, 1, buffer, 4, &bytes_read));
    TEST_ASSERT_EQUAL(4, bytes_read);
    TEST_ASSERT_EQUAL_STRING_LEN("5678", buffer, 4);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(slice));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(parent));
}

void test_open_slice_out_of_bounds(void) {
    const char* data = "Short";
    bfsl_reader* parent = NULL;
    bfsl_reader* slice = NULL;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&parent, data, strlen(data))); 
    
    bfsl_status status = bfsl_reader_open_slice(&slice, parent, 3, 5);
    TEST_ASSERT_TRUE(status == BFSL_ERR_INVALID_ARGUMENT || status == BFSL_ERR_TOO_LARGE);
    TEST_ASSERT_NULL(slice);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(parent));
}

void test_open_slice_nested_flattening(void) {
    const char* data = "ABCDEFGHIJ";
    bfsl_reader* parent = NULL;
    bfsl_reader* slice1 = NULL;
    bfsl_reader* slice2 = NULL;

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&parent, data, strlen(data)));
    
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_slice(&slice1, parent, 1, 8));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_slice(&slice2, slice1, 2, 4));

    char buffer[5] = {0};
    size_t bytes_read = 0;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_read(slice2, 0, buffer, 4, &bytes_read));
    TEST_ASSERT_EQUAL(4, bytes_read);
    TEST_ASSERT_EQUAL_STRING("DEFG", buffer);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(slice2));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(slice1));
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(parent));
}

void test_reader_null_arguments(void) {
    uint64_t size = 0;
    size_t bytes_read = 0;
    uint8_t buf[10];

    TEST_ASSERT_EQUAL(BFSL_ERR_INVALID_ARGUMENT, bfsl_reader_size(NULL, &size));
    TEST_ASSERT_EQUAL(BFSL_ERR_INVALID_ARGUMENT, bfsl_reader_read(NULL, 0, buf, 10, &bytes_read));
    TEST_ASSERT_EQUAL(BFSL_ERR_INVALID_ARGUMENT, bfsl_reader_close(NULL));

    bfsl_reader* reader = NULL;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&reader, "test", 4));
    TEST_ASSERT_EQUAL(BFSL_ERR_INVALID_ARGUMENT, bfsl_reader_read(reader, 0, NULL, 4, &bytes_read));

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_reader_read_zero_bytes(void) {
    bfsl_reader* reader = NULL;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&reader, "Data", 4));

    uint8_t buffer[4] = {0xFF, 0xFF, 0xFF, 0xFF};
    size_t bytes_read = 100; 

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_read(reader, 0, buffer, 0, &bytes_read));
    TEST_ASSERT_EQUAL(0, bytes_read);
    TEST_ASSERT_EQUAL_HEX8(0xFF, buffer[0]);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void test_reader_read_past_eof(void) {
    bfsl_reader* reader = NULL;
    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_open_memory(&reader, "12345", 5));

    uint8_t buffer[10];
    size_t bytes_read = 0;

    bfsl_status status = bfsl_reader_read(reader, 10, buffer, 5, &bytes_read);
    TEST_ASSERT_TRUE(status == BFSL_EOF || status == BFSL_ERR_TOO_LARGE);
    TEST_ASSERT_EQUAL(0, bytes_read);

    TEST_ASSERT_EQUAL(BFSL_EOF, bfsl_reader_read(reader, 3, buffer, 10, &bytes_read));
    TEST_ASSERT_EQUAL(2, bytes_read);
    TEST_ASSERT_EQUAL_HEX8('4', buffer[0]);
    TEST_ASSERT_EQUAL_HEX8('5', buffer[1]);

    TEST_ASSERT_EQUAL(BFSL_OK, bfsl_reader_close(reader));
}

void run_reader_tests(void) {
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
}