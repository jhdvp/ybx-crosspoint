from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
section = (ROOT / "lib/Epub/Epub/Section.cpp").read_text()
reader = (ROOT / "src/activities/reader/EpubReaderActivity.cpp").read_text()
book_fonts = (ROOT / "src/BookFontSystem.cpp").read_text()

assert "SECTION_FILE_VERSION = 78" in section
assert "serialization::writePod(file, spec.contentKey)" in section
assert "serialization::readPod(file, fileContentKey)" in section
assert "spec.contentKey != fileContentKey" in section
assert "if (spec.contentKey == 0)" in section
assert "Cannot build section cache without EPUB content identity" in section
assert "spec.contentKey = epub ? epub->getContentKey() : 0" in reader
assert "contentKey_ >> shift" in book_fonts

print("Section content identity integration: PASS")
