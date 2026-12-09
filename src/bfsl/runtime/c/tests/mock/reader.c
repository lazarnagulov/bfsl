#include "mock/reader.h"
#include <string.h>

void bfsl_mock_reader_init(bfsl_mock_reader* mock, const uint8_t* data, uint64_t size) {
    if (!mock) return;
    mock->data = data;
    mock->size = size;
    mock->read_calls = 0;
    mock->fail_after_calls = 0;
    mock->forced_status = BFSL_OK;
    mock->max_bytes_per_read = 0;
}

bfsl_status bfsl_mock_read(
    bfsl_mock_reader* mock,
    uint64_t offset,
    void* buffer,
    size_t length,
    size_t* bytes_read
) {
    if (bytes_read) *bytes_read = 0;
    if (!mock || (!buffer && length > 0)) return BFSL_ERR_INVALID_ARGUMENT;
    mock->read_calls += 1;

    if (mock->fail_after_calls > 0 && mock->read_calls > mock->fail_after_calls) {
        return mock->forced_status != BFSL_OK ? mock->forced_status : BFSL_ERR_IO_ERROR;
    }

    if (length == 0) return BFSL_OK;
    if (!mock->data || offset >= mock->size) return BFSL_EOF;

    uint64_t available_u64 = mock->size - offset;
    size_t available = (available_u64 > (uint64_t)SIZE_MAX) ? SIZE_MAX : (size_t)available_u64;
    size_t to_copy = (length < available) ? length : available;

    if (mock->max_bytes_per_read > 0 && to_copy > mock->max_bytes_per_read) {
        to_copy = mock->max_bytes_per_read;
    }

    memcpy(buffer, mock->data + offset, to_copy);
    if (bytes_read) *bytes_read = to_copy;

    if (to_copy < length && (offset + (uint64_t)to_copy) >= mock->size) 
        return BFSL_EOF;

    return BFSL_OK;
}