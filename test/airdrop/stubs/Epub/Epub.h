#pragma once

#include <string>

#include "HalStorage.h"

class Epub {
 public:
  struct SyncMetadata {};

  Epub(std::string filepath, const std::string& cacheDir) : filepath(std::move(filepath)) {
    fake::lastEpubCacheDir = cacheDir;
  }

  bool loadSyncMetadata(SyncMetadata&) {
    ++fake::epubSyncCalls;
    return fake::epubMetadataValid;
  }

  bool loadMetadata(std::string&, std::string&) {
    ++fake::epubCachedCalls;
    return false;
  }

 private:
  std::string filepath;
};
