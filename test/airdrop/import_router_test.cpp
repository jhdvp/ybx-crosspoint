// test/airdrop/import_router_test.cpp
#include <cassert>
#include <cstring>

#include "network/AirDropImportRouter.h"

int main() {
  AirDropFileKind kind;
  assert(airdropClassifyFile("Novel.EPUB", kind) && kind == AirDropFileKind::Book);
  assert(airdropClassifyFile("notes.md", kind) && kind == AirDropFileKind::Book);
  assert(airdropClassifyFile("pages.xtch", kind) && kind == AirDropFileKind::Book);
  assert(airdropClassifyFile("cover.jpg", kind) && kind == AirDropFileKind::SleepImage);
  assert(airdropClassifyFile("overlay.png", kind) && kind == AirDropFileKind::SleepImage);
  assert(!airdropClassifyFile("movie.mp4", kind));
  assert(!airdropClassifyFile("../secret.epub", kind));
  assert(!airdropClassifyFile("bad:name.epub", kind));
  assert(!airdropClassifyFile(".hidden.epub", kind));

  AirDropImportPaths paths;
  assert(airdropBuildImportPaths("Novel.epub", 0, paths));
  assert(std::strcmp(paths.destination, "/Books/Novel.epub") == 0);
  assert(std::strncmp(paths.staging, "/Books/.incoming-airdrop-", 25) == 0);

  assert(airdropBuildImportPaths("Novel.epub", 2, paths));
  assert(std::strcmp(paths.destination, "/Books/Novel-2.epub") == 0);
  return 0;
}
