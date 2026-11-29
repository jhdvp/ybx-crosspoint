#pragma once

#include <Font.h>

#include <cstddef>
#include <cstdint>

namespace freeink::font {

class FtFont {
 public:
  using GlyphId = uint32_t;
  using ReadFn = unsigned long (*)(void*, unsigned long, unsigned char*, unsigned long);

  struct GlyphMetrics {
    int32_t advance26_6 = 0;
    int16_t left = 0;
    int16_t top = 0;
    uint16_t width = 0;
    uint16_t height = 0;
  };

  struct LineMetrics {
    int32_t ascender26_6 = 0;
    int32_t descender26_6 = 0;
    int32_t height26_6 = 0;
  };

  enum class HintingMode { Auto };

  struct RenderOptions {
    HintingMode hinting = HintingMode::Auto;
    bool stemDarkening = false;
  };

  static inline int initCalls = 0;
  static inline int deinitCalls = 0;
  static inline int notReadyGlyphQueries = 0;
  static inline void (*rasterizeHook)() = nullptr;

  static void resetStats() {
    initCalls = 0;
    deinitCalls = 0;
    notReadyGlyphQueries = 0;
    rasterizeHook = nullptr;
  }

  FtFont() = default;
  ~FtFont() { deinit(); }
  FtFont(const FtFont&) = delete;
  FtFont& operator=(const FtFont&) = delete;

  bool init(const uint8_t*, uint32_t, uint16_t, int = 400, bool = false) {
    everInitialized_ = true;
    ready_ = true;
    ++initCalls;
    return true;
  }

  bool initStream(ReadFn, void*, unsigned long, uint16_t sizePx, int weight = 400, bool italic = false) {
    return init(nullptr, 0, sizePx, weight, italic);
  }

  bool ready() const { return ready_; }

  void deinit() {
    if (everInitialized_) ++deinitCalls;
    ready_ = false;
  }

  bool setRenderOptions(const RenderOptions&) { return true; }
  void setGposByteBudget(size_t) {}
  void setGsubByteBudget(size_t) {}
  void releaseLigatureTable() {}

  bool hasGlyph(const uint32_t codepoint) const { return ready_ && codepoint != 0 && codepoint < 0xFB00; }

  GlyphId glyphId(const uint32_t codepoint) const {
    if (!ready_) {
      ++notReadyGlyphQueries;
      return 0;
    }
    return codepoint != 0 && codepoint < 0xFB00 ? codepoint : 0;
  }

  bool lineMetrics26_6(uint32_t, LineMetrics& out) {
    if (!ready_) return false;
    out = {8 * 64, -2 * 64, 10 * 64};
    return true;
  }

  int16_t ascent(uint16_t) { return 8; }
  int16_t lineHeight(uint16_t) { return 10; }

  bool metricsGlyph26_6(GlyphId, uint32_t, GlyphMetrics& out) {
    if (!ready_) return false;
    out.advance26_6 = 10 * 64;
    out.top = 8;
    out.width = 1;
    out.height = 1;
    return true;
  }

  const GlyphBitmap* rasterizeGlyph26_6(GlyphId, uint32_t) {
    if (!ready_) return nullptr;
    if (rasterizeHook) {
      const auto hook = rasterizeHook;
      rasterizeHook = nullptr;
      hook();
    }
    static const uint8_t pixel[1] = {0xFF};
    static const GlyphBitmap bitmap{pixel, 1, 1, 0, -1, 1};
    return &bitmap;
  }

  int32_t kerning26_6(uint32_t, uint32_t, uint32_t) { return 0; }
  uint32_t ligatureGlyphId(const uint32_t*, unsigned) { return 0; }

 private:
  bool everInitialized_ = false;
  bool ready_ = false;
};

}  // namespace freeink::font
