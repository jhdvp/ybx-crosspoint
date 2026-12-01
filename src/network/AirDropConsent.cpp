// The default profile does not include the ESP32Drop vendor library.
#if defined(CROSSPOINT_AIRDROP) && CROSSPOINT_AIRDROP

#include "network/AirDropConsent.h"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <limits>

#include "network/AirDropImportRouter.h"

namespace {

constexpr uint32_t MAX_FILES = 64;
constexpr uint64_t MAX_ARCHIVE_BYTES = 30u * 1024u * 1024u;
constexpr std::size_t FILENAME_CAPACITY = sizeof(AdAskFile::filename);

bool filenameTerminated(const AdAskFile& file) {
  return std::memchr(file.filename, '\0', FILENAME_CAPACITY) != nullptr;
}

}  // namespace

bool airdropValidateRequest(const AdAskInfo& request) {
  if (request.fileCount == 0 || request.fileCount > MAX_FILES || !request.sizesKnown ||
      request.totalBytes > MAX_ARCHIVE_BYTES) {
    return false;
  }

  uint64_t sum = 0;
  for (uint32_t i = 0; i < request.fileCount; ++i) {
    const AdAskFile& file = request.files[i];
    if (!file.sizeKnown || !filenameTerminated(file)) {
      return false;
    }
    AirDropFileKind kind;
    if (!airdropClassifyFile(file.filename, kind) || file.size > std::numeric_limits<uint64_t>::max() - sum) {
      return false;
    }
    sum += file.size;
    if (sum > MAX_ARCHIVE_BYTES) {
      return false;
    }
  }
  return sum == request.totalBytes;
}

bool airdropManifestMatches(const AdAskInfo& request, uint32_t index, const char* name, uint32_t size) {
  if (name == nullptr || index >= request.fileCount || request.fileCount > MAX_FILES || !request.sizesKnown) {
    return false;
  }
  const AdAskFile& file = request.files[index];
  if (!file.sizeKnown || file.size > std::numeric_limits<uint32_t>::max() || !filenameTerminated(file)) {
    return false;
  }
  return file.size == size && std::strcmp(file.filename, name) == 0;
}

#endif
