from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "lib/EpdFont/SdCardFont.cpp").read_text()
body = source.split("bool SdCardFont::loadShapingBlob", 1)[1].split("bool SdCardFont::onShape", 1)[0]
assert "fnv1a(blob, s.shapingBlobLength)" in body
assert "hash mismatch" in body
mismatch = body.split("hash mismatch", 1)[1]
assert "ComplexShaper::deallocate(blob)" in mismatch
assert "ComplexShaper::noteSourceUnavailable()" in mismatch
print("Shaping blob integrity integration: PASS")
