#include <bfsl/reader.h>
#include <stdio.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <errno.h>
#include <stdlib.h>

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

bfsl_status bfsl_reader_open_file(bfsl_reader** reader, const char* path)  {
    if (reader == NULL || path == NULL) return BFSL_ERR_INVALID_ARGUMENT;

    int fd = open(path, O_RDONLY);
    if (fd < 0) return bfsl_status__from_errno(errno);

    *reader = malloc(sizeof(struct bfsl_reader));
    if(*reader == NULL) {
        close(fd);
        return BFSL_ERR_OUT_OF_MEMORY;
    }

    (*reader)->type = BFSL_READER_FILE;
    (*reader)->as.os_handle = (intptr_t)fd;
    return BFSL_OK;
}

bfsl_status bfsl_reader__read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    if (bytes_read) *bytes_read = 0;
    
    int fd = (int)reader->as.os_handle;
    size_t total_read = 0;
    char* buf = (char*)buffer;

    while (total_read < length) {
        ssize_t res = pread(fd, buf + total_read, length - total_read, (off_t)(offset + total_read));
        if (res < 0) {
            if (errno == EINTR)
                continue;

            if (bytes_read) *bytes_read = total_read;
            return bfsl_status__from_errno(errno);
        }

        if (res == 0) break;

        total_read += (size_t)res;
    }

    if (bytes_read) *bytes_read = total_read;
    return (total_read < length) ? BFSL_EOF : BFSL_OK;

}

bfsl_status bfsl_reader__size(bfsl_reader* reader, uint64_t* size) {
    int fd = (int)reader->as.os_handle;
    struct stat st;

    if (fstat(fd, &st) != 0) 
        return bfsl_status__from_errno(errno);

    *size = (uint64_t)st.st_size;
    return BFSL_OK;
}

bfsl_status bfsl_reader__close(bfsl_reader* reader) {
    if(close((int)reader->as.os_handle) != 0)
        return bfsl_status__from_errno(errno);
    return BFSL_OK;
}
