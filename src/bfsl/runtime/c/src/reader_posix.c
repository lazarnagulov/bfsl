#include <bfsl/reader.h>
#include <errno.h>

#include "internal/reader.h"


static bfsl_status bfsl_status__from_errno(int errnum) {
    if (errnum == 0) return BFSL_OK;
    switch (errnum) {
        case EINVAL:
            return BFSL_ERR_INVALID_ARGUMENT;

        case ENOENT:
            return BFSL_ERR_NOT_FOUND;

        case EACCES:
        case EPERM:
            return BFSL_ERR_PERMISSION_DENIED;

        case EIO:
            return BFSL_ERR_IO_ERROR;

        case ENOMEM:
        case EMFILE:
        case ENFILE:
            return BFSL_ERR_RESOURCE_EXHAUSTED;

        case EFBIG:
        case EOVERFLOW:
            return BFSL_ERR_TOO_LARGE;

        default:
            return BFSL_ERR_SYSTEM_ERROR;
    }
}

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
