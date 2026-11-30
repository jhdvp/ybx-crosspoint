add_executable(TtfEpdFontTest
  TtfEpdFontTest.cpp
  ${REPO_ROOT}/lib/EpdFont/TtfEpdFont.cpp
  ${REPO_ROOT}/lib/EpdFont/ComplexShaper.cpp
  ${REPO_ROOT}/lib/EpdFont/FlashBlobCache.cpp
  ${OT_SHAPER_SOURCES}
  ${REPO_ROOT}/lib/Utf8/Utf8.cpp
  ${REPO_ROOT}/freeink-sdk/libs/font/FreeInkFont/src/FontAlloc.c
)
target_include_directories(TtfEpdFontTest PRIVATE
  ${CMAKE_CURRENT_SOURCE_DIR}/stubs
  ${REPO_ROOT}/lib/EpdFont
  ${OT_SHAPER_INCLUDE_DIR}
  ${REPO_ROOT}/lib/Utf8
  ${REPO_ROOT}/freeink-sdk/libs/font/FreeInkFont/include
)
target_compile_definitions(TtfEpdFontTest PRIVATE BOARD_HAS_PSRAM)
target_compile_options(TtfEpdFontTest PRIVATE -fno-exceptions)
target_link_libraries(TtfEpdFontTest PRIVATE crosspoint_test_common GTest::gtest_main)
gtest_discover_tests(TtfEpdFontTest)
