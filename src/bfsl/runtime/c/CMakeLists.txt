cmake_minimum_required(VERSION 3.20)

project(bfsl-c-runtime VERSION 0.2.0 LANGUAGES C)

add_library(bfsl-c-runtime STATIC
    src/status.c
    src/reader.c
    src/cursor.c
    src/bitfield.c
    src/bytes.c
    src/diag.c
    src/vec.c
    src/crc32.c
)

if(WIN32)
    target_sources(bfsl-c-runtime PRIVATE
        src/reader_windows.c
    )
else()
    target_compile_definitions(bfsl-c-runtime PRIVATE
        _POSIX_C_SOURCE=200809L
    )
    target_sources(bfsl-c-runtime PRIVATE
        src/reader_posix.c
    )
endif()

add_library(bfsl::runtime ALIAS bfsl-c-runtime)

target_include_directories(bfsl-c-runtime
    PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:include>
)

target_compile_features(bfsl-c-runtime
    PUBLIC
        c_std_17
)

if(MSVC)
    target_compile_options(bfsl-c-runtime PRIVATE /W4 /WX)
else()
    target_compile_options(bfsl-c-runtime PRIVATE
        -Wall
        -Wextra
        -Wpedantic
        -Wconversion
        -Wshadow
        -Wstrict-prototypes
        -Wmissing-prototypes
        -Wformat=2
    )
endif()

if(BFSL_RUNTIME_BUILD_TESTS)
    enable_testing()
    add_subdirectory(tests)
endif()