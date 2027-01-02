/**
 * @file
 * @brief Byte-sequence comparison helpers for BFSL vectors.
 */
#ifndef BFSL_BYTES_H
#define BFSL_BYTES_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <bfsl/vec.h>

/**
 * @brief Compares the contents of a vector with an expected byte sequence.
 *
 * @param[in] vec          Vector to compare. May be NULL only if
 *                         @p expected_len is 0.
 * @param[in] expected     Expected byte buffer. May be NULL if
 *                         @p expected_len is 0.
 * @param[in] expected_len Expected length in bytes.
 *
 * @retval true  @p vec contains the exact @p expected_len bytes from @p expected.
 * @retval false Lengths differ, buffers do not match, or required storage is NULL.
 *
 * @see bfsl_vec_at()
 */
bool bfsl_bytes_equals(const bfsl_vec* vec, const uint8_t* expected, size_t expected_len);

#endif // BFSL_BYTES_H