#pragma once

#include <cstdint>

// Host stand-in for the Arduino ESP object used by ComplexShaper.
struct EspHostStub {
  uint32_t getFreeHeap() const { return UINT32_MAX; }
  uint32_t getMaxAllocHeap() const { return UINT32_MAX; }
};

inline EspHostStub ESP;
inline unsigned long millis() { return 0; }
