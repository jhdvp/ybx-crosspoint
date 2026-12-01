#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <thread>

#include "network/AirDropMemoryGuard.h"

namespace {
constexpr uint32_t kQueueCapacity = 32;

AirDropMemorySnapshot sampleFor(uint32_t sequence) {
  return {static_cast<size_t>(sequence), static_cast<size_t>(sequence ^ 0xA5A5A5A5u),
          static_cast<size_t>(sequence + 0x5A5A5A5Au), static_cast<size_t>(~sequence)};
}

void assertSampleMatchesSequence(const AirDropMemorySnapshot& snapshot, uint32_t sequence) {
  assert(snapshot.internalFree == static_cast<size_t>(sequence));
  assert(snapshot.internalLargest == static_cast<size_t>(sequence ^ 0xA5A5A5A5u));
  assert(snapshot.psramFree == static_cast<size_t>(sequence + 0x5A5A5A5Au));
  assert(snapshot.psramLargest == static_cast<size_t>(~sequence));
}

void testPlaceholderLimits() {
  const AirDropMemorySnapshot healthy{16 * 1024 * 1024, 12 * 1024 * 1024, 8 * 1024 * 1024, 4 * 1024 * 1024};
  const AirDropMemoryLimits measured{64 * 1024, 32 * 1024, 1024 * 1024, 512 * 1024};
  assert(airdropMemoryAllowsStart(healthy, measured));
  assert(airdropMemoryAllowsUpload(healthy, measured));

  // The error screen chooses its wording from kAirDropLimitsUnmeasured, so the flag has to
  // describe the shipped limits rather than a snapshot.
  const bool placeholders = kAirDropPreviewMemoryLimits.minInternalFree == std::numeric_limits<size_t>::max() &&
                            kAirDropPreviewMemoryLimits.minInternalLargest == std::numeric_limits<size_t>::max() &&
                            kAirDropPreviewMemoryLimits.minPsramFree == std::numeric_limits<size_t>::max() &&
                            kAirDropPreviewMemoryLimits.minPsramLargest == std::numeric_limits<size_t>::max();
  assert(placeholders == kAirDropLimitsUnmeasured);
  if (placeholders) {
    assert(!airdropMemoryAllowsStart(healthy, kAirDropPreviewMemoryLimits));
    assert(!airdropMemoryAllowsUpload(healthy, kAirDropPreviewMemoryLimits));
  }
}

void testMemoryLimits() {
  AirDropMemoryLimits limits{64 * 1024, 32 * 1024, 1360 * 1024, 1200 * 1024};
  assert(airdropMemoryAllowsStart({80 * 1024, 40 * 1024, 2 * 1024 * 1024, 1500 * 1024}, limits));
  assert(!airdropMemoryAllowsStart({48 * 1024, 40 * 1024, 2 * 1024 * 1024, 1500 * 1024}, limits));
  assert(!airdropMemoryAllowsStart({80 * 1024, 16 * 1024, 2 * 1024 * 1024, 1500 * 1024}, limits));
  assert(!airdropMemoryAllowsUpload({80 * 1024, 40 * 1024, 1200 * 1024, 1500 * 1024}, limits));
  assert(!airdropMemoryAllowsUpload({80 * 1024, 40 * 1024, 2 * 1024 * 1024, 1100 * 1024}, limits));

  const AirDropMemorySnapshot atLimits{limits.minInternalFree, limits.minInternalLargest, limits.minPsramFree,
                                       limits.minPsramLargest};
  assert(airdropMemoryAllowsStart(atLimits, limits));
  assert(airdropMemoryAllowsUpload(atLimits, limits));

  AirDropMemorySnapshot below = atLimits;
  --below.internalFree;
  assert(!airdropMemoryAllowsStart(below, limits));
  assert(!airdropMemoryAllowsUpload(below, limits));

  below = atLimits;
  --below.internalLargest;
  assert(!airdropMemoryAllowsStart(below, limits));
  assert(!airdropMemoryAllowsUpload(below, limits));

  below = atLimits;
  --below.psramFree;
  assert(!airdropMemoryAllowsStart(below, limits));
  assert(!airdropMemoryAllowsUpload(below, limits));

  below = atLimits;
  --below.psramLargest;
  assert(!airdropMemoryAllowsStart(below, limits));
  assert(!airdropMemoryAllowsUpload(below, limits));
}

void testQueueFifo() {
  AirDropGuardSampleQueue queue;
  AirDropMemorySnapshot snapshot{9, 9, 9, 9};
  uint32_t sequence = 99;
  assert(queue.empty());
  assert(queue.droppedCount() == 0);
  assert(!queue.pop(snapshot, sequence));
  assert(snapshot.internalFree == 9 && snapshot.internalLargest == 9 && snapshot.psramFree == 9 &&
         snapshot.psramLargest == 9);
  assert(sequence == 99);

  for (uint32_t i = 0; i < 3; ++i) queue.push(sampleFor(i));
  assert(!queue.empty());
  for (uint32_t i = 0; i < 3; ++i) {
    assert(queue.pop(snapshot, sequence));
    assert(sequence == i);
    assertSampleMatchesSequence(snapshot, i);
  }
  assert(queue.empty());
  assert(!queue.pop(snapshot, sequence));
}

void testQueueWraparound() {
  AirDropGuardSampleQueue queue;
  AirDropMemorySnapshot snapshot{};
  uint32_t sequence = 0;
  for (uint32_t i = 0; i < kQueueCapacity * 33; ++i) {
    assert(queue.push(sampleFor(i)));
    assert(queue.pop(snapshot, sequence));
    assert(sequence == i);
    assertSampleMatchesSequence(snapshot, i);
  }
  assert(queue.empty());
  assert(queue.droppedCount() == 0);
}

void testQueueFullDropsWithoutOverwrite() {
  AirDropGuardSampleQueue queue;
  for (uint32_t i = 0; i < kQueueCapacity; ++i) assert(queue.push(sampleFor(i)));
  assert(!queue.push(sampleFor(kQueueCapacity)));
  assert(queue.droppedCount() == 1);
  assert(!queue.push(sampleFor(kQueueCapacity + 1)));
  assert(queue.droppedCount() == 2);

  AirDropMemorySnapshot snapshot{};
  uint32_t sequence = 0;
  for (uint32_t i = 0; i < kQueueCapacity; ++i) {
    assert(queue.pop(snapshot, sequence));
    assert(sequence == i);
    assertSampleMatchesSequence(snapshot, i);
  }
  assert(queue.empty());

  assert(queue.push(sampleFor(kQueueCapacity)));
  assert(queue.pop(snapshot, sequence));
  assert(sequence == kQueueCapacity);
  assertSampleMatchesSequence(snapshot, kQueueCapacity);
  assert(queue.droppedCount() == 2);
}

void testQueueReset() {
  AirDropGuardSampleQueue queue;
  for (uint32_t i = 0; i < kQueueCapacity; ++i) assert(queue.push(sampleFor(i)));
  for (uint32_t i = 0; i < 7; ++i) assert(!queue.push(sampleFor(kQueueCapacity + i)));
  assert(queue.droppedCount() == 7);

  queue.reset();
  assert(queue.empty());
  assert(queue.droppedCount() == 0);
  AirDropMemorySnapshot snapshot{};
  uint32_t sequence = 99;
  assert(!queue.pop(snapshot, sequence));
  assert(queue.push(sampleFor(0)));
  assert(queue.pop(snapshot, sequence));
  assert(sequence == 0);
  assertSampleMatchesSequence(snapshot, 0);
}

void testQueueThreadedProducerConsumer() {
  constexpr uint32_t kSampleCount = 50000;
  AirDropGuardSampleQueue queue;
  std::atomic<bool> producerReady{false};
  std::atomic<bool> startConsumer{false};
  std::thread producer([&] {
    uint32_t accepted = 0;
    uint32_t attempts = 0;
    while (accepted < kQueueCapacity && attempts < kQueueCapacity * 2) {
      if (queue.push(sampleFor(accepted))) ++accepted;
      ++attempts;
    }
    assert(accepted == kQueueCapacity);
    assert(!queue.push(sampleFor(accepted)));
    producerReady.store(true, std::memory_order_release);
    while (!startConsumer.load(std::memory_order_acquire)) std::this_thread::yield();

    while (accepted < kSampleCount) {
      if (queue.push(sampleFor(accepted)))
        ++accepted;
      else
        std::this_thread::yield();
    }
  });

  while (!producerReady.load(std::memory_order_acquire)) std::this_thread::yield();
  assert(!queue.empty());
  assert(queue.droppedCount() == 1);
  startConsumer.store(true, std::memory_order_release);

  bool coherent = true;
  uint32_t expectedSequence = 0;
  while (expectedSequence < kSampleCount) {
    AirDropMemorySnapshot snapshot{};
    uint32_t sequence = 0;
    if (!queue.pop(snapshot, sequence)) {
      std::this_thread::yield();
      continue;
    }
    if (sequence != expectedSequence) coherent = false;
    const auto expected = sampleFor(expectedSequence);
    if (snapshot.internalFree != expected.internalFree || snapshot.internalLargest != expected.internalLargest ||
        snapshot.psramFree != expected.psramFree || snapshot.psramLargest != expected.psramLargest)
      coherent = false;
    ++expectedSequence;
  }
  producer.join();
  assert(coherent);
  assert(queue.empty());
  assert(queue.droppedCount() >= 1);
}
}  // namespace

int main() {
  testMemoryLimits();
  testQueueFifo();
  testQueueWraparound();
  testQueueFullDropsWithoutOverwrite();
  testQueueReset();
  testQueueThreadedProducerConsumer();
  return 0;
}
