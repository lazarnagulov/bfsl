#include <bfsl/status.h>
#include <stddef.h>
#include <stdint.h>

static const char *const strings[] = {
    [BFSL_OK]                      = "ok",
    [BFSL_EOF]                     = "eof",
    [BFSL_ERR_TRUNCATED]           = "truncated",
    [BFSL_ERR_EXPECT_MISMATCH]     = "expect_mismatch",
    [BFSL_ERR_WHERE_FAILED]        = "where_failed",
    [BFSL_ERR_VALIDATE_FAILED]     = "validate_failed",
    [BFSL_ERR_INVALID_ENUM]        = "invalid_enum",
    [BFSL_ERR_UNSUPPORTED_VARIANT] = "unsupported_variant",
    [BFSL_ERR_CHECKSUM_MISMATCH]   = "checksum_mismatch",
    [BFSL_ERR_SIZE_MISMATCH]       = "size_mismatch",
    [BFSL_ERR_INVALID_ARGUMENT]    = "invalid_argument",
    [BFSL_ERR_NOT_FOUND]           = "not_found",
    [BFSL_ERR_PERMISSION_DENIED]   = "permission_denied",
    [BFSL_ERR_IO_ERROR]            = "io_error",
    [BFSL_ERR_RESOURCE_EXHAUSTED]  = "resource_exhausted",
    [BFSL_ERR_TOO_LARGE]           = "too_large",
    [BFSL_ERR_INVALID_HANDLE]      = "invalid_handle",
    [BFSL_ERR_RESOURCE_BUSY]       = "resource_busy",

    [BFSL_ERR_NOT_IMPLEMENTED]     = "not_implemented",
    [BFSL_ERR_OUT_OF_MEMORY]       = "out_of_memory",
    [BFSL_ERR_SYSTEM_ERROR]        = "system_error",
};

const char* bfsl_status_string(bfsl_status status) {    unsigned int index = (unsigned int)status;
    size_t count = sizeof(strings) / sizeof(strings[0]);

    if (index >= count || strings[index] == NULL) {
        return "unknown_status";
    }

    return strings[index];
}
