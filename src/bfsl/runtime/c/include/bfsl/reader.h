#ifndef BFSL_READER_H
#define BFSL_READER_H

#include <stdint.h>

typedef struct bfsl_reader bfsl_reader;

typedef enum {
    BFSL_OK = 0,
    BFSL_EOF,
    BFSL_ERR_TRUNCATED,
    BFSL_ERR_EXPECT_MISMATCH,
    BFSL_ERR_WHERE_FAILED,
    BFSL_ERR_VALIDATE_FAILED,
    BFSL_ERR_INVALID_ENUM,
    BFSL_ERR_UNSUPPORTED_VARIANT,
    BFSL_ERR_CHECKSUM_MISMATCH,
    BFSL_ERR_SIZE_MISMATCH,
    BFSL_ERR_INVALID_ARGUMENT,
    
    BFSL_ERR_NOT_FOUND,
    BFSL_ERR_PERMISSION_DENIED,
    BFSL_ERR_IO_ERROR,
    BFSL_ERR_RESOURCE_EXHAUSTED,
    BFSL_ERR_TOO_LARGE,
    BFSL_ERR_INVALID_HANDLE,
    BFSL_ERR_RESOURCE_BUSY,

    BFSL_ERR_SYSTEM_ERROR,
    BFSL_ERR_OUT_OF_MEMORY,
    BFSL_ERR_NOT_IMPLEMENTED,
} bfsl_status;

const char* bfsl_status_string(bfsl_status status);

bfsl_status bfsl_reader_read(
    bfsl_reader* reader,
    uint64_t offset,
    void* buffer,
    size_t length,
    size_t* bytes_read
);

bfsl_status bfsl_reader_size(bfsl_reader* reader, uint64_t* size);
bfsl_status bfsl_reader_close(bfsl_reader* reader);
bfsl_status bfsl_reader_open_file(bfsl_reader** reader, const char* path);
bfsl_status bfsl_reader_open_memory(bfsl_reader** reader, const void* data, size_t size);
bfsl_status bfsl_reader_open_slice(
    bfsl_reader** reader,
    bfsl_reader* parent,
    uint64_t offset,
    uint64_t length
);

#ifdef BFSL_READER_SHORT_NAMES

typedef bfsl_reader             reader;
typedef bfsl_reader_status      reader_status;

#define reader_status_string    bfsl_reader_status_string
#define reader_reader_read      bfsl_reader_reader_read
#define reader_reader_size      bfsl_reader_reader_size
#define reader_reader_close     bfsl_reader_reader_close
#define reader_open_file        bfsl_reader_open_file
#define reader_open_memory      bfsl_reader_open_memory
#define reader_open_slice       bfsl_reader_open_slice

#endif

#endif // BFSL_READER_H