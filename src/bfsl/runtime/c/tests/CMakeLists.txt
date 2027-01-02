set(BFSL_RUNTIME_SRC_DIR "${PROJECT_SOURCE_DIR}/src")

function(bfsl_configure_unit_test target test_name)
    target_link_libraries(${target} PRIVATE unity)

    target_include_directories(${target} PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${PROJECT_SOURCE_DIR}/include
    )

    add_test(NAME ${test_name} COMMAND ${target})
endfunction()


add_executable(bfsl-c-runtime-reader-tests
    test_reader_main.c
    mock/reader.c
    unit/test_reader.c
)

target_link_libraries(bfsl-c-runtime-reader-tests PRIVATE
    bfsl-c-runtime
)

bfsl_configure_unit_test(
    bfsl-c-runtime-reader-tests
    bfsl-c-runtime-reader
)

target_compile_definitions(bfsl-c-runtime-reader-tests PRIVATE
    BFSL_TEST_DATA_DIR="$<TARGET_FILE_DIR:bfsl-c-runtime-reader-tests>/data"
)

add_custom_command(TARGET bfsl-c-runtime-reader-tests POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_CURRENT_SOURCE_DIR}/data"
        "$<TARGET_FILE_DIR:bfsl-c-runtime-reader-tests>/data"
)


add_executable(bfsl-c-runtime-cursor-tests
    test_cursor_main.c
    mock/reader.c
    mock/reader_seam.c
    unit/test_cursor.c
    ${BFSL_RUNTIME_SRC_DIR}/cursor.c
)

bfsl_configure_unit_test(
    bfsl-c-runtime-cursor-tests
    bfsl-c-runtime-cursor
)


add_executable(bfsl-c-runtime-crc32-tests
    test_crc32_main.c
    mock/reader.c
    mock/reader_seam.c
    unit/test_crc32.c
    ${BFSL_RUNTIME_SRC_DIR}/crc32.c
)

bfsl_configure_unit_test(
    bfsl-c-runtime-crc32-tests
    bfsl-c-runtime-crc32
)


add_executable(bfsl-c-runtime-bitfield-tests
    test_bitfield_main.c
    unit/test_bitfield.c
    ${BFSL_RUNTIME_SRC_DIR}/bitfield.c
)

bfsl_configure_unit_test(
    bfsl-c-runtime-bitfield-tests
    bfsl-c-runtime-bitfield
)

add_executable(bfsl-c-runtime-bytes-tests
    test_bytes_main.c
    unit/test_bytes.c
    ${BFSL_RUNTIME_SRC_DIR}/bytes.c
)

bfsl_configure_unit_test(
    bfsl-c-runtime-bytes-tests
    bfsl-c-runtime-bytes
)