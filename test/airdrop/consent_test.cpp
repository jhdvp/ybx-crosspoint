#include <cassert>
#include <cstring>
#include <initializer_list>
#include <limits>

#include "network/AirDropConsent.h"

int main() {
  AdAskInfo request;
  request.fileCount = 2;
  request.totalBytes = 579;
  request.sizesKnown = true;
  std::strcpy(request.files[0].filename, "first.epub");
  request.files[0].size = 123;
  std::strcpy(request.files[1].filename, "second.txt");
  request.files[1].size = 456;

  assert(airdropValidateRequest(request));
  assert(airdropManifestMatches(request, 0, "first.epub", 123));
  assert(!airdropManifestMatches(request, 0, "other.epub", 123));
  assert(!airdropManifestMatches(request, 0, "first.epub", 124));
  assert(!airdropManifestMatches(request, 0, nullptr, 123));
  assert(!airdropManifestMatches(request, 2, "third.epub", 1));

  request.totalBytes = 580;
  assert(!airdropValidateRequest(request));
  request.totalBytes = 579;
  request.sizesKnown = false;
  assert(!airdropValidateRequest(request));
  request.sizesKnown = true;
  request.files[1].sizeKnown = false;
  assert(!airdropValidateRequest(request));
  request.files[1].sizeKnown = true;

  std::strcpy(request.files[1].filename, "../secret.epub");
  assert(!airdropValidateRequest(request));
  std::strcpy(request.files[1].filename, "movie.mp4");
  assert(!airdropValidateRequest(request));

  std::strcpy(request.files[1].filename, "second.txt");
  assert(airdropManifestMatches(request, 1, "second.txt", 456));

  request.fileCount = 0;
  assert(!airdropValidateRequest(request));
  request.fileCount = 65;
  assert(!airdropValidateRequest(request));
  request.fileCount = 2;

  std::memset(request.files[0].filename, 'a', sizeof(request.files[0].filename));
  assert(!airdropValidateRequest(request));
  assert(!airdropManifestMatches(request, 0, "first.epub", 123));
  std::strcpy(request.files[0].filename, "first.epub");

  std::strcpy(request.files[1].filename, "bad\nname.epub");
  assert(!airdropValidateRequest(request));
  std::strcpy(request.files[1].filename,
              "bad\x7f"
              "name.epub");
  assert(!airdropValidateRequest(request));
  std::strcpy(request.files[1].filename, "second.txt");

  request.sizesKnown = false;
  assert(!airdropManifestMatches(request, 0, "first.epub", 123));
  request.sizesKnown = true;
  request.files[0].sizeKnown = false;
  assert(!airdropManifestMatches(request, 0, "first.epub", 123));
  request.files[0].sizeKnown = true;

  request.files[0].size = static_cast<uint64_t>(std::numeric_limits<uint32_t>::max()) + 1;
  assert(!airdropManifestMatches(request, 0, "first.epub", 123));
  request.files[0].size = std::numeric_limits<uint32_t>::max();
  assert(airdropManifestMatches(request, 0, "first.epub", std::numeric_limits<uint32_t>::max()));
  request.files[0].size = 123;

  request.files[0].size = 1;
  request.files[1].size = std::numeric_limits<uint64_t>::max();
  request.totalBytes = 0;
  assert(!airdropValidateRequest(request));
  request.files[0].size = 123;
  request.files[1].size = 456;
  request.totalBytes = 579;

  constexpr uint64_t maxArchiveBytes = 30u * 1024u * 1024u;
  request.files[0].size = maxArchiveBytes;
  request.files[1].size = 0;
  request.totalBytes = maxArchiveBytes;
  assert(airdropValidateRequest(request));
  request.files[1].size = 1;
  request.totalBytes = maxArchiveBytes + 1;
  assert(!airdropValidateRequest(request));
  request.files[0].size = 123;
  request.files[1].size = 456;
  request.totalBytes = 579;

  for (const char* name : {"screen.bmp", "screen.png", "screen.jpg", "screen.jpeg"}) {
    std::strcpy(request.files[1].filename, name);
    assert(airdropValidateRequest(request));
  }
  return 0;
}
