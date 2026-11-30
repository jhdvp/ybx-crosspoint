"""Run with python3 test/test_clipping_highlight_planes.py (requires a host C++ compiler)."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/activities/reader/EpubReaderActivity.cpp").read_text()
fill = "const auto fillHighlight =" + source.split("const auto fillHighlight =", 1)[1].split("\n  uint16_t pageWordIndex", 1)[0]
render = "auto renderGrayscalePass =" + source.split("auto renderGrayscalePass =", 1)[1].split("\n\n  if (pageHasImagesNeedingDecode)", 1)[0]
pair_condition = "grayPlanes && " + source.split("if (grayPlanes && ", 1)[1].split(") {", 1)[0]

for eego in (0, 1):
    harness = r'''
#include <cassert>
#include <memory>
#define FREEINK_DEVICE_EEGO_A4 __EEGO__
struct BoardConfig {
  static inline bool a4 = false;
  static bool isEegoA4() { return a4; }
};
enum class Color { LightGray };
struct GfxRenderer {
  enum RenderMode { BW, GRAYSCALE_LSB, GRAYSCALE_MSB };
  RenderMode mode = BW;
  unsigned dots = 0, ditherRects = 0;
  RenderMode getRenderMode() const { return mode; }
  void drawPixel(int x, int y, bool state) {
    assert((x & 1) == 0 && (y & 1) == 0 && !state);
    ++dots;
  }
  void fillRectDither(int, int, int, int, Color) { ++ditherRects; }
};
int main() {
#if FREEINK_DEVICE_EEGO_A4
  constexpr bool compiledA4 = true;
#else
  constexpr bool compiledA4 = false;
#endif
  // The runtime stub deliberately opposes the capability. Production snippets
  // must follow the build flag, not BoardConfig::ACTIVE.
  BoardConfig::a4 = !compiledA4;
  GfxRenderer renderer;
''' + fill + r'''
  for (auto mode : {GfxRenderer::BW, GfxRenderer::GRAYSCALE_LSB, GfxRenderer::GRAYSCALE_MSB}) {
    renderer.mode = mode;
    renderer.dots = renderer.ditherRects = 0;
    fillHighlight(1, 1, 4, 4);
    assert(renderer.dots == (compiledA4 && mode == GfxRenderer::GRAYSCALE_MSB ? 4u : 0u));
    assert(renderer.ditherRects == (!compiledA4 || mode == GfxRenderer::BW ? 1u : 0u));
  }
  int order = 0;
  struct Page {
    int& order;
    bool images = false;
    bool hasImages() const { return images; }
    void render(GfxRenderer&, int, int, int) { ++order; }
    void renderImages(GfxRenderer&, int, int, int) { ++order; }
  };
  auto page = std::make_unique<Page>(order);
  bool grayPlanes = true;
  [[maybe_unused]] bool drewClippingHighlights = true;
  auto usePairedPass = [&] { return ''' + pair_condition + r'''; };
  assert(usePairedPass() == (!compiledA4 || !drewClippingHighlights));
  drewClippingHighlights = false;
  assert(usePairedPass());
  page->images = true;
  assert(!usePairedPass());
  page->images = false;
  grayPlanes = false;
  assert(!usePairedPass());
  grayPlanes = true;
  const int fontId = 0, orientedMarginTop = 0, orientedMarginLeft = 0;
  const bool absoluteImageGrayscale = false;
  bool needsTextGrayscale = true;
  [[maybe_unused]] auto drawClippingHighlights = [&](Page&, int, int, int) { ++order; };
  auto renderStatusBar = [&] { ++order; };
''' + render + r'''
  renderGrayscalePass();
  assert(order == (compiledA4 ? 3 : 1));
  order = 0;
  needsTextGrayscale = false;
  renderGrayscalePass();
  assert(order == (compiledA4 ? 3 : 1));
}
'''
    harness = harness.replace("__EEGO__", str(eego))
    with tempfile.TemporaryDirectory() as directory:
        cpp = Path(directory) / "highlight.cpp"
        executable = Path(directory) / "highlight"
        cpp.write_text(harness)
        subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(cpp), "-o", str(executable)], check=True)
        subprocess.run([str(executable)], check=True)

print("Clipping highlight plane regression checks passed")
