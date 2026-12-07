add_executable(bfsl-c-runtime-tests
    test_main.c
    unit/test_reader.c
)

target_link_libraries(bfsl-c-runtime-tests
    PRIVATE
        bfsl-c-runtime
        unity
)

target_include_directories(bfsl-c-runtime-tests
    PUBLIC
        ${CMAKE_CURRENT_SOURCE_DIR}/include
)

target_compile_definitions(bfsl-c-runtime-tests
    PRIVATE
        BFSL_TEST_DATA_DIR="$<TARGET_FILE_DIR:bfsl-c-runtime-tests>/data"
)

add_custom_command(
    TARGET bfsl-c-runtime-tests
    POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
        "${CMAKE_CURRENT_SOURCE_DIR}/data"
        "$<TARGET_FILE_DIR:bfsl-c-runtime-tests>/data"
)

add_test(
    NAME bfsl-c-runtime
    COMMAND bfsl-c-runtime-tests
)