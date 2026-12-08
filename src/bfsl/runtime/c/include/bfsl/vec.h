#ifndef BFSL_VEC_H
#define BFSL_VEC_H

#include <bfsl/reader.h>

#include <stdbool.h>

typedef struct {
    void* items;
    size_t count;
    size_t capacity;
    size_t elem_size;
} bfsl_vec;

typedef void (*bfsl_vec_elem_free_fn)(void* elem);

void bfsl_vec_init(bfsl_vec* vec, size_t elem_size);
bfsl_status bfsl_vec_reserve(bfsl_vec* vec, size_t min_capacity);
bool bfsl_vec_push(bfsl_vec* vec, const void* elem);
void* bfsl_vec_at(bfsl_vec* vec, size_t index);
void bfsl_vec_clear(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free);
void bfsl_vec_free(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free);

#endif