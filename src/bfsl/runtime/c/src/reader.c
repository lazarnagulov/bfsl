#include <bfsl/reader.h>
#include "internal/reader.h"

bfsl_status bfsl_reader__slice_read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    (void) reader;
    (void) offset;
    (void) buffer;
    (void) length;
    (void) bytes_read;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader__mem_read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    (void) reader;
    (void) offset;
    (void) buffer;
    (void) length;
    (void) bytes_read;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader_open_file(bfsl_reader** reader, const char* path) {
    (void) reader;
    (void) path;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

const char* bfsl_reader_status_string(bfsl_status status) {
    (void) status;
    return "";
}

bfsl_status bfsl_reader_open_memory(bfsl_reader** reader, const void* data, size_t size) {
    (void) reader;
    (void) data;
    (void) size;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader_open_slice(bfsl_reader** reader, bfsl_reader* parent, uint64_t offset, uint64_t length) {
    (void) reader;
    (void) parent;
    (void) offset;
    (void) length;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader_close(bfsl_reader* reader) {
    (void) reader;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader_size(bfsl_reader* reader, uint64_t* size) {
    (void) reader;
    (void) size;
    return BFSL_ERR_NOT_IMPLEMENTED;
}

bfsl_status bfsl_reader_read(
    bfsl_reader* reader,
    uint64_t offset,
    void* buffer,
    size_t length,
    size_t* bytes_read   
) {
    if (reader == NULL || (buffer == NULL && length != 0))
        return BFSL_ERR_INVALID_ARGUMENT;

    switch(reader->type) {
    case BFSL_READER_FILE:
        return bfsl_reader__read(reader, offset, buffer, length, bytes_read);
    case BFSL_READER_MEMORY:
        return bfsl_reader__mem_read(reader, offset, buffer, length, bytes_read);
    case BFSL_READER_SLICE:
        return bfsl_reader__slice_read(reader, offset, buffer, length, bytes_read);
    default:
        return BFSL_ERR_SYSTEM_ERROR;
    }
}