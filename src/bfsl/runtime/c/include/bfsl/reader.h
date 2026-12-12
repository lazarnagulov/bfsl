/**
 * @file
 * @brief Random-access, read-only data sources: files, memory buffers and slices.
 *
 * @par Thread safety
 * No guarantee is specified. The implementation takes no locks. Reads and size
 * queries do not modify the reader object. Closing a reader while it is in use
 * is unsafe.
 */
#ifndef BFSL_READER_H
#define BFSL_READER_H

#include <stddef.h>
#include <stdint.h>
#include <bfsl/status.h>

/**
 * @brief Opaque handle to a readable data source.
 *
 * Create with bfsl_reader_open_file(), bfsl_reader_open_memory() or
 * bfsl_reader_open_slice(), and release with bfsl_reader_close().
 */
typedef struct bfsl_reader bfsl_reader;

/**
 * @brief Reads bytes starting at an absolute offset within a reader.
 *
 * Every read specifies its own offset; the reader has no current position.
 *
 * @param[in]  reader     Open reader.
 * @param[in]  offset     Byte offset from the start of the reader.
 * @param[out] buffer     Destination of at least @p length bytes. May be NULL
 *                        only if @p length is 0.
 * @param[in]  length     Number of bytes requested.
 * @param[out] bytes_read Receives the number of bytes read. May be NULL. Not
 *                        written when the arguments are rejected.
 *
 * @retval BFSL_OK                   All @p length bytes were read.
 * @retval BFSL_EOF                  The data ended first. Any bytes available
 *                                   were stored and counted in @p bytes_read.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader is NULL, or @p buffer is NULL with
 *                                   a nonzero @p length; also an invalid-argument
 *                                   error from the operating system.
 * @retval BFSL_ERR_NOT_IMPLEMENTED  Windows, file data: more than UINT32_MAX
 *                                   bytes were to be read in one call.
 * @retval BFSL_ERR_SYSTEM_ERROR     Unrecognized reader type or unmapped
 *                                   operating-system error.
 *
 * File-backed reads can also return other operating-system errors, such as
 * ::BFSL_ERR_IO_ERROR or ::BFSL_ERR_PERMISSION_DENIED. Slices propagate the
 * errors of the underlying reader. After an error, do not rely on the contents
 * of @p buffer.
 *
 * @pre The reader has not been closed. For a slice, the underlying file or
 *      memory reader is still open.
 *
 * @see bfsl_reader_size(), bfsl_cursor_read_bytes()
 *
 * @par Example
 * @code{.c}
 * static const uint8_t data[] = {1, 2, 3, 4};
 * bfsl_reader* r = NULL;
 * if (bfsl_reader_open_memory(&r, data, sizeof data) != BFSL_OK) return;
 *
 * uint8_t buf[8];
 * size_t n = 0;
 * bfsl_status st = bfsl_reader_read(r, 2, buf, sizeof buf, &n);
 * // st == BFSL_EOF, n == 2, buf begins with {3, 4}
 *
 * bfsl_reader_close(r);
 * @endcode
 */
bfsl_status bfsl_reader_read(
    bfsl_reader* reader,
    uint64_t offset,
    void* buffer,
    size_t length,
    size_t* bytes_read
);

/**
 * @brief Gets the size of a reader's data in bytes.
 *
 * For a file, the operating system is queried on each call. For a memory reader
 * or slice, the size fixed at creation is returned.
 *
 * @param[in]  reader Open reader.
 * @param[out] size   Receives the size on success.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader or @p size is NULL.
 * @retval BFSL_ERR_SYSTEM_ERROR     Unrecognized reader type or unmapped
 *                                   operating-system error.
 *
 * A file reader can also return other mapped operating-system errors.
 *
 * @see bfsl_reader_read()
 */
bfsl_status bfsl_reader_size(bfsl_reader* reader, uint64_t* size);

/**
 * @brief Closes a reader and frees its handle.
 *
 * A file reader closes its operating-system handle. A memory reader does not free
 * the caller's buffer. A slice does not close its parent.
 *
 * @param[in] reader Reader to close.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader is NULL.
 * @retval BFSL_ERR_SYSTEM_ERROR     Unrecognized reader type, or closing the
 *                                   operating-system handle failed.
 *
 * On POSIX, a failed close can also return another mapped operating-system error.
 *
 * @post For a non-NULL @p reader, the handle is freed even if an error is
 *       returned. Do not use it or close it again.
 */
bfsl_status bfsl_reader_close(bfsl_reader* reader);

/**
 * @brief Opens an existing file for reading.
 *
 * The implementation does not check that @p path names a regular file. On
 * Windows, the path is passed to `CreateFileA` and only read sharing is allowed.
 *
 * @param[out] reader Receives the new reader on success. Do not use the value
 *                    after a failure.
 * @param[in]  path   Null-terminated file path. Not retained after the call.
 *
 * @retval BFSL_OK                     Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT   @p reader or @p path is NULL, or the
 *                                     operating system rejected an argument.
 * @retval BFSL_ERR_NOT_FOUND          The file or path was not found.
 * @retval BFSL_ERR_PERMISSION_DENIED  Access was denied.
 * @retval BFSL_ERR_RESOURCE_BUSY      Windows: sharing or lock violation.
 * @retval BFSL_ERR_RESOURCE_EXHAUSTED An operating-system resource limit was
 *                                     reached.
 * @retval BFSL_ERR_OUT_OF_MEMORY      The reader could not be allocated.
 * @retval BFSL_ERR_SYSTEM_ERROR       Unmapped operating-system error.
 *
 * Other mapped operating-system errors, such as ::BFSL_ERR_IO_ERROR or
 * ::BFSL_ERR_TOO_LARGE, are also possible.
 *
 * @post On success, the caller owns the reader and must release it with
 *       bfsl_reader_close().
 */
bfsl_status bfsl_reader_open_file(bfsl_reader** reader, const char* path);

/**
 * @brief Creates a reader over a caller-owned memory buffer.
 *
 * The buffer is referenced, not copied.
 *
 * @param[out] reader Receives the new reader on success. Do not use the value
 *                    after a failure.
 * @param[in]  data   Buffer of at least @p size bytes. May be NULL only if
 *                    @p size is 0.
 * @param[in]  size   Size of the buffer in bytes.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader is NULL, or @p data is NULL with a
 *                                   nonzero @p size.
 * @retval BFSL_ERR_OUT_OF_MEMORY    The reader could not be allocated.
 *
 * @pre @p data stays valid for as long as the reader, or any slice of it, is read.
 * @post On success, the caller owns the reader and must release it with
 *       bfsl_reader_close(). The caller still owns @p data.
 */
bfsl_status bfsl_reader_open_memory(bfsl_reader** reader, const void* data, size_t size);

/**
 * @brief Creates a reader that exposes a sub-range of another reader.
 *
 * Offset 0 of the slice corresponds to @p offset in @p parent. No data is copied.
 *
 * @param[out] reader Receives the new slice on success. Do not use the value
 *                    after a failure.
 * @param[in]  parent Open reader to slice.
 * @param[in]  offset Start of the range within @p parent, in bytes.
 * @param[in]  length Length of the range, in bytes. May be 0.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader or @p parent is NULL.
 * @retval BFSL_ERR_TOO_LARGE        The range extends past the end of @p parent.
 * @retval BFSL_ERR_OUT_OF_MEMORY    The slice could not be allocated.
 *
 * Errors from bfsl_reader_size() on @p parent are propagated.
 *
 * @pre The underlying file or memory reader remains open while the slice is read.
 * @post On success, the caller owns the slice and must release it with
 *       bfsl_reader_close(). Closing the slice does not close @p parent.
 *
 * @par Example
 * @code{.c}
 * static const uint8_t data[] = {10, 20, 30, 40, 50};
 * bfsl_reader* base = NULL;
 * bfsl_reader* part = NULL;
 *
 * if (bfsl_reader_open_memory(&base, data, sizeof data) != BFSL_OK) return;
 * if (bfsl_reader_open_slice(&part, base, 1, 3) == BFSL_OK) {
 *     uint8_t first = 0;
 *     bfsl_reader_read(part, 0, &first, 1, NULL);   // first == 20
 *     bfsl_reader_close(part);                      // close the slice first
 * }
 * bfsl_reader_close(base);
 * @endcode
 */
bfsl_status bfsl_reader_open_slice(
    bfsl_reader** reader,
    bfsl_reader* parent,
    uint64_t offset,
    uint64_t length
);

#endif // BFSL_READER_H