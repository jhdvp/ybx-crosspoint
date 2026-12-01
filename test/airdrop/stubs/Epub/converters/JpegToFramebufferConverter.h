#pragma once

#include <cstdint>
#include <string>

#include "HalStorage.h"

#ifndef AIRDROP_TEST_IMAGE_DIMENSIONS_DEFINED
#define AIRDROP_TEST_IMAGE_DIMENSIONS_DEFINED
struct ImageDimensions {
  int16_t width;
  int16_t height;
};
#endif

class JpegToFramebufferConverter {
 public:
  static bool getDimensionsStatic(const std::string&, ImageDimensions& out) {
    ++fake::jpegDimensionCalls;
    if (!fake::jpegDimensionsValid) return false;
    out = {fake::jpegWidth, fake::jpegHeight};
    return true;
  }
};
