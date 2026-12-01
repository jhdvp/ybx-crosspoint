#pragma once

#include <Arduino.h>

#include <cstddef>
#include <cstdint>

struct HalMemory {
  struct HeapInfo {
    size_t freeBytes;
    size_t largestBlockBytes;
    HeapInfo() : freeBytes(UINT32_MAX), largestBlockBytes(UINT32_MAX) {}
  };

  static inline HeapInfo psram;
  static inline HeapInfo internal;

  static HeapInfo getPsramHeap() { return psram; }
  static HeapInfo getInternalHeap() { return internal; }
};
