"""Exercise the production settings persistence methods with SD and NVS fakes."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/CrossPointSettings.cpp").read_text()
header = (ROOT / "src/CrossPointSettings.h").read_text()
methods = source[source.index("void CrossPointSettings::loadPowerSettings()"):
                 source.index("void CrossPointSettings::validateFrontButtonMapping")]
default_method = "  static uint8_t defaultDoublePwrBtn()" + header.split(
    "static uint8_t defaultDoublePwrBtn()", 1)[1].split("\n  }", 1)[0] + "\n  }"
duration_method = "  uint16_t getPowerButtonDuration() const" + header.split(
    "uint16_t getPowerButtonDuration() const", 1)[1].split("\n  }", 1)[0] + "\n  }"
double_init = header.split("uint8_t doublePwrBtn = ", 1)[1].split(";", 1)[0]
publisher_fonts_init = header.split("uint8_t publisherFonts = ", 1)[1].split(";", 1)[0]
assert publisher_fonts_init == "0", "publisher fonts must remain opt-in"
double_logic = source[source.index("  const uint8_t legacyDoublePwrBtn"):
                      source.index("  if (BoardConfig::hasHomeKey()",
                                   source.index("  const uint8_t legacyDoublePwrBtn"))]
fixture = r'''
#include <HalPowerSettings.h>
#include <Preferences.h>
#include <Logging.h>
#include <cassert>
#include <mutex>
struct BoardConfig {
  enum class Board { XteinkX3, XteinkX4, XteinkX4Pro, EegoA4, Other };
  static inline Board active = Board::XteinkX4;
  static bool isX4Pro() { return active == Board::XteinkX4Pro; }
  static bool isEegoA4() { return active == Board::EegoA4; }
};
struct PowerButtonInput { static constexpr uint16_t LONG_PRESS_MS = 600; };
struct JsonVariantConst {
  struct Value {
    bool null = true;
    uint8_t value = 0;
    bool isNull() const { return null; }
    uint8_t operator|(uint8_t fallback) const { return null ? fallback : value; }
  };
  Value operator[](const char*) const { return {}; }
};
struct JsonDocument { template<class T> T as() { return {}; } };
struct CrossPointSettings {
  enum { IGNORE=0, PWR_FRONTLIGHT=1, SLEEP=1, SHORT_PWRBTN_COUNT=10, DARK=0, SLEEP_SCREEN_MODE_COUNT=8,
         QUICK_RESUME_NEVER=0, QUICK_RESUME_SLEEP_SCREEN_COUNT=2, FIT=0, NO_FILTER=0,
         SLEEP_SCREEN_COVER_MODE_COUNT=2, SLEEP_SCREEN_COVER_FILTER_COUNT=3,
         MIN_SLEEP_TIMEOUT_MINUTES=1, MAX_SLEEP_TIMEOUT_MINUTES=31 };
  struct SHORT_PWRBTN { static constexpr uint8_t SLEEP = 1; };
  uint8_t sleepTimeoutMinutes=10, shortPwrBtn=0, sleepScreen=0, quickResumeSleepScreen=0;
  uint8_t sleepScreenCoverMode=0, sleepScreenCoverFilter=0, screenInverted=0;
  uint8_t doublePwrBtn = __DOUBLE_INIT__;
  mutable std::mutex storeMutex;
  bool resaveRequested=false;
  bool sdPresent=false, legacy=false, hasTimeout=true;
  uint8_t sdTimeout=20;
  mutable unsigned sdWrites=0;
  __DEFAULT_METHOD__
  __DURATION_METHOD__
  void loadPowerSettings();
  bool saveToFile() const;
  bool loadFromFile();
  static const char* getFilePath() { return "settings"; }
  bool readDocFromFile(const char*, JsonDocument&) { return sdPresent; }
  bool fromJson(JsonVariantConst doc) {
    auto clamp = [](uint8_t val, uint8_t maxVal, uint8_t def) -> uint8_t { return val < maxVal ? val : def; };
__DOUBLE_LOGIC__
    if (hasTimeout) sleepTimeoutMinutes=sdTimeout;
    resaveRequested=legacy;
    return true;
  }
  void toJson(JsonDocument&) const {}
  bool writeDocToFile(const char*, const JsonDocument&) const { ++sdWrites; return sdPresent; }
};
'''
fixture = fixture.replace("__DOUBLE_INIT__", double_init)
fixture = fixture.replace("__DEFAULT_METHOD__", default_method)
fixture = fixture.replace("__DURATION_METHOD__", duration_method)
fixture = fixture.replace("__DOUBLE_LOGIC__", double_logic)
checks = r'''
int main() {
  CrossPointSettings saved;
  saved.sdPresent=true;
  saved.sleepTimeoutMinutes=31;
  saved.shortPwrBtn=saved.SLEEP;
  assert(saved.saveToFile());
  assert(writes==1);
  CrossPointSettings noSd;
  noSd.loadPowerSettings();
  assert(!noSd.loadFromFile());
  assert(noSd.sleepTimeoutMinutes==31 && noSd.shortPwrBtn==noSd.SLEEP);
  noSd.sdPresent=true;
  assert(noSd.loadFromFile());
  assert(noSd.sleepTimeoutMinutes==20 && noSd.shortPwrBtn==noSd.IGNORE);
  assert(writes==2);
  CrossPointSettings nextBoot;
  nextBoot.loadPowerSettings();
  assert(nextBoot.sleepTimeoutMinutes==20 && nextBoot.shortPwrBtn==nextBoot.IGNORE);
  assert(noSd.saveToFile());
  assert(noSd.loadFromFile());
  assert(writes==2);
  noSd.legacy=true;
  assert(noSd.loadFromFile()); // migration resave must not deadlock
  assert(writes==2);
  noSd.hasTimeout=false;
  assert(noSd.loadFromFile());
  assert(noSd.sleepTimeoutMinutes==10); // older SD uses defaults, not flash
  flash[1]^=0x80;
  CrossPointSettings corrupt;
  corrupt.loadPowerSettings();
  assert(corrupt.sleepTimeoutMinutes==10 && corrupt.shortPwrBtn==corrupt.IGNORE);

__BOARD_CHECKS__
}
'''
base_checks = checks
non_eego_checks = r'''
  BoardConfig::active = BoardConfig::Board::EegoA4;
  CrossPointSettings duration;
  duration.shortPwrBtn = duration.IGNORE;
  assert(duration.getPowerButtonDuration() == 600);
  duration.shortPwrBtn = CrossPointSettings::SHORT_PWRBTN::SLEEP;
  assert(duration.getPowerButtonDuration() == 10);

  // The singleton is constructed before runtime board detection. Loading must
  // re-evaluate the board default after detection, including when no SD file exists.
  BoardConfig::active = BoardConfig::Board::XteinkX4Pro;
  CrossPointSettings preselected;
  preselected.sdPresent = true;
  assert(preselected.loadFromFile());
  assert(preselected.doublePwrBtn == preselected.PWR_FRONTLIGHT);
  BoardConfig::active = BoardConfig::Board::XteinkX3;
  preselected.sdPresent = false;
  assert(!preselected.loadFromFile());
  assert(preselected.doublePwrBtn == preselected.IGNORE);

  struct DefaultCase { BoardConfig::Board board; uint8_t expected; };
  for (const auto& test : {DefaultCase{BoardConfig::Board::XteinkX4, CrossPointSettings::IGNORE},
                           DefaultCase{BoardConfig::Board::XteinkX4Pro, CrossPointSettings::PWR_FRONTLIGHT},
                           DefaultCase{BoardConfig::Board::XteinkX3, CrossPointSettings::IGNORE},
                           DefaultCase{BoardConfig::Board::Other, CrossPointSettings::IGNORE}}) {
    BoardConfig::active = test.board;
    CrossPointSettings settings;
    settings.sdPresent = true;
    assert(settings.loadFromFile());
    assert(settings.doublePwrBtn == test.expected);
  }
'''
eego_checks = r'''
  BoardConfig::active = BoardConfig::Board::Other;
  CrossPointSettings duration;
  duration.shortPwrBtn = duration.IGNORE;
  assert(duration.getPowerButtonDuration() == 1000);
  duration.shortPwrBtn = CrossPointSettings::SHORT_PWRBTN::SLEEP;
  assert(duration.getPowerButtonDuration() == 10);

  BoardConfig::active = BoardConfig::Board::EegoA4;
  CrossPointSettings settings;
  assert(!settings.loadFromFile());
  assert(settings.doublePwrBtn == settings.PWR_FRONTLIGHT);
'''
for eego_flag, board_checks in ((0, non_eego_checks), (1, eego_checks)):
    checks = base_checks.replace("__BOARD_CHECKS__", board_checks)
    with tempfile.TemporaryDirectory(prefix="cp-power-") as temp:
        harness = Path(temp) / "check.cpp"
        harness.write_text(fixture + methods + checks)
        binary = Path(temp) / "check"
        subprocess.run(["c++", "-std=c++20", "-pthread", "-Wall", "-Wextra", "-Werror",
                        f"-DFREEINK_DEVICE_EEGO_A4={eego_flag}",
                        "-I" + str(ROOT / "test/power_settings/stubs"),
                        "-I" + str(ROOT / "lib/hal"), str(harness),
                        str(ROOT / "lib/hal/HalPowerSettings.cpp"), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True, timeout=10)

# Boot must load flash before the mount can return early; recovery preserves zero.
main = (ROOT / "src/main.cpp").read_text()
setup = main[main.index("void setup() {"):]
assert setup.index("SETTINGS.loadPowerSettings();") < setup.index("if (!Storage.begin())")
recovery = main[main.index("void loop() {"):main.index("static unsigned long maxLoopDuration")]
assert "const unsigned long sleepTimeoutMs = SETTINGS.getSleepTimeoutMs();" in recovery
assert "nosd::kDefaultSleepTimeoutMs" not in recovery
print("Power settings persistence integration: PASS")
