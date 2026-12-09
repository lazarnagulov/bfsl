#ifndef BFSL_MOCK_READER_H
#define BFSL_MOCK_READER_H

#include <bfsl/reader.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    const uint8_t* data;
    uint64_t size;
    uint64_t read_calls;
    uint64_t fail_after_calls;  
    bfsl_status forced_status;   
    size_t max_bytes_per_read;  
} bfsl_mock_reader;

void bfsl_mock_reader_init(bfsl_mock_reader* mock, const uint8_t* data, uint64_t size);

bfsl_status bfsl_mock_read(
    bfsl_mock_reader* mock,
    uint64_t offset,
    void* buffer,
    size_t length,
    size_t* bytes_read
);

#endif // BFSL_MOCK_READER_H