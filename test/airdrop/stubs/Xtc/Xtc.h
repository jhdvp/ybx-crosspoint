#pragma once

#include <cstdint>
#include <string>
#include <utility>

#include "HalStorage.h"

class Xtc {
 public:
  explicit Xtc(std::string filepath, const std::string&) : filepath(std::move(filepath)) {}

  bool load() {
    ++fake::xtcLoadCalls;
    return fake::xtcLoadValid;
  }

  uint16_t getPageWidth() const { return fake::xtcWidth; }
  uint16_t getPageHeight() const { return fake::xtcHeight; }

 private:
  std::string filepath;
};
