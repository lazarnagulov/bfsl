#include "unity.h"
#include "unit/test_crc32.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();
    run_crc32_tests();
    return UNITY_END();
}