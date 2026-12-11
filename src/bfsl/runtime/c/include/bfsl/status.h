/**
 * @file
 * @brief Status codes shared by the BFSL runtime API.
 */
#ifndef BFSL_STATUS_H
#define BFSL_STATUS_H

/**
 * @brief Result code of a BFSL operation.
 *
 * @see bfsl_status_string()
 */
typedef enum {
    /**
     * @brief Success.
     */
    BFSL_OK = 0,
    /**
     * @brief A read reached the end of the data before the requested length was satisfied.
     *
     * @see bfsl_reader_read()
     */
    BFSL_EOF,
    /**
     * @brief Less data is available than the operation requires.
     */
    BFSL_ERR_TRUNCATED,

    BFSL_ERR_EXPECT_MISMATCH,
    BFSL_ERR_WHERE_FAILED,
    BFSL_ERR_VALIDATE_FAILED,
    BFSL_ERR_INVALID_ENUM,
    BFSL_ERR_UNSUPPORTED_VARIANT,
    BFSL_ERR_CHECKSUM_MISMATCH,
    BFSL_ERR_SIZE_MISMATCH,
    
    /**
     * @brief An argument was rejected, by the library or by the operating system.
     */
    BFSL_ERR_INVALID_ARGUMENT,
    /**
     * @brief The operating system could not find the file, path, drive or network name.
     */
    BFSL_ERR_NOT_FOUND,
    /**
     * @brief The operating system denied access.
     */
    BFSL_ERR_PERMISSION_DENIED,
    /**
     * @brief The operating system reported an input/output error.
     */
    BFSL_ERR_IO_ERROR,
    /**
     * @brief An operating-system resource limit was reached, such as memory or open files.
     */
    BFSL_ERR_RESOURCE_EXHAUSTED,
    /**
     * @brief A size, offset or range exceeds a supported limit.
     */
    BFSL_ERR_TOO_LARGE,
    /**
     * @brief The operating system reported an invalid handle (Windows backend).
     */
    BFSL_ERR_INVALID_HANDLE,
    /**
     * @brief A sharing or lock violation occurred (Windows backend).
     */
    BFSL_ERR_RESOURCE_BUSY,

    /**
     * @brief An operating-system error with no more specific code, or an unrecognized internal state.
     */
    BFSL_ERR_SYSTEM_ERROR,
    /**
     * @brief A memory allocation made by the library failed.
     */
    BFSL_ERR_OUT_OF_MEMORY,
    /**
     * @brief The requested operation is not supported by the implementation.
     */
    BFSL_ERR_NOT_IMPLEMENTED,
} bfsl_status;

/**
 * @brief Returns the symbolic name of a status code.
 *
 * @param[in] status Status code to name.
 *
 * @return A non-NULL, null-terminated, lowercase name such as "ok", "eof" or
 *         "invalid_argument". Returns "unknown_status" for a value outside
 *         ::bfsl_status. The string has static storage duration; do not modify
 *         or free it.
 *
 * @par Thread safety
 * Safe to call concurrently; the function only reads constant data.
 */
const char* bfsl_status_string(bfsl_status status);


#endif // BFSL_STATUS_H
