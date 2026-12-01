#if defined(CROSSPOINT_AIRDROP) && CROSSPOINT_AIRDROP

#include "network/AirDropStorage.h"

#include <Bitmap.h>
#include <Epub.h>
#include <Epub/converters/JpegToFramebufferConverter.h>
#include <Epub/converters/PngToFramebufferConverter.h>
#include <Xtc.h>

#include <cstdio>
#include <cstring>
#include <limits>

namespace {

constexpr std::size_t MAX_BASENAME_BYTES = 255;
constexpr uint64_t MAX_TEXT_BYTES = 30u * 1024u * 1024u;
constexpr char STAGING_PREFIX[] = ".incoming-airdrop-";
constexpr char STAGING_SUFFIX[] = ".part";

char asciiLower(char c) {
  return c >= 'A' && c <= 'Z' ? static_cast<char>(c + ('a' - 'A')) : c;
}

bool extensionIs(const char* name, const char* expected) {
  const char* extension = std::strrchr(name, '.');
  if (extension == nullptr) return false;
  while (*extension != '\0' && *expected != '\0') {
    if (asciiLower(*extension) != asciiLower(*expected)) return false;
    ++extension;
    ++expected;
  }
  return *extension == '\0' && *expected == '\0';
}

bool preflightEpub(const char* path) {
  Epub epub(path, "/.crosspoint");
  Epub::SyncMetadata metadata;
  return epub.loadSyncMetadata(metadata);
}

bool preflightText(const char* path) {
  HalFile file = Storage.open(path);
  if (!file) return false;
  const uint64_t size = file.fileSize64();
  return size > 0 && size <= MAX_TEXT_BYTES;
}

bool preflightXtc(const char* path) {
  Xtc xtc(path, "/.crosspoint");
  return xtc.load() && xtc.getPageWidth() > 0 && xtc.getPageHeight() > 0;
}

bool preflightBmp(const char* path) {
  HalFile file = Storage.open(path);
  if (!file || !file.seekSet(22)) return false;
  uint8_t rawHeightBytes[4];
  if (file.read(rawHeightBytes, sizeof(rawHeightBytes)) != static_cast<int>(sizeof(rawHeightBytes))) return false;
  const uint32_t rawHeight = static_cast<uint32_t>(rawHeightBytes[0]) |
                             (static_cast<uint32_t>(rawHeightBytes[1]) << 8) |
                             (static_cast<uint32_t>(rawHeightBytes[2]) << 16) |
                             (static_cast<uint32_t>(rawHeightBytes[3]) << 24);
  if (rawHeight == 0x80000000u || !file.seekSet(0)) return false;
  Bitmap bitmap(file, false);
  return bitmap.parseHeaders() == BmpReaderError::Ok;
}

bool preflightPng(const char* path) {
  ImageDimensions dimensions{};
  return PngToFramebufferConverter::getDimensionsStatic(path, dimensions) && dimensions.width > 0 &&
         dimensions.height > 0;
}

bool preflightJpeg(const char* path) {
  ImageDimensions dimensions{};
  return JpegToFramebufferConverter::getDimensionsStatic(path, dimensions) && dimensions.width > 0 &&
         dimensions.height > 0;
}

bool preflightBook(const char* name, const char* path) {
  if (extensionIs(name, ".epub")) return preflightEpub(path);
  if (extensionIs(name, ".txt") || extensionIs(name, ".md")) return preflightText(path);
  if (extensionIs(name, ".xtc") || extensionIs(name, ".xtch")) return preflightXtc(path);
  return false;
}

bool preflightImage(const char* name, const char* path) {
  if (extensionIs(name, ".bmp")) return preflightBmp(path);
  if (extensionIs(name, ".png")) return preflightPng(path);
  if (extensionIs(name, ".jpg") || extensionIs(name, ".jpeg")) return preflightJpeg(path);
  return false;
}

}  // namespace

bool airdropIsStaleStagingName(const char* name) {
  if (name == nullptr || std::strncmp(name, STAGING_PREFIX, sizeof(STAGING_PREFIX) - 1) != 0) return false;
  const char* digits = name + sizeof(STAGING_PREFIX) - 1;
  const char* firstDigit = digits;
  if (*digits == '\0') return false;
  while (*digits >= '0' && *digits <= '9') ++digits;
  return digits != firstDigit && std::strcmp(digits, STAGING_SUFFIX) == 0;
}

void airdropCleanupStale(const char* root) {
  if (root == nullptr) return;
  HalFile directory = Storage.open(root);
  if (!directory || !directory.isDirectory()) return;
  directory.rewindDirectory();
  while (HalFile entry = directory.openNextFile()) {
    char name[MAX_BASENAME_BYTES + 1];
    const std::size_t nameLength = entry.getName(name, sizeof(name));
    if (nameLength >= sizeof(name) || !airdropIsStaleStagingName(name)) continue;
    const bool isDirectory = entry.isDirectory();
    entry.close();
    if (isDirectory) continue;
    char path[320];
    const int written = std::snprintf(path, sizeof(path), "%s/%s", root, name);
    if (written >= 0 && static_cast<std::size_t>(written) < sizeof(path)) Storage.remove(path);
  }
}

bool airdropFormatPreflight(const char* name, const char* path) {
  if (name == nullptr || path == nullptr) return false;
  AirDropFileKind kind;
  if (!airdropClassifyFile(name, kind)) return false;
  switch (kind) {
    case AirDropFileKind::Book:
      return preflightBook(name, path);
    case AirDropFileKind::SleepImage:
      return preflightImage(name, path);
    case AirDropFileKind::Unsupported:
      return false;
  }
  return false;
}

bool airdropSelectImportPaths(const char* name, AirDropImportPaths& paths, AirDropFileKind& kind) {
  if (!airdropClassifyFile(name, kind)) return false;
  for (unsigned collision = 0;; ++collision) {
    if (!airdropBuildImportPaths(name, collision, paths)) return false;
    const char* basename = std::strrchr(paths.destination, '/');
    if (basename == nullptr || std::strlen(basename + 1) > MAX_BASENAME_BYTES) return false;
    if (!Storage.exists(paths.destination) && !Storage.exists(paths.staging)) return true;
    if (collision == std::numeric_limits<unsigned>::max()) return false;
  }
}

bool airdropCommitStaged(const AirDropImportPaths& paths, HalFile& output, uint32_t expectedSize) {
  if (paths.staging[0] == '\0') {
    if (output) output.close();
    return false;
  }
  if (!output) {
    Storage.remove(paths.staging);
    return false;
  }

  output.flush();
  const bool sizeMatches = output.fileSize64() == expectedSize;
  const bool closed = output.close();
  if (!sizeMatches || !closed) {
    Storage.remove(paths.staging);
    return false;
  }

  const char* basename = std::strrchr(paths.destination, '/');
  if (basename == nullptr || basename[1] == '\0' ||
      !airdropFormatPreflight(basename + 1, paths.staging)) {
    Storage.remove(paths.staging);
    return false;
  }
  if (!Storage.rename(paths.staging, paths.destination)) {
    Storage.remove(paths.staging);
    return false;
  }
  return true;
}

#endif
