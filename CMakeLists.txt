cmake_minimum_required(VERSION 3.20)

project(bfsl-c-workspace VERSION 0.2.0 LANGUAGES C)

option(BFSL_BUILD_TESTS "Build C runtime and E2E tests" ON)

if(BFSL_BUILD_TESTS)
    enable_testing()
    set(BFSL_RUNTIME_BUILD_TESTS ON CACHE BOOL "" FORCE)
endif()

add_subdirectory(src/bfsl/runtime/c)

# add_subdirectory(tests/c_e2e)