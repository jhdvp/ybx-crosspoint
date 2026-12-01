#if defined(CROSSPOINT_AIRDROP) && CROSSPOINT_AIRDROP

#include "network/AirDropMemoryGuard.h"

bool airdropMemoryAllowsStart(const AirDropMemorySnapshot& snapshot, const AirDropMemoryLimits& limits) {
  return snapshot.internalFree >= limits.minInternalFree && snapshot.internalLargest >= limits.minInternalLargest &&
         snapshot.psramFree >= limits.minPsramFree && snapshot.psramLargest >= limits.minPsramLargest;
}

bool airdropMemoryAllowsUpload(const AirDropMemorySnapshot& snapshot, const AirDropMemoryLimits& limits) {
  return airdropMemoryAllowsStart(snapshot, limits);
}

// The release/acquire index pair publishes each snapshot and protects slot reuse.
bool AirDropGuardSampleQueue::push(const AirDropMemorySnapshot& snapshot) {
  const uint32_t write = writeIndex.load(std::memory_order_relaxed);
  const uint32_t read = readIndex.load(std::memory_order_acquire);
  if (write - read >= kCapacity) {
    dropped.fetch_add(1, std::memory_order_relaxed);
    return false;
  }
  samples_[write & kIndexMask] = snapshot;
  writeIndex.store(write + 1, std::memory_order_release);
  return true;
}

bool AirDropGuardSampleQueue::pop(AirDropMemorySnapshot& snapshot, uint32_t& sequence) {
  const uint32_t read = readIndex.load(std::memory_order_relaxed);
  const uint32_t write = writeIndex.load(std::memory_order_acquire);
  if (read == write) return false;
  snapshot = samples_[read & kIndexMask];
  sequence = read;
  readIndex.store(read + 1, std::memory_order_release);
  return true;
}

uint32_t AirDropGuardSampleQueue::droppedCount() const { return dropped.load(std::memory_order_relaxed); }

bool AirDropGuardSampleQueue::empty() const {
  const uint32_t write = writeIndex.load(std::memory_order_acquire);
  const uint32_t read = readIndex.load(std::memory_order_acquire);
  return write == read;
}

void AirDropGuardSampleQueue::reset() {
  samples_ = {};
  writeIndex.store(0, std::memory_order_relaxed);
  readIndex.store(0, std::memory_order_relaxed);
  dropped.store(0, std::memory_order_relaxed);
}

#endif
