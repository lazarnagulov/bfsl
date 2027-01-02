#include <bfsl/bytes.h>
#include <string.h>

bool bfsl_bytes_equals(const bfsl_vec* vec, const uint8_t* expected, size_t expected_len) {
    if (vec == NULL) return expected_len == 0;
    if (vec->count != expected_len) return false;
    if (expected_len == 0) return true;
    if (vec->items == NULL || expected == NULL) return false;
    return memcmp(vec->items, expected, expected_len) == 0;
}