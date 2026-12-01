from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def extract(source, start, end):
  return source[source.index(start):source.index(end, source.index(start))]


class SleepImageInvalidationTest(unittest.TestCase):
  def test_transparent_modes_are_explicitly_excluded_from_white_clean(self):
    source = (ROOT / "src/activities/boot_sleep/SleepActivity.cpp").read_text()
    on_enter = extract(source, "void SleepActivity::onEnter()", "bool SleepActivity::renderCustomSleepBmp")
    self.assertIn("const bool transparentSleep =", on_enter)
    self.assertIn("if (transparentSleep)", on_enter)
    self.assertIn("if (!transparentSleep && SETTINGS.sleepScreen != CrossPointSettings::SLEEP_SCREEN_MODE::BLANK)",
                  on_enter)
    self.assertLess(on_enter.index("if (transparentSleep)"), on_enter.index("renderer.clearScreen();"))

  def test_bmp_viewer_skips_cache_invalidation_for_direct_overlays(self):
    source = (ROOT / "src/activities/util/BmpViewerActivity.cpp").read_text()
    set_cover = extract(source, "void BmpViewerActivity::doSetSleepCover()", "void BmpViewerActivity::loop()")
    self.assertRegex(set_cover, r"if \(!transparentMode\) sleepImageChanged\(destination\);")

  def test_sleep_image_changed_removes_only_converted_sleep_bmps(self):
    source = (ROOT / "src/util/BookCacheUtils.cpp").read_text()
    method = extract(source, "void sleepImageChanged(const char* path)", "bool removeBookFile")
    fixture = r'''
#include <cassert>
#include <cstdio>
#include <cstring>
#include <set>
#include <string>
#include <strings.h>
#include <vector>

struct FakeEntry {
  std::string name;
  operator bool() const { return !name.empty(); }
  void getName(char* out, size_t size) const {
    std::snprintf(out, size, "%s", name.c_str());
  }
  void close() {}
};

struct FakeDir {
  std::vector<FakeEntry> entries;
  size_t next = 0;
  operator bool() const { return true; }
  bool isDirectory() const { return true; }
  FakeEntry openNextFile() {
    return next < entries.size() ? entries[next++] : FakeEntry{};
  }
};

struct FakeStorage {
  std::vector<FakeEntry> entries;
  std::set<std::string> files;
  FakeDir open(const char*) { return FakeDir{entries, 0}; }
  bool remove(const char* path) { return files.erase(path) != 0; }
};

FakeStorage Storage;
'''
    checks = r'''
int main() {
  Storage.entries = {FakeEntry{"sleep_abc.bmp"}, FakeEntry{"sleep_frame.bin"}, FakeEntry{"other.bmp"}};
  Storage.files = {"/.crosspoint/sleep_abc.bmp", "/.crosspoint/sleep_frame.bin", "/.crosspoint/other.bmp"};
  sleepImageChanged("/sleep.bmp");
  assert(Storage.files.count("/.crosspoint/sleep_abc.bmp") == 0);
  assert(Storage.files.count("/.crosspoint/sleep_frame.bin") == 1);
  assert(Storage.files.count("/.crosspoint/other.bmp") == 1);

  Storage.files.insert("/.crosspoint/sleep_abc.bmp");
  sleepImageChanged("/sleep-overlay.bmp");
  assert(Storage.files.count("/.crosspoint/sleep_abc.bmp") == 1);
}
'''
    with tempfile.TemporaryDirectory(prefix="cp-sleep-cache-") as temp:
      harness = Path(temp) / "check.cpp"
      binary = Path(temp) / "check"
      harness.write_text(fixture + method + checks)
      subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(harness), "-o", str(binary)],
                     check=True)
      subprocess.run([str(binary)], check=True, timeout=10)

  def test_webdav_move_overwrite_invalidates_after_successful_move(self):
    source = (ROOT / "src/network/WebDAVHandler.cpp").read_text()
    method = extract(source, "void WebDAVHandler::handleMove", "// ── COPY")
    fixture = r'''
#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstring>
#include <set>
#include <string>
#include <vector>

#define LOG_DBG(...) ((void)0)

class String {
 public:
  std::string value;
  String() = default;
  String(const char* text) : value(text) {}
  String(const std::string& text) : value(text) {}
  bool isEmpty() const { return value.empty(); }
  bool startsWith(const char* prefix) const { return value.rfind(prefix, 0) == 0; }
  bool endsWith(const char* suffix) const {
    const size_t len = std::strlen(suffix);
    return value.size() >= len && value.compare(value.size() - len, len, suffix) == 0;
  }
  int lastIndexOf(char needle) const {
    const auto pos = value.rfind(needle);
    return pos == std::string::npos ? -1 : static_cast<int>(pos);
  }
  String substring(int begin) const { return value.substr(begin); }
  String substring(int begin, int end) const { return value.substr(begin, end - begin); }
  size_t length() const { return value.size(); }
  const char* c_str() const { return value.c_str(); }
  bool operator==(const String& other) const { return value == other.value; }
};

struct HalFile {
  operator bool() const { return true; }
  void close() {}
};

struct FakeStorage {
  std::set<std::string> paths;
  bool exists(const char* path) const { return paths.count(path) != 0; }
  HalFile open(const char*) { return {}; }
};

FakeStorage Storage;
std::vector<std::string> events;

void sleepImageChanged(const char* path) { events.push_back("sleep:" + std::string(path)); }
void clearBookCache(const std::string& path) { events.push_back("book:" + path); }

bool removeBookFile(const std::string& path) {
  events.push_back("remove:" + path);
  Storage.paths.erase(path);
  sleepImageChanged(path.c_str());
  clearBookCache(path);
  return true;
}

struct ClippingStore {
  static bool failMove;
  static bool moveBook(const char* src, const char* dst) {
    events.push_back("move:" + std::string(src) + "->" + dst);
    if (failMove) return false;
    Storage.paths.erase(src);
    Storage.paths.insert(dst);
    return true;
  }
};
bool ClippingStore::failMove = false;

struct WebServer {
  std::vector<int> responses;
  void send(int status) { responses.push_back(status); }
  void send(int status, const char*, const char*) { responses.push_back(status); }
};

class WebDAVHandler {
 public:
  String sourcePath;
  String destinationPath;
  bool overwrite = true;
  String getRequestPath(WebServer&) { return sourcePath; }
  String getDestinationPath(WebServer&) { return destinationPath; }
  bool getOverwrite(WebServer&) { return overwrite; }
  bool isProtectedPath(const String&) { return false; }
  void handleMove(WebServer&);
};
'''
    checks = r'''
static bool hasEventAfter(const std::vector<std::string>& all, size_t moveIndex, const std::string& event) {
  return std::find(all.begin() + static_cast<std::ptrdiff_t>(moveIndex + 1), all.end(), event) != all.end();
}

int main() {
  Storage.paths = {"/new.bmp", "/sleep.bmp"};
  WebDAVHandler handler;
  handler.sourcePath = "/new.bmp";
  handler.destinationPath = "/sleep.bmp";
  WebServer server;
  handler.handleMove(server);
  assert(server.responses.size() == 1 && server.responses[0] == 204);
  const auto overwriteMove = std::find(events.begin(), events.end(), "move:/new.bmp->/sleep.bmp");
  assert(overwriteMove != events.end());
  const size_t overwriteMoveIndex = static_cast<size_t>(overwriteMove - events.begin());
  assert(hasEventAfter(events, overwriteMoveIndex, "sleep:/sleep.bmp"));
  assert(hasEventAfter(events, overwriteMoveIndex, "book:/sleep.bmp"));

  events.clear();
  Storage.paths = {"/new.bmp"};
  handler.destinationPath = "/fresh.bmp";
  server.responses.clear();
  handler.handleMove(server);
  assert(server.responses.size() == 1 && server.responses[0] == 201);
  const auto newMove = std::find(events.begin(), events.end(), "move:/new.bmp->/fresh.bmp");
  assert(newMove != events.end());
  const size_t newMoveIndex = static_cast<size_t>(newMove - events.begin());
  assert(hasEventAfter(events, newMoveIndex, "sleep:/fresh.bmp"));
  assert(!hasEventAfter(events, newMoveIndex, "book:/fresh.bmp"));

  events.clear();
  Storage.paths = {"/new.bmp", "/sleep.bmp"};
  handler.destinationPath = "/sleep.bmp";
  ClippingStore::failMove = true;
  server.responses.clear();
  handler.handleMove(server);
  assert(server.responses.size() == 1 && server.responses[0] == 500);
  const auto failedMove = std::find(events.begin(), events.end(), "move:/new.bmp->/sleep.bmp");
  assert(failedMove != events.end());
  const size_t failedMoveIndex = static_cast<size_t>(failedMove - events.begin());
  assert(!hasEventAfter(events, failedMoveIndex, "sleep:/sleep.bmp"));
  assert(!hasEventAfter(events, failedMoveIndex, "book:/sleep.bmp"));
}
'''
    with tempfile.TemporaryDirectory(prefix="cp-webdav-move-") as temp:
      harness = Path(temp) / "check.cpp"
      binary = Path(temp) / "check"
      harness.write_text(fixture + method + checks)
      subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(harness), "-o", str(binary)],
                     check=True)
      subprocess.run([str(binary)], check=True, timeout=10)


if __name__ == "__main__":
  unittest.main()
