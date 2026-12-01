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

class PngToFramebufferConverter {
 public:
  static bool getDimensionsStatic(const std::string&, ImageDimensions& out) {
    ++fake::pngDimensionCalls;
    if (!fake::pngDimensionsValid) return false;
    out = {fake::pngWidth, fake::pngHeight};
    return true;
  }
};
