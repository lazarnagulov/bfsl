#ifndef BFSL_CRC32_H
#define BFSL_CRC32_H

#include <bfsl/reader.h>
#include <stdint.h>

uint32_t bfsl_crc32_init(void);
uint32_t bfsl_crc32_update(uint32_t state, const void* data, size_t length);
uint32_t bfsl_crc32_finalize(uint32_t state);
bfsl_status bfsl_crc32_reader_range(
    bfsl_reader* reader,
    uint64_t offset,
    uint64_t length,
    uint32_t* out_crc
);

#endif // BFSL_CRC32_H