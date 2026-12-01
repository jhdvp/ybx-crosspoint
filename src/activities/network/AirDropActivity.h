#pragma once

#include "network/AirDropBuildConfig.h"

#if CROSSPOINT_AIRDROP
#include <ESP32Drop.h>
#include <HalStorage.h>
#include <airdrop/core/ad_cpio_stream.h>

#include <atomic>

#include "activities/Activity.h"
#include "components/OptionPopup.h"
#include "network/AirDropImportRouter.h"
#include "network/AirDropMemoryGuard.h"

class AirDropActivity final : public Activity {
 public:
  AirDropActivity(GfxRenderer& renderer, MappedInputManager& input) : Activity("AirDrop", renderer, input) {}
  void onEnter() override;
  void onExit() override;
  void loop() override;
  void render(RenderLock&&) override;
  bool preventAutoSleep() override { return true; }
  bool skipLoopDelay() override { return true; }

 private:
  enum class State { Waiting, Asking, Receiving, Saved, TooLarge, Error };
  State state = State::Waiting;
  AdAskInfo approvedRequest{};
  uint32_t nextFileIndex = 0;
  bool radioStarted = false, receiverStarted = false, leaving = false, popupNeedsUpdate = false;
  uint32_t startedAt = 0, lastStats = 0, observedErrors = 0;
  uint32_t lastTransferActivity = 0;
  OptionPopup popup;
  AdStatus stats{};
  uint32_t observedLimitRejections = 0;
  uint32_t savedCount = 0, rejectedCount = 0, failedCount = 0;
  char savedPath[320]{}, statusLine[512]{};
#if defined(CROSSPOINT_AIRDROP_MEASURE_ONLY) && CROSSPOINT_AIRDROP_MEASURE_ONLY == 1
  char measurementStatus[640]{};
#endif
  bool answerRequest(bool accept);
  void showState();
  void stop();
  AirDropMemorySnapshot readMemorySnapshot();
  void sampleMemory(const char* phase);
  void recordMemorySnapshot(const char* phase, const AirDropMemorySnapshot& snapshot, uint32_t guardSequence = 0);
  void drainGuardSamples();
  void logMemorySnapshot(const char* phase, uint32_t sequence) const;
  void captureStackHighWater();
  static bool measurementOnly();
  static constexpr uint32_t RECEIVE_LIMIT = 30u * 1024u * 1024u;
  AdCpioStream archive;
  HalFile output;
  HalFile diagnostics;
  bool diagnosticsFailed = false;
  uint32_t diagnosticBytes = 0, lastDiagnostic = 0, lastProgressDraw = 0;
  void recordDiagnostics(bool force);
  AirDropImportPaths importPaths{};
  AirDropFileKind importKind = AirDropFileKind::Unsupported;
  uint32_t expectedSize = 0, writtenSize = 0, maxWriteMs = 0;
  bool beginFile(const char* name, uint32_t len);
  bool writeFile(const uint8_t* data, uint32_t len);
  bool endFile();
  void abortFile();
  static bool receiveStream(void* ctx, AdStreamEvent event, const uint8_t* data, uint32_t len);
  static bool uploadGuard(void* context);
  std::atomic<size_t> memoryInternalFree{0}, memoryInternalLargest{0}, memoryPsramFree{0}, memoryPsramLargest{0};
  std::atomic<const char*> memoryPhase{"uninitialized"};
  std::atomic<uint32_t> memoryGuardSamples{0};
  std::atomic<bool> memoryGuardDenied{false};
  AirDropGuardSampleQueue guardSamples;
  uint32_t memoryGuardSequence = 0;
  uint32_t observedGuardDrops = 0;
  size_t tcpListenStackMinFree = 0, awdlProcStackMinFree = 0, awdlCadStackMinFree = 0;
};
#endif
