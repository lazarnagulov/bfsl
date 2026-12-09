#include <bfsl/bitfield.h>

static uint64_t bfsl_bitfield__mask_width(uint8_t width) {
    if (width == 0) return 0;
    if (width >= 64) return ~UINT64_C(0);
    return (UINT64_C(1) << width) - UINT64_C(1);
}

bool bfsl_extract_bits(
    uint64_t raw,
    uint8_t storage_bits,
    uint8_t bit_offset,
    uint8_t width,
    bfsl_bit_order bit_order,
    uint64_t* out
) {
    if (!out || width == 0 || width > 64 || storage_bits == 0 || storage_bits > 64)
        return false;

    if (width > storage_bits || bit_offset > storage_bits - width)
        return false;
    
    uint64_t storage_val = raw & bfsl_bitfield__mask_width(storage_bits);
    uint8_t shift_right = bit_order == BFSL_BIT_ORDER_LSB
        ? bit_offset
        : (uint8_t)(storage_bits - bit_offset - width);

    *out = (storage_val >> shift_right) & bfsl_bitfield__mask_width(width);
    return true;
}

int64_t bfsl_sign_extend(uint64_t value, uint8_t width) {
    if (width == 0 || width >= 64) return (int64_t)value;
    uint64_t mask = bfsl_bitfield__mask_width(width);
    uint64_t v = value & mask;
    uint64_t sign_bit = UINT64_C(1) << (width - 1u);
    if ((v & sign_bit) != 0) v |= ~mask;
    return (int64_t)v;
}