#ifndef BFSL_READER_INTERNAL_H
#define BFSL_READER_INTERNAL_H

#include <bfsl/reader.h>

typedef enum {
    BFSL_READER_FILE,
    BFSL_READER_MEMORY,
    BFSL_READER_SLICE,
} bfsl_reader__type;

struct bfsl_reader {
    bfsl_reader__type type;
    union {
        intptr_t os_handle; 
        struct {
            const uint8_t* data;
            size_t size;
        } memory;
        struct {
            bfsl_reader* parent;
            uint64_t base_offset;
            uint64_t length;
        } slice;
    } as;
};

bfsl_status bfsl_reader__read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read);
bfsl_status bfsl_reader__size(bfsl_reader* reader, uint64_t* size);
bfsl_status bfsl_reader__close(bfsl_reader* reader);

#endif // BFSL_READER_INTERNAL_H