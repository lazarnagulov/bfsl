#ifndef BFSL_BITFIELD_H
#define BFSL_BITFIELD_H

#include <stdbool.h>
#include <stdint.h>


typedef enum {
    BFSL_BIT_ORDER_LSB,
    BFSL_BIT_ORDER_MSB,
} bfsl_bit_order;

bool bfsl_extract_bits(
    uint64_t raw,
    uint8_t storage_bits,
    uint8_t bit_offset,
    uint8_t width,
    bfsl_bit_order bit_order,
    uint64_t* out
);

int64_t bfsl_sign_extend(uint64_t value, uint8_t width);

#endif // BFSL_BITFIELD_H