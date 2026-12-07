cmake_minimum_required(VERSION 3.20)

project(bfsl-c-workspace VERSION 0.2.0 LANGUAGES C)

set(CMAKE_C_STANDARD 17)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(BFSL_RUNTIME_BUILD_TESTS "Build C runtime and E2E tests" ON)

if(BFSL_RUNTIME_BUILD_TESTS)
    enable_testing()
    set(BFSL_RUNTIME_BUILD_TESTS ON CACHE BOOL "" FORCE)
    add_subdirectory(
        ${CMAKE_SOURCE_DIR}/src/bfsl/runtime/c/thirdparty/unity
        ${CMAKE_BINARY_DIR}/unity
    )
endif()

add_subdirectory(src/bfsl/runtime/c)

# add_subdirectory(tests/c_e2e)