#ifndef BFSL_DIAG_H
#define BFSL_DIAG_H

#include <bfsl/status.h>
#include <stdint.h>

typedef struct {
    bfsl_status status;
    uint64_t offset;      
    const char* field;
    const char* message;
} bfsl_diag;

void bfsl_diag_reset(bfsl_diag* diag);
void bfsl_diag_set(
    bfsl_diag* diag,
    bfsl_status status,
    uint64_t offset,
    const char* field,
    const char* message
);

#endif // BFSL_DIAG_H