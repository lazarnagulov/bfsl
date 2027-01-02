/**
 * @file
 * @brief Sequential, bounds-checked decoding of data from a ::bfsl_reader.
 *
 * @par Thread safety
 * No guarantee is specified. Read and skip operations modify the cursor without
 * synchronization.
 *
 * @par Example
 * @code{.c}
 * static const uint8_t data[] = {0x12, 0x34, 0x78, 0x56};
 * bfsl_reader* r = NULL;
 * if (bfsl_reader_open_memory(&r, data, sizeof data) != BFSL_OK) return;
 *
 * bfsl_cursor c;
 * uint16_t a = 0, b = 0;
 * if (bfsl_cursor_init(&c, r) == BFSL_OK &&
 *     bfsl_cursor_read_u16_be(&c, &a) == BFSL_OK &&   // a == 0x1234
 *     bfsl_cursor_read_u16_le(&c, &b) == BFSL_OK) {   // b == 0x5678
 *     // bfsl_cursor_remaining(&c) == 0
 * }
 * bfsl_reader_close(r);
 * @endcode
 */
#ifndef BFSL_CURSOR_H
#define BFSL_CURSOR_H

#include <stddef.h>
#include <bfsl/reader.h>
#include <stdint.h>

/**
 * @brief Read position over a reader.
 *
 * The caller provides the storage. The cursor owns no resources. Initialize it
 * with bfsl_cursor_init().
 */
typedef struct {
    /**
     * @brief Borrowed reader. Must stay open while the cursor reads from it.
     */
    bfsl_reader* reader;
    /**
     * @brief Offset of the next byte to read. Must not exceed
     *        ::bfsl_cursor::total_len.
     */
    uint64_t pos;
    /**
     * @brief Reader size captured by bfsl_cursor_init(). Not updated afterwards.
     */
    uint64_t total_len;
} bfsl_cursor;

/**
 * @brief Initializes a cursor at the start of a reader.
 *
 * @param[out] cursor Cursor to initialize.
 * @param[in]  reader Open reader. The pointer is stored; ownership is not
 *                    transferred.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p cursor or @p reader is NULL.
 *
 * Errors from bfsl_reader_size() are propagated; the cursor must not be used then.
 *
 * @post On success, ::bfsl_cursor::pos is 0.
 */
bfsl_status bfsl_cursor_init(bfsl_cursor* cursor, bfsl_reader* reader);

/**
 * @brief Reads an unsigned 8-bit integer.
 *
 * Consumes 1 byte.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 1 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        No bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u8(bfsl_cursor* cursor, uint8_t *out);

/**
 * @brief Reads a signed 8-bit integer.
 *
 * Consumes 1 byte. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 1 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        No bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i8(bfsl_cursor* cursor, int8_t *out);

/**
 * @brief Reads an unsigned 16-bit integer stored in big-endian byte order.
 *
 * Consumes 2 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 2 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 2 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u16_be(bfsl_cursor* cursor, uint16_t *out);

/**
 * @brief Reads an unsigned 16-bit integer stored in little-endian byte order.
 *
 * Consumes 2 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 2 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 2 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u16_le(bfsl_cursor* cursor, uint16_t *out);

/**
 * @brief Reads an unsigned 32-bit integer stored in big-endian byte order.
 *
 * Consumes 4 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 4 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 4 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u32_be(bfsl_cursor* cursor, uint32_t *out);

/**
 * @brief Reads an unsigned 32-bit integer stored in little-endian byte order.
 *
 * Consumes 4 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 4 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 4 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u32_le(bfsl_cursor* cursor, uint32_t *out);

/**
 * @brief Reads an unsigned 64-bit integer stored in big-endian byte order.
 *
 * Consumes 8 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 8 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 8 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u64_be(bfsl_cursor* cursor, uint64_t *out);

/**
 * @brief Reads an unsigned 64-bit integer stored in little-endian byte order.
 *
 * Consumes 8 bytes.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 8 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 8 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_u64_le(bfsl_cursor* cursor, uint64_t *out);

/**
 * @brief Reads a signed 16-bit integer stored in big-endian byte order.
 *
 * Consumes 2 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 2 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 2 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i16_be(bfsl_cursor* cursor, int16_t *out);

/**
 * @brief Reads a signed 16-bit integer stored in little-endian byte order.
 *
 * Consumes 2 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 2 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 2 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i16_le(bfsl_cursor* cursor, int16_t *out);

/**
 * @brief Reads a signed 32-bit integer stored in big-endian byte order.
 *
 * Consumes 4 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 4 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 4 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i32_be(bfsl_cursor* cursor, int32_t *out);

/**
 * @brief Reads a signed 32-bit integer stored in little-endian byte order.
 *
 * Consumes 4 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 4 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 4 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i32_le(bfsl_cursor* cursor, int32_t *out);

/**
 * @brief Reads a signed 64-bit integer stored in big-endian byte order.
 *
 * Consumes 8 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 8 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 8 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i64_be(bfsl_cursor* cursor, int64_t *out);

/**
 * @brief Reads a signed 64-bit integer stored in little-endian byte order.
 *
 * Consumes 8 bytes. The bits are interpreted as two's complement.
 *
 * @param[in,out] cursor Cursor to read from; advanced by 8 on success.
 * @param[out]    out    Receives the value.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p out, @p cursor or the cursor's reader is
 *                                   NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer than 8 bytes remain.
 *
 * Errors from bfsl_reader_read() are propagated. On failure, the position and
 * @p out are unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_i64_le(bfsl_cursor* cursor, int64_t *out);


/**
 * @brief Reads a block of bytes and advances the cursor.
 *
 * @param[in,out] cursor      Cursor to read from; advanced by @p length on
 *                            success.
 * @param[out]    destination Buffer of at least @p length bytes. May be NULL only
 *                            if @p length is 0.
 * @param[in]     length      Number of bytes to read.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p cursor or its reader is NULL, or
 *                                   @p destination is NULL with a nonzero
 *                                   @p length.
 * @retval BFSL_ERR_TRUNCATED        @p length exceeds the remaining length.
 * @retval BFSL_ERR_TOO_LARGE        @p length does not fit in `size_t`.
 *
 * Errors from bfsl_reader_read() are propagated, including ::BFSL_EOF if the data
 * is now shorter than when the cursor was initialized. On failure the position is
 * unchanged, but @p destination may have been partly written.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_read_bytes(bfsl_cursor* cursor, void* destination, uint64_t length); 

/**
 * @brief Advances the cursor without reading data.
 *
 * @param[in,out] cursor Cursor to advance.
 * @param[in]     length Number of bytes to skip. May be 0.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p cursor is NULL.
 * @retval BFSL_ERR_TRUNCATED        @p length exceeds the remaining length; the
 *                                   position is unchanged.
 *
 * @pre @p cursor was initialized with bfsl_cursor_init().
 */
bfsl_status bfsl_cursor_skip(bfsl_cursor* cursor, uint64_t length);


/**
 * @brief Returns the number of bytes between the position and the end.
 *
 * @param[in] cursor Cursor to query. Not modified. May be NULL.
 *
 * @return ::bfsl_cursor::total_len minus ::bfsl_cursor::pos, or 0 if @p cursor is
 *         NULL or the position is past the end.
 */
uint64_t bfsl_cursor_remaining(bfsl_cursor* cursor);

/**
 * @brief Reads bytes at the current cursor position without advancing it.
 *
 * @param[in]  cursor Cursor to read from. Must not be NULL.
 * @param[out] dest   Destination buffer. Must not be NULL when @p length > 0.
 * @param[in]  length Number of bytes to inspect.
 *
 * @retval BFSL_OK                   Bytes were copied into @p dest.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p cursor or its reader is NULL, or @p dest
 *                                   is NULL with nonzero @p length.
 * @retval BFSL_ERR_TRUNCATED        Not enough data remains in the reader.
 * @retval BFSL_ERR_TOO_LARGE        @p length exceeds `size_t`.
 *
 * @see bfsl_cursor_read_bytes(), bfsl_cursor_remaining()
 */
bfsl_status bfsl_cursor_peek(const bfsl_cursor* cursor, void* dest, uint64_t length);

#endif // BFSL_CURSOR_H
