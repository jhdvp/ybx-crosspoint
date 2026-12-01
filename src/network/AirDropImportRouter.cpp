#include "network/AirDropImportRouter.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <iterator>

namespace {

constexpr std::size_t MAX_NAME_BYTES = 255;

struct ExtensionKind {
  const char* extension;
  AirDropFileKind kind;
};

constexpr ExtensionKind EXTENSIONS[] = {
    {".epub", AirDropFileKind::Book},
    {".txt", AirDropFileKind::Book},
    {".md", AirDropFileKind::Book},
    {".xtc", AirDropFileKind::Book},
    {".xtch", AirDropFileKind::Book},
    {".bmp", AirDropFileKind::SleepImage},
    {".png", AirDropFileKind::SleepImage},
    {".jpg", AirDropFileKind::SleepImage},
    {".jpeg", AirDropFileKind::SleepImage},
};

char asciiLower(char c) {
  return c >= 'A' && c <= 'Z' ? static_cast<char>(c + ('a' - 'A')) : c;
}

bool extensionEquals(const char* extension, const char* expected) {
  while (*extension != '\0' && *expected != '\0') {
    if (asciiLower(*extension) != asciiLower(*expected)) {
      return false;
    }
    ++extension;
    ++expected;
  }
  return *extension == '\0' && *expected == '\0';
}

bool validateName(const char* name, const char*& extension) {
  if (name == nullptr || name[0] == '\0' || name[0] == '.') {
    return false;
  }

  extension = nullptr;
  for (std::size_t i = 0;; ++i) {
    const unsigned char c = static_cast<unsigned char>(name[i]);
    if (c == '\0') {
      break;
    }
    if (i >= MAX_NAME_BYTES || c < 0x20 || c == 0x7f || c == '/' || c == '\\' || c == ':') {
      return false;
    }
    if (c == '.') {
      extension = name + i;
    }
  }
  return extension != nullptr;
}

bool snprintfFits(int written, std::size_t capacity) {
  return written >= 0 && static_cast<std::size_t>(written) < capacity;
}

}  // namespace

bool airdropClassifyFile(const char* name, AirDropFileKind& kind) {
  kind = AirDropFileKind::Unsupported;

  const char* extension;
  if (!validateName(name, extension)) {
    return false;
  }

  const auto match = std::find_if(std::begin(EXTENSIONS), std::end(EXTENSIONS),
                                  [extension](const ExtensionKind& candidate) {
                                    return extensionEquals(extension, candidate.extension);
                                  });
  if (match != std::end(EXTENSIONS)) {
    kind = match->kind;
    return true;
  }
  return false;
}

bool airdropBuildImportPaths(const char* name, unsigned collision, AirDropImportPaths& paths) {
  AirDropFileKind kind;
  if (!airdropClassifyFile(name, kind)) {
    return false;
  }

  const char* root;
  switch (kind) {
    case AirDropFileKind::Book:
      root = "/Books";
      break;
    case AirDropFileKind::SleepImage:
      root = "/AirDrop";
      break;
    case AirDropFileKind::Unsupported:
      return false;
  }

  int written;
  if (collision == 0) {
    written = std::snprintf(paths.destination, sizeof(paths.destination), "%s/%s", root, name);
  } else {
    const char* extension = std::strrchr(name, '.');
    written = std::snprintf(paths.destination, sizeof(paths.destination), "%s/%.*s-%u%s", root,
                            static_cast<int>(extension - name), name, collision, extension);
  }
  if (!snprintfFits(written, sizeof(paths.destination))) {
    return false;
  }

  written = std::snprintf(paths.staging, sizeof(paths.staging), "%s/.incoming-airdrop-%u.part", root, collision);
  return snprintfFits(written, sizeof(paths.staging));
}
