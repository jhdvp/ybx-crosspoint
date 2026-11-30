from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

main = (ROOT / "src/main.cpp").read_text()
assert "while (WiFi.status() != WL_CONNECTED && static_cast<int32_t>(millis() - joinDeadline) < 0)" in main

reader = (ROOT / "src/activities/reader/EpubReaderActivity.cpp").read_text()
prepare = reader[reader.index("void EpubReaderActivity::prepareForSleep() {"):
                reader.index("void EpubReaderActivity::onExit() {")]
assert "syncEngine::syncAllowed()" in prepare

sleep = (ROOT / "src/sync/SyncOnSleep.cpp").read_text()
assert sleep.count("syncAllowed()") >= 3

print("Sync-on-sleep policy integration: PASS")
