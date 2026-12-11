/**
 * @file
 * @brief Bit-field extraction and sign extension.
 *
 * The functions use no shared state.
 */
#ifndef BFSL_BITFIELD_H
#define BFSL_BITFIELD_H

#include <stdbool.h>
#include <stdint.h>

/**
 * @brief Convention used to count a bit offset within a storage word.
 *
 * @see bfsl_extract_bits()
 */
typedef enum {
    /**
     * @brief Offset 0 is the least significant bit of the storage word.
     */
    BFSL_BIT_ORDER_LSB,
    /**
     * @brief Offset 0 is the most significant bit of the storage word.
     */
    BFSL_BIT_ORDER_MSB,
} bfsl_bit_order;


/**
 * @brief Extracts an unsigned bit field from a storage word.
 *
 * Only the low @p storage_bits bits of @p raw are considered.
 *
 * @param[in]  raw          Value containing the storage word.
 * @param[in]  storage_bits Width of the storage word, 1 to 64.
 * @param[in]  bit_offset   Position of the field, counted as @p bit_order defines.
 * @param[in]  width        Width of the field, 1 to @p storage_bits.
 * @param[in]  bit_order    Offset convention. Any value other than
 *                          ::BFSL_BIT_ORDER_LSB is treated as
 *                          ::BFSL_BIT_ORDER_MSB.
 * @param[out] out          Receives the field, right-aligned and zero-extended.
 *
 * @retval true  The field was stored in @p out.
 * @retval false @p out is NULL, a width is out of range, or the field does not
 *               fit in the storage word. @p out is not modified.
 *
 * @par Example
 * @code{.c}
 * uint64_t v = 0;
 * bfsl_extract_bits(0xABCD, 16, 0, 4, BFSL_BIT_ORDER_LSB, &v);   // v == 0xD
 * bfsl_extract_bits(0xABCD, 16, 0, 4, BFSL_BIT_ORDER_MSB, &v);   // v == 0xA
 * int64_t s = bfsl_sign_extend(v, 4);                            // s == -6
 * @endcode
 *
 * @see bfsl_sign_extend()
 */
bool bfsl_extract_bits(
    uint64_t raw,
    uint8_t storage_bits,
    uint8_t bit_offset,
    uint8_t width,
    bfsl_bit_order bit_order,
    uint64_t* out
);

/**
 * @brief Interprets the low bits of a value as a two's-complement signed integer.
 *
 * @param[in] value Value whose low @p width bits form the signed field. Higher
 *                  bits are ignored when @p width is 1 to 63.
 * @param[in] width Field width in bits.
 *
 * @return The sign-extended field. If @p width is 0 or at least 64, @p value
 *         converted to `int64_t` without masking. 
 *
 * @see bfsl_extract_bits()
 */
int64_t bfsl_sign_extend(uint64_t value, uint8_t width);

#endif // BFSL_BITFIELD_H