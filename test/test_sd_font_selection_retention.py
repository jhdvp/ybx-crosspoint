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

# The retained retry is one-shot per discovery cycle: a family that is really gone
# must not cost a full card scan on every reader entry.
assert "bool savedFamilyRetried_ = false;" in (ROOT / "src/SdCardFontSystem.h").read_text()
assert refresh.count("savedFamilyRetried_ = false") == 1
retry = ensure.split("!registryWasDirty && wantedFamily[0] != '\\0'", 1)[1].split("\n}", 1)[0]
assert "!savedFamilyRetried_" in retry
assert ensure.index("savedFamilyRetried_ = true") < ensure.index("registry_.discover(&saved)", ensure.index("savedFamilyRetried_ = true"))

installer = (ROOT / "src/FontInstaller.cpp").read_text()
refresh_registry = installer.split("void FontInstaller::refreshRegistry()", 1)[1]
assert "SdCardFontRegistry::SavedFamilies" in refresh_registry
assert "discover(&saved)" in refresh_registry

print("SD font selection retention integration: PASS")
