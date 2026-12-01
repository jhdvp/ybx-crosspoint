from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
header = (ROOT / "lib/hal/HalStorage.h").read_text()
source = (ROOT / "lib/hal/HalStorage.cpp").read_text()
assert "replaceUserFile" in header
body = source.split("bool HalStorage::replaceUserFile(", 1)[1].split("bool HalStorage::rmdir", 1)[0]
assert 'String(path) + ".bak"' in body
assert "backup.length() != pathLength + 4" in body
assert body.index('String(path) + ".bak"') < body.index("SDCard.exists")
# Only an ambiguous sidecar (live file plus backup) is refused. A lone leftover
# from an interrupted publish has to reach replaceFile(), whose recovery heals it;
# refusing it would make that path permanently unwritable.
assert "SDCard.exists(backup.c_str()) && SDCard.exists(path)" in body

for relative in (
    "src/network/WebDAVHandler.cpp",
    "src/network/HttpDownloader.cpp",
    "src/network/CrossPointWebServer.cpp",
    "src/activities/util/BmpViewerActivity.cpp",
    "src/activities/plugins/PluginCatalogActivity.cpp",
    "src/activities/settings/PluginHubInstallActivity.cpp",
):
    text = (ROOT / relative).read_text()
    assert "Storage.replaceUserFile" in text, f"{relative} must preserve user sidecars"
    assert "Storage.replaceFile" not in text, f"{relative} must not use firmware recovery replacement for user files"

print("User file replacement integration: PASS")
