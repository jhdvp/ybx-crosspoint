#pragma once

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

inline constexpr int O_WRONLY = 1, O_CREAT = 2, O_TRUNC = 4, O_APPEND = 8, O_RDWR = 16, O_AT_END = 32;

namespace fake {

struct Node {
  bool directory = false;
  uint32_t time = 1;
  std::vector<uint8_t> bytes;
};

inline std::map<std::string, std::shared_ptr<Node>> files;
inline int failRename = -1;
inline bool failPartRename = false;
inline std::string failClosePath;
inline unsigned closeCalls = 0;
inline unsigned flushCalls = 0;
inline unsigned bitmapParseCalls = 0;
inline bool lastBitmapDithering = true;
inline bool bitmapValid = false;
inline int bitmapWidth = 100;
inline int bitmapHeight = 200;
inline unsigned epubSyncCalls = 0;
inline unsigned epubCachedCalls = 0;
inline std::string lastEpubCacheDir;
inline bool epubMetadataValid = true;
inline unsigned xtcLoadCalls = 0;
inline bool xtcLoadValid = true;
inline uint16_t xtcWidth = 100;
inline uint16_t xtcHeight = 200;
inline unsigned pngDimensionCalls = 0;
inline unsigned jpegDimensionCalls = 0;
inline bool pngDimensionsValid = true;
inline bool jpegDimensionsValid = true;
inline int16_t pngWidth = 100;
inline int16_t pngHeight = 200;
inline int16_t jpegWidth = 100;
inline int16_t jpegHeight = 200;

inline bool fail(int& count) {
  if (count < 0) return false;
  if (count == 0) {
    count = -1;
    return true;
  }
  --count;
  return false;
}

inline void reset() {
  files.clear();
  failRename = -1;
  failPartRename = false;
  failClosePath.clear();
  closeCalls = 0;
  flushCalls = 0;
  bitmapParseCalls = 0;
  lastBitmapDithering = true;
  bitmapValid = false;
  bitmapWidth = 100;
  bitmapHeight = 200;
  epubSyncCalls = 0;
  epubCachedCalls = 0;
  lastEpubCacheDir.clear();
  epubMetadataValid = true;
  xtcLoadCalls = 0;
  xtcLoadValid = true;
  xtcWidth = 100;
  xtcHeight = 200;
  pngDimensionCalls = 0;
  jpegDimensionCalls = 0;
  pngDimensionsValid = true;
  jpegDimensionsValid = true;
  pngWidth = 100;
  pngHeight = 200;
  jpegWidth = 100;
  jpegHeight = 200;
}

inline void add(const std::string& path, const std::string& bytes = "book", const uint32_t time = 1) {
  auto node = std::make_shared<Node>();
  node->time = time;
  node->bytes.assign(bytes.begin(), bytes.end());
  files[path] = node;
  std::string parent = path.substr(0, path.find_last_of('/'));
  if (parent.empty()) parent = "/";
  if (!files.count(parent)) {
    add(parent, "");
    files[parent]->directory = true;
  }
}

inline void addDirectory(const std::string& path) {
  if (!files.count(path)) add(path, "");
  files[path]->directory = true;
  files[path]->bytes.clear();
}

}  // namespace fake

class HalFile {
 public:
  std::shared_ptr<fake::Node> node;
  std::string path;
  size_t pos = 0;
  std::vector<std::string> directoryEntries;

  explicit operator bool() const { return bool(node); }
  bool isOpen() const { return bool(node); }
  bool close() {
    ++fake::closeCalls;
    const bool failed = !fake::failClosePath.empty() && path == fake::failClosePath;
    if (failed) fake::failClosePath.clear();
    node.reset();
    directoryEntries.clear();
    return !failed;
  }
  bool isDirectory() const { return node && node->directory; }
  void rewindDirectory() {
    pos = 0;
    directoryEntries.clear();
    if (!isDirectory()) return;
    for (const auto& [name, value] : fake::files) {
      std::string parent = name.substr(0, name.find_last_of('/'));
      if (parent.empty()) parent = "/";
      if (name != path && parent == path) directoryEntries.push_back(name);
    }
  }
  HalFile openNextFile() {
    if (!isDirectory() || pos >= directoryEntries.size()) return {};
    HalFile file;
    file.path = directoryEntries[pos++];
    file.node = fake::files[file.path];
    return file;
  }
  size_t getName(char* out, const size_t size) {
    const std::string name = path.substr(path.find_last_of('/') + 1);
    if (size > 0) {
      std::strncpy(out, name.c_str(), size);
      out[size - 1] = '\0';
    }
    return name.size();
  }
  uint32_t modificationTime() const { return node ? node->time : 0; }
  uint64_t fileSize64() const { return node ? node->bytes.size() : 0; }
  size_t fileSize() const { return static_cast<size_t>(fileSize64()); }
  size_t position() const { return pos; }
  bool seekSet(const size_t offset) {
    if (!node || (!node->directory && offset > node->bytes.size())) return false;
    pos = offset;
    return true;
  }
  bool seek(const size_t offset) { return seekSet(offset); }
  bool seekCur(const size_t offset) { return seekSet(pos + offset); }
  int available() const { return node ? static_cast<int>(node->bytes.size() - std::min(pos, node->bytes.size())) : -1; }
  size_t size() const { return fileSize(); }
  void flush() { ++fake::flushCalls; }
  bool truncate(const size_t size) {
    if (!node || size > node->bytes.size()) return false;
    node->bytes.resize(size);
    pos = std::min(pos, size);
    return true;
  }
  int read(void* out, size_t size) {
    if (size == 0) return 0;
    if (!node) return -1;
    size = std::min(size, node->bytes.size() - std::min(pos, node->bytes.size()));
    std::memcpy(out, node->bytes.data() + std::min(pos, node->bytes.size()), size);
    pos += size;
    return static_cast<int>(size);
  }
  int read() {
    uint8_t byte = 0;
    return read(&byte, 1) == 1 ? byte : -1;
  }
  size_t write(const uint8_t* data, size_t size) {
    if (size == 0) return 0;
    if (!node) return 0;
    node->bytes.resize(std::max(node->bytes.size(), pos + size));
    std::memcpy(node->bytes.data() + pos, data, size);
    pos += size;
    return size;
  }
  size_t write(const void* data, const size_t size) { return write(static_cast<const uint8_t*>(data), size); }
  size_t write(uint8_t data) { return write(&data, 1); }
};

class HalStorage {
 public:
  static HalStorage& getInstance() {
    static HalStorage storage;
    return storage;
  }

  bool exists(const char* path) const { return fake::files.count(path) != 0; }
  bool mkdir(const char* path) {
    fake::addDirectory(path);
    return true;
  }
  HalFile open(const char* path) {
    HalFile file;
    const auto found = fake::files.find(path);
    if (found != fake::files.end()) {
      file.node = found->second;
      file.path = path;
    }
    return file;
  }
  HalFile open(const char* path, const int flags) {
    if (!exists(path) && (flags & O_CREAT)) fake::add(path, "");
    auto file = open(path);
    if (file && (flags & O_TRUNC)) file.node->bytes.clear();
    if (file && (flags & (O_APPEND | O_AT_END))) file.pos = file.node->bytes.size();
    return file;
  }
  bool openFileForRead(const char*, const char* path, HalFile& file) {
    file = open(path);
    return bool(file);
  }
  bool openFileForWrite(const char*, const char* path, HalFile& file) {
    fake::add(path, "");
    file = open(path);
    return true;
  }
  bool writeFile(const char* path, const std::string& content) {
    fake::add(path, content);
    return true;
  }
  bool remove(const char* path) { return fake::files.erase(path) != 0; }
  bool rename(const char* from, const char* to) {
    const std::string source = from;
    const bool partFailure = fake::failPartRename && source.size() >= 5 &&
                             source.compare(source.size() - 5, 5, ".part") == 0;
    if (fake::fail(fake::failRename) || partFailure || !exists(from) || exists(to)) return false;
    std::vector<std::pair<std::string, std::shared_ptr<fake::Node>>> moved;
    moved.reserve(fake::files.size());
    const std::string prefix = std::string(from) + "/";
    for (auto it = fake::files.begin(); it != fake::files.end();) {
      if (it->first == from || it->first.compare(0, prefix.size(), prefix) == 0) {
        moved.emplace_back(std::string(to) + it->first.substr(std::strlen(from)), it->second);
        it = fake::files.erase(it);
      } else {
        ++it;
      }
    }
    for (auto& [path, node] : moved) fake::files[path] = std::move(node);
    return true;
  }
};

#define Storage HalStorage::getInstance()
