/**
 * @file
 * @brief CRC-32 (reflected polynomial 0xEDB88320, initial value and final XOR
 *        0xFFFFFFFF).
 */
#ifndef BFSL_CRC32_H
#define BFSL_CRC32_H

#include <stddef.h> 
#include <bfsl/reader.h>
#include <stdint.h>

/**
 * @brief Returns the initial state for an incremental CRC-32 computation.
 *
 * @return The initial state, 0xFFFFFFFF.
 *
 * @par Example
 * @code{.c}
 * uint32_t state = bfsl_crc32_init();
 * state = bfsl_crc32_update(state, "1234", 4);
 * state = bfsl_crc32_update(state, "56789", 5);
 * uint32_t crc = bfsl_crc32_finalize(state);   // crc == 0xCBF43926
 * @endcode
 *
 * @see bfsl_crc32_update(), bfsl_crc32_finalize()
 */
uint32_t bfsl_crc32_init(void);

/**
 * @brief Adds a block of bytes to a CRC-32 state.
 *
 * @param[in] state  State from bfsl_crc32_init() or a previous update.
 * @param[in] data   Buffer of at least @p length bytes. May be NULL.
 * @param[in] length Number of bytes to process.
 *
 * @return The updated state. @p state is returned unchanged if @p data is NULL or
 *         @p length is 0; no error is reported.
 *
 * @see bfsl_crc32_finalize()
 */
uint32_t bfsl_crc32_update(uint32_t state, const void* data, size_t length);

/**
 * @brief Converts a CRC-32 state to the final checksum.
 *
 * @param[in] state State after the last update.
 *
 * @return The CRC-32 checksum.
 *
 * @see bfsl_crc32_init(), bfsl_crc32_update()
 */
uint32_t bfsl_crc32_finalize(uint32_t state);

/**
 * @brief Computes the CRC-32 of a byte range of a reader.
 *
 * The range is read in fixed-size chunks, so memory use is constant and does
 * not depend on @p length. A @p length larger than the available data fails
 * at the first read past the end of the data.
 *
 * @param[in]  reader  Open reader.
 * @param[in]  offset  Start of the range, in bytes.
 * @param[in]  length  Length of the range, in bytes. If 0, the reader is not
 *                     accessed and @p offset is not checked.
 * @param[out] out_crc Receives the final checksum on success. Unchanged on
 *                     failure.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_EOF                  The range extends past the end of the data,
 *                                   or @p offset + @p length overflows uint64_t.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader or @p out_crc is NULL.
 * @retval BFSL_ERR_TRUNCATED        Fewer bytes than requested were returned
 *                                   without a read error.
 *
 * Other errors from bfsl_reader_read() are propagated.
 *
 * @see bfsl_reader_read()
 */
bfsl_status bfsl_crc32_reader_range(
    bfsl_reader* reader,
    uint64_t offset,
    uint64_t length,
    uint32_t* out_crc
);

/**
 * @brief Computes one CRC-32 over several byte ranges of a reader.
 *
 * The result is the checksum of the ranges concatenated in array order. Ranges
 * may overlap, and need not be sorted; overlapping bytes are counted each time.
 * Each range is read in fixed-size chunks, so memory use is constant.
 *
 * Ranges are processed in order, so earlier ranges may already have been read
 * when a later one fails.
 *
 * @param[in]  reader  Open reader.
 * @param[in]  ranges  Array of @p count half-open ranges {start, end}, in bytes;
 *                     the byte at @p end is not included. A range with
 *                     @p start equal to @p end is empty: it is not read and its
 *                     offsets are not checked. May be NULL if @p count is 0.
 * @param[in]  count   Number of ranges. If 0, the reader is not accessed and the
 *                     result is the checksum of empty input (0).
 * @param[out] out_crc Receives the final checksum on success. Unchanged on
 *                     failure.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_EOF                  A range extends past the end of the data.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader or @p out_crc is NULL, @p ranges is
 *                                   NULL while @p count is not 0, or a range has
 *                                   @p end less than @p start.
 * @retval BFSL_ERR_TRUNCATED        Fewer bytes than requested were returned
 *                                   without a read error.
 *
 * Other errors from bfsl_reader_read() are propagated.
 *
 * @par Example
 * @code{.c}
 * // Checksum a 64-byte block, skipping the stored CRC at bytes 8..11.
 * const uint64_t ranges[][2] = { { 0, 8 }, { 12, 64 } };
 * uint32_t crc;
 * bfsl_status status = bfsl_crc32_reader_ranges(reader, ranges, 2, &crc);
 * @endcode
 *
 * @see bfsl_crc32_reader_range()
 */
bfsl_status bfsl_crc32_reader_ranges(
    bfsl_reader* reader,
    const uint64_t ranges[][2],
    size_t count,
    uint32_t* out_crc
);

#endif // BFSL_CRC32_H