function(add_css_parser_test target prefix vector_fonts)
  add_executable(${target}
    CssParserTest.cpp
    ${REPO_ROOT}/lib/Epub/Epub/css/CssParser.cpp
  )

  target_include_directories(${target} PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/stubs
    ${REPO_ROOT}/lib/EpdFont
    ${REPO_ROOT}/lib/Epub/Epub/css
    ${REPO_ROOT}/lib/AsciiText
    ${REPO_ROOT}/lib/Memory
  )
  target_compile_definitions(${target} PRIVATE CROSSPOINT_VECTOR_FONTS=${vector_fonts})

  target_link_libraries(${target} PRIVATE
    crosspoint_test_common
    GTest::gtest_main
  )
  gtest_discover_tests(${target} TEST_PREFIX "${prefix}")
endfunction()

add_css_parser_test(CssParserTest "PSRAM." 1)
add_css_parser_test(CssParserC3Test "C3." 0)
