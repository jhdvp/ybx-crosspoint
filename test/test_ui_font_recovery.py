from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/activities/ActivityManager.cpp").read_text()
loop = source.split("void ActivityManager::loop()", 1)[1]
recovery = loop.index("sdFontSystem.uiTtfFailed()")
exclusive = loop.index("requiresExclusiveStorageLoop()")
assert recovery > exclusive, "UI font recovery must not run while an activity owns exclusive storage"
print("UI font recovery storage guard: PASS")
