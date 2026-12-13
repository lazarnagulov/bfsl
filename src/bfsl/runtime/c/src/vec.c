#include <bfsl/vec.h>

#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BFSL_VEC_DEFAULT_CAPACITY 4

void bfsl_vec_init(bfsl_vec* vec, size_t elem_size) {
    vec->items = NULL;
    vec->count = 0;
    vec->capacity = 0;
    vec->elem_size = elem_size;
}

bfsl_status bfsl_vec_reserve(bfsl_vec* vec, size_t min_capacity) {
    if (min_capacity <= vec->capacity) return BFSL_OK;
    if (vec->elem_size == 0) return BFSL_ERR_INVALID_ARGUMENT;
    if (min_capacity > SIZE_MAX / vec->elem_size) return BFSL_ERR_TOO_LARGE;

    void* items = realloc(vec->items, min_capacity * vec->elem_size);
    if (items == NULL) return BFSL_ERR_OUT_OF_MEMORY;

    vec->items = items;
    vec->capacity = min_capacity;

    return BFSL_OK;
}

bool bfsl_vec_push(bfsl_vec* vec, const void* elem) {
    if (vec == NULL || elem == NULL || vec->elem_size == 0)
        return false;
    if (vec->count == vec->capacity) {
        size_t new_capacity = vec->capacity == 0
            ? BFSL_VEC_DEFAULT_CAPACITY
            : vec->capacity * 2;

        if (new_capacity < vec->capacity || new_capacity > SIZE_MAX / vec->elem_size)
            return false;

        if (bfsl_vec_reserve(vec, new_capacity) != BFSL_OK) return false;
    }

    void* destination = (uint8_t*)vec->items + vec->count * vec->elem_size;
    memcpy(destination, elem, vec->elem_size);
    ++vec->count;

    return true;
}

void* bfsl_vec_at(bfsl_vec* vec, size_t index) {
    if (index >= vec->count) return NULL;
    return (uint8_t*)vec->items + index * vec->elem_size;
}

void bfsl_vec_clear(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free) {
    if (elem_free != NULL) {
        for (size_t i = 0; i < vec->count; ++i) {
            elem_free((uint8_t*)vec->items + i * vec->elem_size);
        }
    }
    vec->count = 0;
}

void bfsl_vec_free(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free) {
    bfsl_vec_clear(vec, elem_free);

    free(vec->items);

    vec->items = NULL;
    vec->count = 0;
    vec->capacity = 0;
    vec->elem_size = 0;
}