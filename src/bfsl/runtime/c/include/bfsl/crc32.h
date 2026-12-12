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
 * The whole range is loaded into a temporary heap buffer, which is freed before
 * the function returns. Memory use therefore grows with @p length.
 *
 * @param[in]  reader  Open reader.
 * @param[in]  offset  Start of the range, in bytes.
 * @param[in]  length  Length of the range, in bytes. If 0, the reader is not
 *                     accessed and @p offset is not checked.
 * @param[out] out_crc Receives the final checksum on success. After a failure its
 *                     value is not meaningful.
 *
 * @retval BFSL_OK                   Success.
 * @retval BFSL_EOF                  The range extends past the end of the data.
 * @retval BFSL_ERR_INVALID_ARGUMENT @p reader or @p out_crc is NULL.
 * @retval BFSL_ERR_OUT_OF_MEMORY    The temporary buffer could not be allocated.
 * @retval BFSL_ERR_TRUNCATED        Fewer than @p length bytes were returned
 *                                   without a read error.
 *
 * Other errors from bfsl_reader_read() are propagated.
 *
 * @pre @p length does not exceed SIZE_MAX. Larger values are not checked.
 *
 * @see bfsl_reader_read()
 */
bfsl_status bfsl_crc32_reader_range(
    bfsl_reader* reader,
    uint64_t offset,
    uint64_t length,
    uint32_t* out_crc
);

#endif // BFSL_CRC32_H