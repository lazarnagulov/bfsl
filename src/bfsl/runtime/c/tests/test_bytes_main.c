#include "unity.h"
#include "unit/test_bytes.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();
    run_bytes_tests();
    return UNITY_END();
}