function(add_complex_shaper_test target prefix)
  add_executable(${target}
    ComplexShaperTest.cpp
    ${REPO_ROOT}/lib/EpdFont/ComplexShaper.cpp
    ${REPO_ROOT}/lib/Utf8/Utf8.cpp
    ${OT_SHAPER_SOURCES}
  )

  target_include_directories(${target} PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/stubs
    ${REPO_ROOT}/lib/EpdFont
    ${REPO_ROOT}/lib/Memory
    ${OT_SHAPER_INCLUDE_DIR}
    ${REPO_ROOT}/lib/Utf8
  )

  target_compile_definitions(${target} PRIVATE
    SHAPING_FIXTURE_DIR="${CMAKE_CURRENT_SOURCE_DIR}/data"
    CROSSPOINT_TEST=1
  )
  target_compile_options(${target} PRIVATE -fno-exceptions -fno-rtti)

  target_link_libraries(${target} PRIVATE
    crosspoint_test_common
    GTest::gtest_main
  )

  gtest_discover_tests(${target} TEST_PREFIX "${prefix}")
endfunction()

add_complex_shaper_test(ComplexShaperTest "C3.")
add_complex_shaper_test(ComplexShaperPsramTest "PSRAM.")
target_compile_definitions(ComplexShaperPsramTest PRIVATE BOARD_HAS_PSRAM)

add_executable(ComplexShaperPsramAdmissionTest
  PsramAdmissionTest.cpp
  ${REPO_ROOT}/lib/EpdFont/ComplexShaper.cpp
  ${REPO_ROOT}/lib/Utf8/Utf8.cpp
  ${OT_SHAPER_SOURCES}
)
target_include_directories(ComplexShaperPsramAdmissionTest PRIVATE
  ${CMAKE_CURRENT_SOURCE_DIR}/stubs
  ${REPO_ROOT}/lib/EpdFont
  ${REPO_ROOT}/lib/Memory
  ${OT_SHAPER_INCLUDE_DIR}
  ${REPO_ROOT}/lib/Utf8
)
target_compile_definitions(ComplexShaperPsramAdmissionTest PRIVATE BOARD_HAS_PSRAM ESP_PLATFORM)
target_compile_options(ComplexShaperPsramAdmissionTest PRIVATE -fno-exceptions -fno-rtti)
target_link_libraries(ComplexShaperPsramAdmissionTest PRIVATE crosspoint_test_common GTest::gtest_main)
gtest_discover_tests(ComplexShaperPsramAdmissionTest TEST_PREFIX "PSRAM-Admission.")
