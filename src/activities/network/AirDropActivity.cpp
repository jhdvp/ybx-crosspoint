#include "AirDropActivity.h"
#if CROSSPOINT_AIRDROP
#include <FontCacheManager.h>
#include <HalMemory.h>
#include <HalPowerManager.h>
#include <HalStorage.h>
#include <I18n.h>
#include <LibraryBuilder.h>
#include <WiFi.h>
#include <freertos/task.h>

#include <algorithm>
#include <cstring>

#include "SilentRestart.h"
#include "components/UITheme.h"
#include "fontIds.h"
#include "network/AirDropConsent.h"
#include "network/AirDropStorage.h"

bool AirDropActivity::measurementOnly() {
#if defined(CROSSPOINT_AIRDROP_MEASURE_ONLY) && CROSSPOINT_AIRDROP_MEASURE_ONLY == 1
  return true;
#else
  return false;
#endif
}

AirDropMemorySnapshot AirDropActivity::readMemorySnapshot() {
  const auto internal = HalMemory::getInternalHeap();
  const auto psram = HalMemory::getPsramHeap();
  return {internal.freeBytes, internal.largestBlockBytes, psram.freeBytes, psram.largestBlockBytes};
}

void AirDropActivity::sampleMemory(const char* phase) {
  const auto snapshot = readMemorySnapshot();
  recordMemorySnapshot(phase, snapshot);
}

void AirDropActivity::recordMemorySnapshot(const char* phase, const AirDropMemorySnapshot& snapshot,
                                           uint32_t guardSequence) {
  memoryInternalFree.store(snapshot.internalFree);
  memoryInternalLargest.store(snapshot.internalLargest);
  memoryPsramFree.store(snapshot.psramFree);
  memoryPsramLargest.store(snapshot.psramLargest);
  memoryPhase.store(phase);
  memoryGuardSequence = guardSequence;
  logMemorySnapshot(phase, guardSequence);
  recordDiagnostics(true);
}

void AirDropActivity::logMemorySnapshot(const char* phase, uint32_t sequence) const {
  LOG_INF("AIRDROP",
          "Memory phase=%s sequence=%u dropped=%u samples=%u internal=%zu largest=%zu psram=%zu psramLargest=%zu",
          phase, sequence, guardSamples.droppedCount(), memoryGuardSamples.load(), memoryInternalFree.load(),
          memoryInternalLargest.load(), memoryPsramFree.load(), memoryPsramLargest.load());
}

void AirDropActivity::drainGuardSamples() {
  AirDropMemorySnapshot snapshot{};
  uint32_t sequence = 0;
  while (guardSamples.pop(snapshot, sequence)) recordMemorySnapshot("upload-guard", snapshot, sequence);

  const uint32_t dropped = guardSamples.droppedCount();
  if (dropped != observedGuardDrops) {
    observedGuardDrops = dropped;
    LOG_INF("AIRDROP", "Memory guard dropped samples=%u", dropped);
    recordDiagnostics(true);
  }
}

void AirDropActivity::captureStackHighWater() {
  const auto capture = [](const char* name, size_t& destination) {
    const TaskHandle_t handle = xTaskGetHandle(name);
    if (handle) destination = uxTaskGetStackHighWaterMark(handle);
  };
  capture("tcp_listen", tcpListenStackMinFree);
  capture("awdl_proc", awdlProcStackMinFree);
  capture("awdl_cad", awdlCadStackMinFree);
  LOG_INF("AIRDROP", "Stack min-free bytes tcp_listen=%zu awdl_proc=%zu awdl_cad=%zu", tcpListenStackMinFree,
          awdlProcStackMinFree, awdlCadStackMinFree);
}

bool AirDropActivity::uploadGuard(void* context) {
  auto* self = static_cast<AirDropActivity*>(context);
  const auto snapshot = self->readMemorySnapshot();
  const bool allowed = measurementOnly() || airdropMemoryAllowsUpload(snapshot, kAirDropPreviewMemoryLimits);
  self->memoryGuardDenied.store(!allowed, std::memory_order_relaxed);
  self->memoryGuardSamples.fetch_add(1, std::memory_order_relaxed);
  self->guardSamples.push(snapshot);
  return allowed;
}

void AirDropActivity::onEnter() {
  Activity::onEnter();
  savedCount = 0;
  rejectedCount = 0;
  failedCount = 0;
  savedPath[0] = '\0';
  radioStarted = false;
  receiverStarted = false;
  diagnosticsFailed = false;
  diagnosticBytes = 0;
  lastDiagnostic = 0;
  guardSamples.reset();
  memoryGuardSamples.store(0);
  memoryGuardSequence = 0;
  observedGuardDrops = 0;
  memoryGuardDenied.store(false);
  tcpListenStackMinFree = 0;
  awdlProcStackMinFree = 0;
  awdlCadStackMinFree = 0;
  sampleMemory("entry");
  if (auto* cache = renderer.getFontCacheManager()) cache->releaseSdFontCaches();
  WiFi.mode(WIFI_OFF);
  powerManager.setPowerSaving(false);
  startedAt = millis();
  sampleMemory("font-cache-release");
  LOG_INF("AIRDROP", "Storage ready=%d root=%d", Storage.ready(), Storage.exists("/"));
  if (!Storage.ensureDirectoryExists("/Books") || !Storage.ensureDirectoryExists("/AirDrop")) {
    LOG_ERR("AIRDROP", "Cannot create destination directories before radio startup");
    state = State::Error;
    showState();
    return;
  }
  airdropCleanupStale("/Books");
  airdropCleanupStale("/AirDrop");
  diagnostics = Storage.open("/AirDrop/last-transfer.log", O_RDWR | O_CREAT | O_TRUNC);
  diagnosticsFailed = !diagnostics;
  recordDiagnostics(true);
  const auto startSnapshot = readMemorySnapshot();
  const bool startAllowed = measurementOnly() || airdropMemoryAllowsStart(startSnapshot, kAirDropPreviewMemoryLimits);
  memoryGuardDenied.store(!startAllowed);
  recordMemorySnapshot("start-guard", startSnapshot);
  if (!startAllowed) {
    LOG_ERR("AIRDROP", "Memory guard rejected AirDrop start");
    state = State::Error;
    showState();
    return;
  }
  const bool tlsReady = ad_prepare_tls();
  sampleMemory("tls");
  if (!tlsReady) {
    ad_end();
    state = State::Error;
    showState();
    return;
  }
  radioStarted = awdl_begin() == ESP_OK;
  sampleMemory("awdl");
  if (!radioStarted) {
    LOG_ERR("AIRDROP", "Radio startup failed; restarting to release partial initialization");
    silentRestart();
    return;
  }
  ad_on_stream(&AirDropActivity::receiveStream, this);
  ad_on_upload_guard(&AirDropActivity::uploadGuard, this);
  receiverStarted = ad_begin(RECEIVE_LIMIT) == 0;
  if (!receiverStarted) {
    ad_end();
    state = State::Error;
  } else {
    ad_stats_read(&stats);
    observedErrors = stats.file_err;
    observedLimitRejections = stats.limit_rejections;
  }
  showState();
}
void AirDropActivity::stop() {
  approvedRequest = AdAskInfo{};
  nextFileIndex = 0;
  drainGuardSamples();
  captureStackHighWater();
  sampleMemory("before-teardown");
  if (receiverStarted && !ad_end()) {
    LOG_ERR("AIRDROP", "Listener did not stop; restarting safely");
    silentRestart();
    return;
  }
  receiverStarted = false;
  drainGuardSamples();
  ad_stats_read(&stats);
  sampleMemory("listener-stopped");
  if (radioStarted && awdl_end() != ESP_OK) {
    LOG_ERR("AIRDROP", "Radio did not stop; restarting safely");
    silentRestart();
    return;
  }
  radioStarted = false;
  sampleMemory("stopped");
  if (diagnostics) diagnostics.close();
  if (output || importPaths.staging[0] != '\0') ++failedCount;
  abortFile();
}
void AirDropActivity::onExit() {
  stop();
  powerManager.setPowerSaving(true);
  Activity::onExit();
}
bool AirDropActivity::answerRequest(bool accept) {
  if (state != State::Asking || !ad_request_pending()) {
    approvedRequest = AdAskInfo{};
    nextFileIndex = 0;
    return false;
  }
  if (!ad_request_info(&approvedRequest) || !airdropValidateRequest(approvedRequest)) {
    ad_request_answer(false);
    approvedRequest = AdAskInfo{};
    nextFileIndex = 0;
    state = State::Error;
    popupNeedsUpdate = true;
    return false;
  }
  nextFileIndex = 0;
  if (!ad_request_answer(accept)) {
    approvedRequest = AdAskInfo{};
    nextFileIndex = 0;
    return false;
  }
  if (!accept) approvedRequest = AdAskInfo{};
  if (accept) {
    sampleMemory("accept");
    stats.rx_bytes = 0;
    writtenSize = 0;
    maxWriteMs = 0;
    savedCount = 0;
    rejectedCount = 0;
    failedCount = 0;
    savedPath[0] = '\0';
  }
  state = accept ? State::Receiving : State::Waiting;
  lastTransferActivity = accept ? millis() : 0;
  lastProgressDraw = millis();
  popupNeedsUpdate = true;
  return true;
}
void AirDropActivity::showState() {
  popupNeedsUpdate = false;
  char resultLine[96];
  snprintf(resultLine, sizeof(resultLine), tr(STR_AIRDROP_RESULT), static_cast<unsigned>(savedCount),
           static_cast<unsigned>(rejectedCount), static_cast<unsigned>(failedCount));
  const char* body = nullptr;
  switch (state) {
    case State::Waiting:
      snprintf(statusLine, sizeof(statusLine), tr(STR_AIRDROP_WAITING), ad_receiver_name());
      body = statusLine;
      break;
    case State::Asking: {
      if (ad_request_info(&approvedRequest)) {
        const auto totalBytes = static_cast<unsigned long long>(approvedRequest.totalBytes);
        if (approvedRequest.fileCount > 1)
          snprintf(statusLine, sizeof(statusLine), tr(STR_AIRDROP_ASK_FILES),
                   static_cast<unsigned>(approvedRequest.fileCount), approvedRequest.filename, totalBytes);
        else
          snprintf(statusLine, sizeof(statusLine), tr(STR_AIRDROP_ASK_FILE), approvedRequest.filename,
                   static_cast<unsigned>(approvedRequest.fileCount), totalBytes);
        body = statusLine;
      } else
        body = tr(STR_AIRDROP_ASK);
      break;
    }
    case State::TooLarge:
      body = tr(STR_AIRDROP_TOO_LARGE);
      break;
    case State::Receiving:
      snprintf(statusLine, sizeof(statusLine), "%s\n%lu KiB / %lu KiB%s%s",
               stats.upload_pending || stats.rx_bytes ? tr(STR_AIRDROP_PROGRESS) : tr(STR_AIRDROP_WAIT_UPLOAD),
               static_cast<unsigned long>(stats.rx_bytes / 1024), static_cast<unsigned long>(writtenSize / 1024),
               diagnosticsFailed ? "\n" : "", diagnosticsFailed ? tr(STR_AIRDROP_LOG_UNAVAILABLE) : "");
      body = statusLine;
      break;
    case State::Saved:
      snprintf(statusLine, sizeof(statusLine), "%s\n%s", savedPath, resultLine);
      body = statusLine;
      break;
    case State::Error:
      // Placeholder limits reject every snapshot, so a denial there describes the build,
      // not this device's memory.
      snprintf(statusLine, sizeof(statusLine), "%s\n%s\n%s",
               memoryGuardDenied.load() ? (kAirDropLimitsUnmeasured ? tr(STR_AIRDROP_DISABLED) : tr(STR_AIRDROP_MEMORY))
                                        : tr(STR_AIRDROP_FAILED),
               resultLine, diagnosticsFailed ? tr(STR_AIRDROP_LOG_UNAVAILABLE) : tr(STR_AIRDROP_LOG_HINT));
      body = statusLine;
      break;
  }
#if defined(CROSSPOINT_AIRDROP_MEASURE_ONLY) && CROSSPOINT_AIRDROP_MEASURE_ONLY == 1
  if (body) {
    snprintf(measurementStatus, sizeof(measurementStatus), "%s\n%s", body, tr(STR_AIRDROP_MEASURE_ONLY));
    body = measurementStatus;
  }
#endif
  const char* options[] = {tr(STR_AIRDROP_STOP), tr(STR_AIRDROP_OPEN)};
  int count = state == State::Saved ? 2 : 1;
  if (state == State::Asking) {
    options[0] = tr(STR_AIRDROP_DECLINE);
    options[1] = tr(STR_AIRDROP_ACCEPT);
    count = 2;
  }
  if (state == State::TooLarge) options[0] = tr(STR_OK_BUTTON);
  popup.show(tr(STR_AIRDROP), body, options, count, 0, [this](int index) {
    if (state == State::TooLarge) {
      state = State::Waiting;
      popupNeedsUpdate = true;
    } else if (state == State::Asking) {
      answerRequest(index == 1);
    } else {
      leaving = true;
      if (state == State::Saved && index == 1) {
        stop();
        char directory[sizeof(savedPath)];
        snprintf(directory, sizeof(directory), "%s", savedPath);
        char* slash = std::strrchr(directory, '/');
        if (slash != nullptr) *slash = '\0';
        // The file browser opens books and sends images through BmpViewerActivity.
        activityManager.goToFileBrowser(directory[0] != '\0' ? directory : "/AirDrop");
      } else
        activityManager.goHome();
    }
  });
  requestUpdate();
}
bool AirDropActivity::receiveStream(void* ctx, AdStreamEvent event, const uint8_t* data, uint32_t len) {
  auto* self = static_cast<AirDropActivity*>(ctx);
  switch (event) {
    case AdStreamEvent::Begin:
      if (self->output || self->importPaths.staging[0] != '\0') ++self->failedCount;
      self->abortFile();
      self->archive.reset({self,
                           [](void* p, const char* name, uint32_t size) {
                             return static_cast<AirDropActivity*>(p)->beginFile(name, size);
                           },
                           [](void* p, const uint8_t* bytes, uint32_t size) {
                             return static_cast<AirDropActivity*>(p)->writeFile(bytes, size);
                           },
                           [](void* p) { return static_cast<AirDropActivity*>(p)->endFile(); }},
                          RECEIVE_LIMIT);
      return true;
    case AdStreamEvent::Data: {
      const bool ok = self->archive.feed(data, len);
      if (!ok && self->archive.tooLarge()) ad_reject_too_large();
      return ok;
    }
    case AdStreamEvent::Finish:
      if (!self->archive.complete()) return false;
      if (self->approvedRequest.fileCount == 0 || self->nextFileIndex != self->approvedRequest.fileCount) {
        self->approvedRequest = AdAskInfo{};
        self->nextFileIndex = 0;
        self->state = State::Error;
        return false;
      }
      self->approvedRequest = AdAskInfo{};
      self->nextFileIndex = 0;
      self->state = State::Saved;
      return true;
    case AdStreamEvent::Abort:
      if (self->output || self->importPaths.staging[0] != '\0') ++self->failedCount;
      self->abortFile();
      self->approvedRequest = AdAskInfo{};
      self->nextFileIndex = 0;
      if (self->state != State::TooLarge) self->state = State::Error;
      return true;
  }
  return false;
}
void AirDropActivity::abortFile() {
  if (output) output.close();
  if (importPaths.staging[0] != '\0') Storage.remove(importPaths.staging);
  importPaths = AirDropImportPaths{};
  importKind = AirDropFileKind::Unsupported;
}
bool AirDropActivity::beginFile(const char* name, uint32_t len) {
  if (!airdropManifestMatches(approvedRequest, nextFileIndex, name, len)) {
    ++rejectedCount;
    return false;
  }
  LOG_INF("AIRDROP", "Begin file index=%u bytes=%u", nextFileIndex, len);
  if (!name || !*name || !strcmp(name, ".") || !strcmp(name, "..")) {
    ++rejectedCount;
    return false;
  }
  for (const unsigned char* p = reinterpret_cast<const unsigned char*>(name); *p; ++p) {
    if (*p < 32 || *p == '/' || *p == '\\' || *p == ':') {
      ++rejectedCount;
      return false;
    }
  }
  if (!airdropSelectImportPaths(name, importPaths, importKind)) {
    ++rejectedCount;
    importPaths = AirDropImportPaths{};
    importKind = AirDropFileKind::Unsupported;
    return false;
  }
  output = Storage.open(importPaths.staging, O_RDWR | O_CREAT | O_TRUNC);
  if (!output) {
    ++failedCount;
    Storage.remove(importPaths.staging);
    importPaths = AirDropImportPaths{};
    importKind = AirDropFileKind::Unsupported;
    return false;
  }
  expectedSize = len;
  writtenSize = 0;
  return true;
}
bool AirDropActivity::writeFile(const uint8_t* data, uint32_t len) {
  if (!output || writtenSize > expectedSize || len > expectedSize - writtenSize) {
    ++failedCount;
    abortFile();
    return false;
  }
  for (uint32_t offset = 0; offset < len;) {
    const size_t chunk = std::min<uint32_t>(4096, len - offset);
    const uint32_t writeStarted = millis();
    const size_t saved = output.write(data + offset, chunk);
    maxWriteMs = std::max<uint32_t>(maxWriteMs, millis() - writeStarted);
    if (saved != chunk) {
      ++failedCount;
      abortFile();
      return false;
    }
    offset += chunk;
    writtenSize += chunk;
    delay(1);
  }
  return true;
}
bool AirDropActivity::endFile() {
  if (!output) {
    if (importPaths.staging[0] != '\0') ++failedCount;
    abortFile();
    return false;
  }
  if (!airdropCommitStaged(importPaths, output, expectedSize)) {
    ++failedCount;
    abortFile();
    return false;
  }

  const AirDropFileKind savedKind = importKind;
  snprintf(savedPath, sizeof(savedPath), "%s", importPaths.destination);
  if (savedKind == AirDropFileKind::Book && !library::markLibraryIndexDirty()) {
    LOG_ERR("AIRDROP", "Saved book but could not mark library index dirty");
  }
  ++savedCount;
  ++nextFileIndex;
  sampleMemory("file-commit");
  importPaths = AirDropImportPaths{};
  importKind = AirDropFileKind::Unsupported;
  LOG_INF("AIRDROP", "Saved file index=%u bytes=%u", nextFileIndex - 1, expectedSize);
  return true;
}

void AirDropActivity::recordDiagnostics(bool force) {
  if (!diagnostics || (!force && millis() - lastDiagnostic < 10000)) return;
  lastDiagnostic = millis();
  AwdlTransportStats radio{};
  if (radioStarted) awdl_transport_stats(&radio);
  char line[320];
  const int n = snprintf(
      line, sizeof(line),
      "%lu phase=%s state=%u wait=%u upload=%u rx=%lu saved=%lu written=%lu mem=%zu/%zu/%zu/%zu "
      "stack=%zu/%zu/%zu guard=%u/%u seq=%u dropped=%u reason=%s wire=%lu tcp=%lu tls=%lu fail=%lu/%d ask=%lu err=%lu "
      "lock=%u mask=%04x drop=%lu q=%u flight=%u ackskip=%lu txdrop=%lu sdms=%lu\n",
      static_cast<unsigned long>(millis()), memoryPhase.load(), static_cast<unsigned>(state),
      static_cast<unsigned>(stats.awaiting_upload), static_cast<unsigned>(stats.upload_pending),
      static_cast<unsigned long>(stats.rx_bytes), static_cast<unsigned long>(writtenSize), memoryInternalFree.load(),
      memoryInternalLargest.load(), memoryPsramFree.load(), memoryPsramLargest.load(), tcpListenStackMinFree,
      awdlProcStackMinFree, awdlCadStackMinFree, memoryGuardSamples.load(), memoryGuardDenied.load() ? 1u : 0u,
      memoryGuardSequence, guardSamples.droppedCount(), stats.file_errmsg,
      static_cast<unsigned long>(stats.socket_rx_bytes), static_cast<unsigned long>(stats.tcp_accept),
      static_cast<unsigned long>(stats.tls_ok), static_cast<unsigned long>(stats.tls_failures), stats.last_tls_error,
      static_cast<unsigned long>(stats.ask_ok), static_cast<unsigned long>(stats.file_err),
      static_cast<unsigned>(radio.locked), static_cast<unsigned>(radio.channelMask),
      static_cast<unsigned long>(radio.ringDrops), static_cast<unsigned>(radio.queued),
      static_cast<unsigned>(radio.inflight), static_cast<unsigned long>(radio.acksSkipped),
      static_cast<unsigned long>(radio.txQueueDrops), static_cast<unsigned long>(maxWriteMs));
  if (n >= static_cast<int>(sizeof(line))) line[sizeof(line) - 2] = '\n';
  const size_t bytes = n > 0 ? std::min<size_t>(n, sizeof(line) - 1) : 0;
  if (diagnosticBytes + bytes > 32768) {
    diagnostics.close();
    return;
  }
  if (!bytes || diagnostics.write(line, bytes) != bytes) {
    diagnosticsFailed = true;
    popupNeedsUpdate = true;
    diagnostics.close();
    return;
  }
  diagnosticBytes += bytes;
  diagnostics.flush();
}

void AirDropActivity::loop() {
  if (leaving) return;
  const auto before = state;
  if (receiverStarted) {
    ad_poll();
    if (ad_request_pending()) {
      if (state != State::Asking) sampleMemory("ask");
      state = State::Asking;
    } else if (state == State::Asking) {
      approvedRequest = AdAskInfo{};
      nextFileIndex = 0;
      state = State::Waiting;
    }
    drainGuardSamples();
    if (millis() - lastStats > 1000) {
      lastStats = millis();
      ad_stats_read(&stats);
      if (stats.file_err != observedErrors) {
        observedErrors = stats.file_err;
        approvedRequest = AdAskInfo{};
        nextFileIndex = 0;
        if (state != State::TooLarge) state = State::Error;
      }
      if (stats.limit_rejections != observedLimitRejections) {
        observedLimitRejections = stats.limit_rejections;
        approvedRequest = AdAskInfo{};
        nextFileIndex = 0;
        state = State::TooLarge;
      }
      if (state == State::Receiving) {
        if (stats.rx_active || ad_upload_pending()) {
          lastTransferActivity = millis();
        } else if (lastTransferActivity != 0 && millis() - lastTransferActivity >= 30000) {
          // The sender can abandon the connection after consent; do not hold the radio and screen forever.
          state = State::Waiting;
          approvedRequest = AdAskInfo{};
          nextFileIndex = 0;
          lastTransferActivity = 0;
          popupNeedsUpdate = true;
        }
      }
      recordDiagnostics(state != before);
      if (state == State::Receiving && millis() - lastProgressDraw >= 10000) {
        lastProgressDraw = millis();
        popupNeedsUpdate = true;
      }
      LOG_DBG("AIRDROP", "discover=%u ask=%u rx=%u saved=%u internal=%zu largest=%zu psram=%zu psramLargest=%zu",
              stats.discover_ok, stats.ask_ok, stats.rx_bytes, savedCount, memoryInternalFree.load(),
              memoryInternalLargest.load(), memoryPsramFree.load(), memoryPsramLargest.load());
    }
  }
  if (state != before || popupNeedsUpdate) {
    RenderLock lock;
    showState();
  }
  if (millis() - startedAt >= 600000 && state == State::Waiting && !ad_upload_pending()) {
    leaving = true;
    activityManager.goHome();
    return;
  }
  {
    RenderLock lock;
    const auto beforeInput = state;
    popup.handleInput(mappedInput, [this] { requestUpdate(); });
    if (state != beforeInput && !leaving) showState();
    if (!popup.isActive() && !leaving) {
      if (state == State::Asking) {
        answerRequest(false);
        state = State::Waiting;
        showState();
      } else {
        leaving = true;
        activityManager.goHome();
      }
    }
  }
  delay(5);
}
void AirDropActivity::render(RenderLock&&) {
  renderer.clearScreen();
  if (popup.processRender(renderer, mappedInput)) return;
  renderer.displayBuffer();
}
#endif
