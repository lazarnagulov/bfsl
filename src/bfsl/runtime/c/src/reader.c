#include <stdlib.h>
#include <memory.h>
#include <bfsl/reader.h>

#include "internal/reader.h"

static bfsl_status bfsl_reader__slice_read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    if (bytes_read) *bytes_read = 0;
    if (offset >= reader->as.slice.length) 
        return length == 0 ? BFSL_OK : BFSL_EOF;

    uint64_t available = reader->as.slice.length - offset; 
    size_t to_read = available < length ? (size_t)available : length;

    uint64_t absolute_offset = reader->as.slice.base_offset + offset;
    bfsl_status status = bfsl_reader_read(reader->as.slice.parent, absolute_offset, buffer, to_read, bytes_read);
    if (status != BFSL_OK) return status;
    if (to_read < length) return BFSL_EOF;

    return BFSL_OK;
}

static bfsl_status bfsl_reader__mem_read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    if (bytes_read) *bytes_read = 0;
    if (offset >= reader->as.memory.size) 
        return length == 0 ? BFSL_OK : BFSL_EOF;

    uint64_t available = reader->as.memory.size - offset;
    size_t to_read = available < length ? (size_t)available : length;

    memcpy(buffer, reader->as.memory.data + offset, to_read);
    if (bytes_read) *bytes_read = to_read;

    return (to_read < length) ? BFSL_EOF : BFSL_OK;
}

bfsl_status bfsl_reader_open_memory(bfsl_reader** reader, const void* data, size_t size) {
    if (reader == NULL || (data == NULL && size != 0)) 
        return BFSL_ERR_INVALID_ARGUMENT;

    *reader = malloc(sizeof(struct bfsl_reader));
    if (*reader == NULL) return BFSL_ERR_OUT_OF_MEMORY;

    (*reader)->type = BFSL_READER_MEMORY;
    (*reader)->as.memory.size = size;
    (*reader)->as.memory.data = (const uint8_t*)data;

    return BFSL_OK;
}

bfsl_status bfsl_reader_open_slice(bfsl_reader** reader, bfsl_reader* parent, uint64_t offset, uint64_t length) {
    if (reader == NULL || parent == NULL) 
        return BFSL_ERR_INVALID_ARGUMENT;

    uint64_t parent_size = 0;
    bfsl_status status = bfsl_reader_size(parent, &parent_size);
    if(status != BFSL_OK) return status;
    if (offset > parent_size || length > parent_size - offset) 
        return BFSL_ERR_TOO_LARGE;

    *reader = malloc(sizeof(struct bfsl_reader));
    if (*reader == NULL) return BFSL_ERR_OUT_OF_MEMORY;

    (*reader)->type = BFSL_READER_SLICE;
    if (parent->type == BFSL_READER_SLICE) {
        (*reader)->as.slice.base_offset = parent->as.slice.base_offset + offset;
        (*reader)->as.slice.parent = parent->as.slice.parent;
    } else {
        (*reader)->as.slice.base_offset = offset;
        (*reader)->as.slice.parent = parent;
    }
    (*reader)->as.slice.length = length;

    return BFSL_OK;
}

bfsl_status bfsl_reader_close(bfsl_reader* reader) {
    if (reader == NULL) return BFSL_ERR_INVALID_ARGUMENT;

    bfsl_status status = BFSL_OK;

    switch(reader->type) {
    case BFSL_READER_FILE:
        status = bfsl_reader__close(reader);
        break;
    case BFSL_READER_MEMORY:
    case BFSL_READER_SLICE:
        break;
    default:
        status = BFSL_ERR_SYSTEM_ERROR;
    }

    free(reader);
    return status;
}

bfsl_status bfsl_reader_size(bfsl_reader* reader, uint64_t* size) {
    if (reader == NULL || size == NULL) return BFSL_ERR_INVALID_ARGUMENT;
    
    switch(reader->type) {
    case BFSL_READER_FILE:
        return bfsl_reader__size(reader, size);
    case BFSL_READER_MEMORY:
        *size = (uint64_t)reader->as.memory.size;
        return BFSL_OK;
    case BFSL_READER_SLICE:
        *size = reader->as.slice.length;
        return BFSL_OK;
    default:
        return BFSL_ERR_SYSTEM_ERROR;
    }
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