#pragma once

#include <cstdint>

#include "HalStorage.h"

enum class BmpReaderError : uint8_t { Ok, FileInvalid, BadDimensions };

class Bitmap {
 public:
  explicit Bitmap(HalFile&, bool dithering = false, bool = false) : dithering(dithering) {}

  BmpReaderError parseHeaders() {
    ++fake::bitmapParseCalls;
    fake::lastBitmapDithering = dithering;
    if (!fake::bitmapValid) return BmpReaderError::FileInvalid;
    width = fake::bitmapWidth;
    height = fake::bitmapHeight;
    return BmpReaderError::Ok;
  }

  int getWidth() const { return width; }
  int getHeight() const { return height; }

 private:
  bool dithering;
  int width = 0;
  int height = 0;
};
