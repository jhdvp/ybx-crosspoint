from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/SdCardFontSystem.cpp").read_text()
assert "SdCardFontRegistry::SavedFamilies" in source
assert "discover(&saved)" in source
assert "SETTINGS.sdFontFamilyName" in source.split("SdCardFontRegistry::SavedFamilies", 1)[1].split(";", 1)[0]
assert "saved.readerUnavailable" in source
assert "preserving" in source.lower()

refresh = source.split("void SdCardFontSystem::refreshIfDirty()", 1)[1].split("void SdCardFontSystem::ensureLoaded", 1)[0]
assert "SdCardFontRegistry::SavedFamilies" in refresh
assert "discover(&saved)" in refresh

begin = source.split("void SdCardFontSystem::begin", 1)[1].split("void SdCardFontSystem::refreshIfDirty", 1)[0]
assert begin.index("saved.readerUnavailable") < begin.index("SETTINGS.clearSdFontFamily()", begin.index("saved.readerUnavailable"))

ensure = source.split("void SdCardFontSystem::ensureLoaded", 1)[1].split("void SdCardFontSystem::setupUiFallbacks", 1)[0]
assert "saved.readerUnavailable" in ensure
assert "!registryWasDirty" in ensure
assert "findFamily(wantedFamily) == nullptr" in ensure
assert ensure.index("saved.readerUnavailable") < ensure.index("SETTINGS.clearSdFontFamily()", ensure.index("saved.readerUnavailable"))

print("SD font selection retention integration: PASS")
