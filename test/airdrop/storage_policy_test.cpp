// test/airdrop/storage_policy_test.cpp
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>

#include "network/AirDropStorage.h"

namespace {

constexpr uint64_t MAX_TEXT_BYTES = 30u * 1024u * 1024u;

std::string repeatedName(size_t length) {
  assert(length >= 5);
  return std::string(length - 5, 'a') + ".epub";
}

std::string basename(const char* path) {
  const std::string value = path;
  const auto slash = value.find_last_of('/');
  return slash == std::string::npos ? value : value.substr(slash + 1);
}

void assertContents(const char* path, const std::string& expected) {
  auto file = Storage.open(path);
  assert(file);
  assert(file.fileSize64() == expected.size());
  std::string actual(file.fileSize(), '\0');
  assert(file.read(actual.data(), actual.size()) == static_cast<int>(actual.size()));
  assert(actual == expected);
}

void openStaged(const AirDropImportPaths& paths, const std::string& contents, HalFile& output) {
  assert(Storage.openFileForWrite("AIRDROP", paths.staging, output));
  assert(output);
  if (!contents.empty()) assert(output.write(contents.data(), contents.size()) == contents.size());
}

void testCollisionSelection() {
  fake::reset();
  fake::addDirectory("/Books");
  fake::addDirectory("/AirDrop");

  Storage.writeFile("/Books/.incoming-airdrop-0.part", "stale");
  Storage.writeFile("/Books/.incoming-airdrop-1.part", "stale");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.epub", paths, kind));
  assert(kind == AirDropFileKind::Book);
  assert(std::strcmp(paths.destination, "/Books/book-2.epub") == 0);
  assert(std::strcmp(paths.staging, "/Books/.incoming-airdrop-2.part") == 0);

  assert(airdropSelectImportPaths("cover.png", paths, kind));
  assert(kind == AirDropFileKind::SleepImage);
  assert(std::strcmp(paths.destination, "/AirDrop/cover.png") == 0);
  assert(std::strcmp(paths.staging, "/AirDrop/.incoming-airdrop-0.part") == 0);
  assert(!airdropSelectImportPaths("movie.mp4", paths, kind));
  assert(kind == AirDropFileKind::Unsupported);
}

void testCollisionBasenameLimits() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;

  const std::string name253 = repeatedName(253);
  Storage.writeFile(("/Books/" + name253).c_str(), "existing");
  Storage.writeFile("/Books/.incoming-airdrop-0.part", "stale");
  assert(airdropSelectImportPaths(name253.c_str(), paths, kind));
  assert(basename(paths.destination).size() == 255);
  assert(std::strcmp(paths.staging, "/Books/.incoming-airdrop-1.part") == 0);

  fake::reset();
  fake::addDirectory("/Books");
  const std::string name254 = repeatedName(254);
  Storage.writeFile(("/Books/" + name254).c_str(), "existing");
  Storage.writeFile("/Books/.incoming-airdrop-0.part", "stale");
  assert(!airdropSelectImportPaths(name254.c_str(), paths, kind));
}

void testCommitSuccess() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "hello", output);
  assert(airdropCommitStaged(paths, output, 5));
  assert(!output);
  assert(!Storage.exists(paths.staging));
  assertContents(paths.destination, "hello");
  assert(fake::flushCalls == 1);
}

void testCommitSizeFailure() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "hello", output);
  assert(!airdropCommitStaged(paths, output, 6));
  assert(!output);
  assert(!Storage.exists(paths.staging));
  assert(!Storage.exists(paths.destination));
}

void testCommitCloseFailure() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "hello", output);
  fake::failClosePath = paths.staging;
  assert(!airdropCommitStaged(paths, output, 5));
  assert(!output);
  assert(!Storage.exists(paths.staging));
  assert(!Storage.exists(paths.destination));
}

void testCommitPartRenameFailure() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "hello", output);
  fake::failPartRename = true;
  assert(!airdropCommitStaged(paths, output, 5));
  assert(!output);
  assert(!Storage.exists(paths.staging));
  assert(!Storage.exists(paths.destination));
}

void testCommitEmptyStagingPathClosesOutput() {
  fake::reset();
  fake::addDirectory("/Books");
  HalFile output;
  assert(Storage.openFileForWrite("AIRDROP", "/Books/manual.part", output));
  AirDropImportPaths invalidPaths{};
  snprintf(invalidPaths.destination, sizeof(invalidPaths.destination), "%s", "/Books/book.txt");
  assert(!airdropCommitStaged(invalidPaths, output, 0));
  assert(!output);
  assert(Storage.exists("/Books/manual.part"));
}

void testCommitNeverReplacesDestination() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "new", output);
  Storage.writeFile(paths.destination, "existing");
  assert(!airdropCommitStaged(paths, output, 3));
  assert(!Storage.exists(paths.staging));
  assertContents(paths.destination, "existing");
}

void testPreflightFailureCleanup() {
  fake::reset();
  fake::addDirectory("/Books");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.txt", paths, kind));
  HalFile output;
  openStaged(paths, "", output);
  assert(!airdropCommitStaged(paths, output, 0));
  assert(!output);
  assert(!Storage.exists(paths.staging));
  assert(!Storage.exists(paths.destination));

  Storage.writeFile("/Books/empty.txt", "");
  assert(!airdropFormatPreflight("empty.txt", "/Books/empty.txt"));
  assert(Storage.exists("/Books/empty.txt"));
}

void testEpubPreflight() {
  fake::reset();
  fake::addDirectory("/Books");
  Storage.writeFile("/Books/book.epub", "epub");
  assert(airdropFormatPreflight("book.epub", "/Books/book.epub"));
  assert(fake::epubSyncCalls == 1);
  assert(fake::epubCachedCalls == 0);
  assert(fake::lastEpubCacheDir == "/.crosspoint");

  fake::epubMetadataValid = false;
  assert(!airdropFormatPreflight("book.epub", "/Books/book.epub"));
  assert(Storage.exists("/Books/book.epub"));
}

void testTextPreflight() {
  fake::reset();
  fake::addDirectory("/Books");
  Storage.writeFile("/Books/book.txt", "x");
  assert(airdropFormatPreflight("book.txt", "/Books/book.txt"));
  Storage.writeFile("/Books/empty.md", "");
  assert(!airdropFormatPreflight("empty.md", "/Books/empty.md"));

  Storage.writeFile("/Books/large.md", "");
  fake::files["/Books/large.md"]->bytes.resize(MAX_TEXT_BYTES + 1);
  assert(!airdropFormatPreflight("large.md", "/Books/large.md"));
  fake::files["/Books/large.md"]->bytes.resize(MAX_TEXT_BYTES);
  assert(airdropFormatPreflight("large.md", "/Books/large.md"));
}

void testXtcPreflight() {
  fake::reset();
  fake::addDirectory("/Books");
  Storage.writeFile("/Books/book.xtc", "xtc");
  assert(airdropFormatPreflight("book.xtc", "/Books/book.xtc"));
  assert(fake::xtcLoadCalls == 1);

  fake::xtcWidth = 0;
  assert(!airdropFormatPreflight("book.xtc", "/Books/book.xtc"));
  fake::xtcWidth = 100;
  fake::xtcLoadValid = false;
  assert(!airdropFormatPreflight("book.xtc", "/Books/book.xtc"));

  fake::xtcLoadValid = true;
  fake::xtcHeight = 0;
  Storage.writeFile("/Books/book.xtch", "xtch");
  assert(!airdropFormatPreflight("book.xtch", "/Books/book.xtch"));
}

void testBmpPreflight() {
  fake::reset();
  fake::addDirectory("/Books");
  std::string bmp(26, '\0');
  bmp[0] = 'B';
  bmp[1] = 'M';
  bmp[22] = 0x00;
  bmp[23] = 0x00;
  bmp[24] = 0x00;
  bmp[25] = static_cast<char>(0x80);
  Storage.writeFile("/Books/bad.bmp", bmp);
  assert(!airdropFormatPreflight("bad.bmp", "/Books/bad.bmp"));
  assert(fake::bitmapParseCalls == 0);
  assert(Storage.exists("/Books/bad.bmp"));

  bmp[25] = 0x01;
  fake::bitmapValid = true;
  Storage.writeFile("/Books/good.bmp", bmp);
  assert(airdropFormatPreflight("good.bmp", "/Books/good.bmp"));
  assert(fake::bitmapParseCalls == 1);
  assert(!fake::lastBitmapDithering);
}

void testPngAndJpegPreflight() {
  fake::reset();
  fake::addDirectory("/AirDrop");
  Storage.writeFile("/AirDrop/cover.png", "png");
  Storage.writeFile("/AirDrop/cover.jpg", "jpg");
  Storage.writeFile("/AirDrop/cover.jpeg", "jpeg");
  assert(airdropFormatPreflight("cover.png", "/AirDrop/cover.png"));
  assert(airdropFormatPreflight("cover.jpg", "/AirDrop/cover.jpg"));
  assert(airdropFormatPreflight("cover.jpeg", "/AirDrop/cover.jpeg"));
  assert(fake::pngDimensionCalls == 1);
  assert(fake::jpegDimensionCalls == 2);

  fake::pngWidth = 0;
  assert(!airdropFormatPreflight("cover.png", "/AirDrop/cover.png"));
  fake::jpegDimensionsValid = false;
  assert(!airdropFormatPreflight("cover.jpg", "/AirDrop/cover.jpg"));
}

void testStaleCleanup() {
  fake::reset();
  fake::addDirectory("/Books");
  fake::addDirectory("/Books/nested");
  fake::addDirectory("/Books/.incoming-airdrop-3.part");
  Storage.writeFile("/Books/.incoming-airdrop-0.part", "stale");
  Storage.writeFile("/Books/.incoming-airdrop-7.part", "stale");
  Storage.writeFile("/Books/.incoming-airdrop-007.part", "stale");
  Storage.writeFile("/Books/.incoming-airdrop-.part", "keep");
  Storage.writeFile("/Books/.incoming-airdrop-7x.part", "keep");
  Storage.writeFile("/Books/.incoming-airdrop-7.part.tmp", "keep");
  Storage.writeFile("/Books/.incoming-other.part", "keep");
  Storage.writeFile("/Books/book.epub", "keep");
  Storage.writeFile("/Books/nested/.incoming-airdrop-8.part", "keep");

  airdropCleanupStale("/Books");

  assert(!Storage.exists("/Books/.incoming-airdrop-0.part"));
  assert(!Storage.exists("/Books/.incoming-airdrop-7.part"));
  assert(!Storage.exists("/Books/.incoming-airdrop-007.part"));
  assert(Storage.exists("/Books/.incoming-airdrop-3.part"));
  assert(Storage.exists("/Books/.incoming-airdrop-.part"));
  assert(Storage.exists("/Books/.incoming-airdrop-7x.part"));
  assert(Storage.exists("/Books/.incoming-airdrop-7.part.tmp"));
  assert(Storage.exists("/Books/.incoming-other.part"));
  assert(Storage.exists("/Books/book.epub"));
  assert(Storage.exists("/Books/nested/.incoming-airdrop-8.part"));
}

}  // namespace

int main() {
  assert(airdropIsStaleStagingName(".incoming-airdrop-7.part"));
  assert(!airdropIsStaleStagingName(".incoming-airdrop-.part"));
  assert(!airdropIsStaleStagingName(".incoming-airdrop-7x.part"));
  assert(!airdropIsStaleStagingName("book.epub"));
  assert(!airdropIsStaleStagingName(".incoming-other.part"));

  Storage.writeFile("/Books/book.epub", "existing");
  Storage.writeFile("/Books/book-1.epub", "existing");
  AirDropImportPaths paths;
  AirDropFileKind kind;
  assert(airdropSelectImportPaths("book.epub", paths, kind));
  assert(kind == AirDropFileKind::Book);
  assert(std::strcmp(paths.destination, "/Books/book-2.epub") == 0);

  testCollisionSelection();
  testCollisionBasenameLimits();
  testCommitSuccess();
  testCommitSizeFailure();
  testCommitCloseFailure();
  testCommitPartRenameFailure();
  testCommitEmptyStagingPathClosesOutput();
  testCommitNeverReplacesDestination();
  testPreflightFailureCleanup();
  testEpubPreflight();
  testTextPreflight();
  testXtcPreflight();
  testBmpPreflight();
  testPngAndJpegPreflight();
  testStaleCleanup();
  return 0;
}
