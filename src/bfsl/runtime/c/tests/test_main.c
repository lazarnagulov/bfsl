#include "unity.h"

#include "unit/test_reader.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();

    run_reader_tests();

    return UNITY_END();
}