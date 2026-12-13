#include <bfsl/diag.h>
#include <stddef.h>

void bfsl_diag_reset(bfsl_diag* diag) {
    if (!diag) return;
    diag->status = BFSL_OK;
    diag->offset = 0;
    diag->field = NULL;
    diag->message = NULL;
}

void bfsl_diag_set(
    bfsl_diag* diag,
    bfsl_status status,
    uint64_t offset,
    const char* field,
    const char* message
) {
    if (!diag) return;
    diag->status = status;
    diag->offset = offset;
    diag->field = field;
    diag->message = message;
}