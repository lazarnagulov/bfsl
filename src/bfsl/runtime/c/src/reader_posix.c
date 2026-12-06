#include <bfsl/reader.h>

#include "internal/reader.h"

bfsl_status bfsl_reader__read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    (void) reader;
    (void) offset;
    (void) buffer;
    (void) length;
    (void) bytes_read;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader__size(bfsl_reader* reader, uint64_t* size) {
    (void) reader;
    (void) size;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader__close(bfsl_reader* reader) {
    (void) reader;
    return BFSL_ERR_NOT_IMPLEMENTED;
}
