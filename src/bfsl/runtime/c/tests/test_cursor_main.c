#include "unity.h"
#include "unit/test_cursor.h"

void setUp(void) {}
void tearDown(void) {}

int main(void) {
    UNITY_BEGIN();
    run_cursor_tests();
    return UNITY_END();
}