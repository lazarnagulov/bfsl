/**
 * @file
 * @brief Growable array of fixed-size elements.
 *
 * Except for the optional callback, these functions do not check pointer
 * arguments for NULL.
 *
 * @par Thread safety
 * No guarantee is specified; the vector is accessed without synchronization.
 *
 * @par Example
 * A vector that owns heap strings (also include <stdlib.h>):
 * @code{.c}
 * static void free_string(void* elem) {
 *     free(*(char**)elem);            // elem points to the stored char*
 * }
 *
 * static void demo(void) {
 *     bfsl_vec v;
 *     bfsl_vec_init(&v, sizeof(char*));
 *
 *     char* s = calloc(16, 1);
 *     if (s != NULL && !bfsl_vec_push(&v, &s))
 *         free(s);                    // still owned by the caller on failure
 *
 *     bfsl_vec_free(&v, free_string);
 * }
 * @endcode
 */
#ifndef BFSL_VEC_H
#define BFSL_VEC_H

#include <stddef.h> 
#include <bfsl/reader.h>

#include <stdbool.h>

/**
 * @brief Vector state. The caller provides the storage of this structure.
 *
 * Treat the members as read-only and manage them through the `bfsl_vec_*`
 * functions.
 */
typedef struct {
    /**
     * @brief Heap buffer owned by the vector, or NULL if none is allocated.
     */
    void* items;
    /**
     * @brief Number of elements stored.
     */
    size_t count;
    /**
     * @brief Number of elements the buffer can hold.
     */
    size_t capacity;
    /**
     * @brief Size of one element in bytes.
     */
    size_t elem_size;
} bfsl_vec;

/**
 * @brief Callback that releases resources owned by one element.
 *
 * @param[in,out] elem Pointer to the element inside the vector's buffer. Do not
 *                     free this pointer itself.
 *
 * @see bfsl_vec_clear(), bfsl_vec_free()
 */
typedef void (*bfsl_vec_elem_free_fn)(void* elem);

/**
 * @brief Initializes an empty vector without allocating memory.
 *
 * @param[out] vec       Vector to initialize. Must not be NULL.
 * @param[in]  elem_size Size of one element in bytes. Must be nonzero if elements
 *                       will be pushed.
 *
 * @warning Initializing a vector that owns a buffer leaks that buffer.
 *
 * @see bfsl_vec_free()
 */
void bfsl_vec_init(bfsl_vec* vec, size_t elem_size);

/**
 * @brief Ensures that the vector can hold at least a given number of elements.
 *
 * @param[in,out] vec          Initialized vector.
 * @param[in]     min_capacity Required capacity, in elements.
 *
 * @retval BFSL_OK                   The capacity is sufficient.
 * @retval BFSL_ERR_INVALID_ARGUMENT Growth is needed and the element size is 0.
 * @retval BFSL_ERR_TOO_LARGE        The byte size would overflow `size_t`.
 * @retval BFSL_ERR_OUT_OF_MEMORY    Reallocation failed.
 *
 * On failure the vector is unchanged. Growth may move the buffer, which
 * invalidates pointers previously returned by bfsl_vec_at().
 */
bfsl_status bfsl_vec_reserve(bfsl_vec* vec, size_t min_capacity);

/**
 * @brief Appends a byte-wise copy of an element, growing the buffer if needed.
 *
 * @param[in,out] vec  Initialized vector with a nonzero element size.
 * @param[in]     elem Element to copy. Must not be NULL.
 *
 * @retval true  The element was appended.
 * @retval false The buffer could not grow; the vector is unchanged.
 *
 * The copy is shallow. Growth invalidates pointers previously returned by
 * bfsl_vec_at().
 *
 * @pre @p elem does not point into the vector's own buffer, which may be
 *      reallocated before the copy.
 *
 * @see bfsl_vec_reserve()
 */
bool bfsl_vec_push(bfsl_vec* vec, const void* elem);

/**
 * @brief Returns a pointer to the element at a given index.
 *
 * @param[in] vec   Initialized vector.
 * @param[in] index Zero-based element index.
 *
 * @return Pointer into the vector's buffer, or NULL if @p index is not less than
 *         the element count. The vector keeps ownership. The pointer is
 *         invalidated by buffer growth or bfsl_vec_free().
 */
void* bfsl_vec_at(bfsl_vec* vec, size_t index);

/**
 * @brief Removes all elements but keeps the allocated buffer.
 *
 * @param[in,out] vec       Initialized vector.
 * @param[in]     elem_free Called once per element in index order. May be NULL.
 *
 * @post The element count is 0; capacity and element size are unchanged.
 *
 * @see bfsl_vec_free()
 */
void bfsl_vec_clear(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free);

/**
 * @brief Releases all elements and the vector's buffer.
 *
 * The ::bfsl_vec structure itself is not freed.
 *
 * @param[in,out] vec       Initialized vector.
 * @param[in]     elem_free Called once per element in index order. May be NULL.
 *
 * @post All members are zero or NULL, including the element size. Call
 *       bfsl_vec_init() before using the vector again.
 *
 * @see bfsl_vec_clear()
 */
void bfsl_vec_free(bfsl_vec* vec, bfsl_vec_elem_free_fn elem_free);

#endif