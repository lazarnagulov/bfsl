#include "unity.h"
#include "unit/test_bitfield.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();
    run_bitfield_tests();
    return UNITY_END();
}