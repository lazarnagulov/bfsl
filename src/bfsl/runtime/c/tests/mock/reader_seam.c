#include "mock/reader.h"

bfsl_status bfsl_reader_read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    return bfsl_mock_read((bfsl_mock_reader*)reader, offset, buffer, length, bytes_read);
}

bfsl_status bfsl_reader_size(bfsl_reader* reader, uint64_t* size) {
    if (!reader || !size) return BFSL_ERR_INVALID_ARGUMENT;
    *size = ((bfsl_mock_reader*)reader)->size;
    return BFSL_OK;
}