from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
header = (ROOT / "lib/hal/HalStorage.h").read_text()
source = (ROOT / "lib/hal/HalStorage.cpp").read_text()
main = (ROOT / "src/main.cpp").read_text()

assert "bool prepareForDeepSleep();" in header
body = source.split("bool HalStorage::prepareForDeepSleep()", 1)[1].split("bool HalStorage::beginUsbDrive", 1)[0]
assert "return SDCard.shutdown();" in body

assert "bool prepareStorageForSleep()" in main
helper = main.split("bool prepareStorageForSleep()", 1)[1].split("void enterDeepSleep", 1)[0]
assert "Storage.prepareForDeepSleep()" in helper
assert "return false" in helper
assert "if (!prepareStorageForSleep()) {" in main
assert main.count("if (prepareStorageForSleep())") >= 3
assert "Storage.prepareForDeepSleep();" not in main

enter = main.split("void enterDeepSleep", 1)[1].split("void setupDisplayAndFonts", 1)[0]
assert enter.index("prepareStorageForSleep()") < enter.index("display.deepSleep()")
assert enter.index("prepareStorageForSleep()") < enter.index("halTiltSensor.deepSleep()")
failure = enter.split("if (!prepareStorageForSleep())", 1)[1].split("halTiltSensor.deepSleep()", 1)[0]
assert "deepSleepInProgress = false" in failure
assert "bleturner::begin" in failure

# An aborted sleep leaves the device awake, so the attempt must be delayed on a
# growing schedule and the user must get back a screen that renders and takes
# input. The sleep screen has neither, and on a board without a home gesture the
# stranded device can only be recovered by pulling the battery.
assert "static constexpr uint32_t kSleepRetryBackoffMs[] = {60000, 300000, 1800000};" in failure
assert "sleepRetryBlockedUntil = millis() + kSleepRetryBackoffMs[tier];" in failure
assert "GUI.drawPopup(renderer, tr(STR_SLEEP_SAVE_FAILED));" in failure
assert "activityManager.goHome();" in failure
# A committed sleep turns the light off; an aborted one owes the user the saved
# preference back, otherwise the reader is simply dark.
assert "Frontlight.setOn(true)" in failure
assert "static unsigned long sleepRetryBlockedUntil = 0;" in main
assert "static uint8_t sleepAbortCount = 0;" in main
timeout = [line for line in main.splitlines() if "sleepTimeoutMs > 0 &&" in line]
assert len(timeout) == 1, timeout
gate = main.split("if (sleepTimeoutMs > 0", 1)[1].split(") {", 1)[0]
# millis() rolls over every ~49.7 days; a plain >= comparison flips with it.
assert "static_cast<int32_t>(millis() - sleepRetryBlockedUntil) >= 0" in gate
assert "millis() - lastActivityTime >= sleepTimeoutMs" in gate

print("Sleep storage sync integration: PASS")
