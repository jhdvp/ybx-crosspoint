#pragma once

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <limits>

struct AirDropMemorySnapshot {
  size_t internalFree;
  size_t internalLargest;
  size_t psramFree;
  size_t psramLargest;
};

struct AirDropMemoryLimits {
  size_t minInternalFree;
  size_t minInternalLargest;
  size_t minPsramFree;
  size_t minPsramLargest;
};

// Provisional limits reject every real snapshot until X4 Pro margins are measured.
inline constexpr AirDropMemoryLimits kAirDropPreviewMemoryLimits{
    std::numeric_limits<size_t>::max(), std::numeric_limits<size_t>::max(), std::numeric_limits<size_t>::max(),
    std::numeric_limits<size_t>::max()};

bool airdropMemoryAllowsStart(const AirDropMemorySnapshot& snapshot, const AirDropMemoryLimits& limits);
bool airdropMemoryAllowsUpload(const AirDropMemorySnapshot& snapshot, const AirDropMemoryLimits& limits);

// Fixed-capacity single-producer/single-consumer queue; full pushes are dropped.
class AirDropGuardSampleQueue {
 public:
  bool push(const AirDropMemorySnapshot& snapshot);
  bool pop(AirDropMemorySnapshot& snapshot, uint32_t& sequence);
  uint32_t droppedCount() const;
  bool empty() const;
  // Call only while the producer and consumer are stopped.
  void reset();

 private:
  static constexpr uint32_t kCapacity = 32;
  static constexpr uint32_t kIndexMask = kCapacity - 1;

  std::array<AirDropMemorySnapshot, kCapacity> samples_{};
  std::atomic<uint32_t> writeIndex{0};
  std::atomic<uint32_t> readIndex{0};
  std::atomic<uint32_t> dropped{0};
};
