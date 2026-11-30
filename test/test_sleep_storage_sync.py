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

# An aborted sleep leaves the device awake on the sleep screen, so the panel must
# be parked like any idle screen and the level-triggered timeout must not fire the
# same attempt again on the next loop.
assert "sleepRetryBlockedUntil = millis() + 60000;" in failure
assert "RenderLock idleLock(RenderLock::Mode::Try);" in failure
assert "if (idleLock.ownsLock()) display.controllerIdle();" in failure
assert "static unsigned long sleepRetryBlockedUntil = 0;" in main
timeout = [line for line in main.splitlines() if "sleepTimeoutMs > 0 &&" in line]
assert len(timeout) == 1, timeout
assert "millis() >= sleepRetryBlockedUntil" in timeout[0]
assert "millis() - lastActivityTime >= sleepTimeoutMs" in timeout[0]

print("Sleep storage sync integration: PASS")
