#include <bfsl/reader.h>
#include <windows.h>

#include "internal/reader.h"


static bfsl_status bfsl_status__from_winerror(DWORD error) {
    switch (error) {
        case ERROR_SUCCESS:
            return BFSL_OK;
        case ERROR_FILE_NOT_FOUND:
        case ERROR_PATH_NOT_FOUND:
        case ERROR_INVALID_DRIVE:
        case ERROR_BAD_NETPATH:
        case ERROR_BAD_NET_NAME:
            return BFSL_ERR_NOT_FOUND;
        case ERROR_ACCESS_DENIED:
        case ERROR_NETWORK_ACCESS_DENIED:
        case ERROR_PRIVILEGE_NOT_HELD:
            return BFSL_ERR_PERMISSION_DENIED;
        case ERROR_SHARING_VIOLATION:
        case ERROR_LOCK_VIOLATION:
            return BFSL_ERR_RESOURCE_BUSY;
        case ERROR_INVALID_HANDLE:
            return BFSL_ERR_INVALID_HANDLE;
        case ERROR_INVALID_PARAMETER:
        case ERROR_INVALID_NAME:
        case ERROR_BAD_PATHNAME:
            return BFSL_ERR_INVALID_ARGUMENT;
        case ERROR_NOT_ENOUGH_MEMORY:
        case ERROR_OUTOFMEMORY:
        case ERROR_TOO_MANY_OPEN_FILES:
        case ERROR_NO_SYSTEM_RESOURCES:
        case ERROR_SHARING_BUFFER_EXCEEDED:
            return BFSL_ERR_RESOURCE_EXHAUSTED;
        case ERROR_FILE_TOO_LARGE:
        case ERROR_ARITHMETIC_OVERFLOW:
            return BFSL_ERR_TOO_LARGE;
        case ERROR_HANDLE_EOF:
            return BFSL_ERR_TRUNCATED;
        case ERROR_CRC:
        case ERROR_SECTOR_NOT_FOUND:
        case ERROR_READ_FAULT:
        case ERROR_GEN_FAILURE:
        case ERROR_IO_DEVICE:
        case ERROR_NOT_READY:
            return BFSL_ERR_IO_ERROR;
        default:
            return BFSL_ERR_SYSTEM_ERROR;
    }
}

bfsl_status bfsl_reader_open_file(bfsl_reader** reader, const char* path) {
    if (reader == NULL || path == NULL) return BFSL_ERR_INVALID_ARGUMENT;

    HANDLE handle = CreateFileA(
        path,
        GENERIC_READ,
        FILE_SHARE_READ,
        NULL,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        NULL
    );

    if (handle == INVALID_HANDLE_VALUE)
        return bfsl_status__from_winerror(GetLastError());
    
    *reader = malloc(sizeof(struct bfsl_reader));
    if (*reader == NULL) {
        CloseHandle(handle);
        return BFSL_ERR_OUT_OF_MEMORY;
    }

    (*reader)->type = BFSL_READER_FILE;
    (*reader)->as.os_handle = (intptr_t)handle;

    return BFSL_OK;
}


bfsl_status bfsl_reader__read(bfsl_reader* reader, uint64_t offset, void* buffer, size_t length, size_t* bytes_read) {
    if (bytes_read) *bytes_read = 0;
    if (length > UINT32_MAX) return BFSL_ERR_NOT_IMPLEMENTED;
    
    HANDLE handle = (HANDLE)reader->as.os_handle;
    OVERLAPPED overlapped = {
        .Offset = (DWORD)(offset & 0xFFFFFFFF),
        .OffsetHigh = (DWORD)(offset >> 32), 
    };

    DWORD read_len = 0;
    if(!ReadFile(handle, buffer, (DWORD)length, &read_len, &overlapped)) {
        DWORD error = GetLastError();
        if (error == ERROR_HANDLE_EOF) return BFSL_EOF;
        return bfsl_status__from_winerror(error);
    }
    
    if (bytes_read) *bytes_read = read_len;

    return read_len < length ? BFSL_EOF : BFSL_OK;
}

bfsl_status bfsl_reader__size(bfsl_reader* reader, uint64_t* size) {
    LARGE_INTEGER file_size;
    if(!GetFileSizeEx((HANDLE)reader->as.os_handle, &file_size)) 
        return bfsl_status__from_winerror(GetLastError());

    *size = (uint64_t)file_size.QuadPart;
    return BFSL_OK;
}

bfsl_status bfsl_reader__close(bfsl_reader* reader) {
    if (!CloseHandle((HANDLE)reader->as.os_handle)) return BFSL_ERR_SYSTEM_ERROR;
    return BFSL_OK;
}
