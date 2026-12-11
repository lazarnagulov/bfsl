/**
 * @file
 * @brief Caller-owned record describing a diagnostic.
 *
 * @par Thread safety
 * No guarantee is specified; the functions write the record without
 * synchronization.
 */

#ifndef BFSL_DIAG_H
#define BFSL_DIAG_H

#include <bfsl/status.h>
#include <stdint.h>

/**
 * @brief Diagnostic record.
 *
 * The record does not copy or free the strings it points to.
 *
 * @see bfsl_diag_reset(), bfsl_diag_set()
 */
typedef struct {
    /**
     * @brief Status associated with the diagnostic.
     */
    bfsl_status status;
    /**
     * @brief Offset associated with the diagnostic.
     */
    uint64_t offset;     
    /**
     * @brief Borrowed field name, or NULL.
     */
    const char* field;
    /**
     * @brief Borrowed message text, or NULL.
     */
    const char* message;
} bfsl_diag;

/**
 * @brief Resets a diagnostic record to an empty success state.
 *
 * @param[out] diag Record to reset. If NULL, nothing happens.
 *
 * @post For a non-NULL @p diag: status is ::BFSL_OK, offset is 0, and field and
 *       message are NULL. Previously referenced strings are not freed.
 */
void bfsl_diag_reset(bfsl_diag* diag);

/**
 * @brief Stores values in a diagnostic record, replacing its contents.
 *
 * @param[out] diag    Record to fill. If NULL, nothing happens.
 * @param[in]  status  Status to store.
 * @param[in]  offset  Offset to store.
 * @param[in]  field   String pointer to store. May be NULL.
 * @param[in]  message String pointer to store. May be NULL.
 *
 * @pre @p field and @p message, if not NULL, remain valid for as long as they are
 *      accessed through @p diag.
 *
 * @see bfsl_diag_reset()
 */
void bfsl_diag_set(
    bfsl_diag* diag,
    bfsl_status status,
    uint64_t offset,
    const char* field,
    const char* message
);

#endif // BFSL_DIAG_H