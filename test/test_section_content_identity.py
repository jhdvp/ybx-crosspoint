from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
section = (ROOT / "lib/Epub/Epub/Section.cpp").read_text()
reader = (ROOT / "src/activities/reader/EpubReaderActivity.cpp").read_text()
book_fonts = (ROOT / "src/BookFontSystem.cpp").read_text()
epub = (ROOT / "lib/Epub/Epub.cpp").read_text()
spec_header = (ROOT / "lib/Epub/Epub/ReaderRenderSpec.h").read_text()
css = (ROOT / "lib/Epub/Epub/css/CssParser.cpp").read_text()

assert "SECTION_FILE_VERSION = 78" in section
assert "serialization::writePod(file, spec.contentKey)" in section
assert "serialization::readPod(file, fileContentKey)" in section
assert "spec.contentKey != fileContentKey" in section
assert "if (spec.contentKey == 0)" in section
assert "Cannot build section cache without EPUB content identity" in section
assert "spec.contentKey = epub ? epub->getContentKey() : 0" in reader
assert "contentKey_ >> shift" in book_fonts

# Zero means "identity unknown", not "stale": reuse must refuse without deleting,
# so a later open that can read the identity still finds its cache.
reuse = section.split("bool Section::loadSectionFile(const ReaderRenderSpec& spec)", 1)[1]
reuse = reuse.split("// Match parameters", 1)[0]
assert "if (spec.contentKey == 0)" in reuse
assert "clearCache()" not in reuse
assert "file.close();" in reuse

# TXT/MD ships no content-addressed caches, so ZipFile identity does not exist.
# A distinct sentinel keeps those books openable on vector-font boards.
assert "inline constexpr uint32_t kSourceManagedContentKey = 0xFFFFFFFFu;" in spec_header
compute = epub.split("bool Epub::computeContentKey()", 1)[1].split("bool Epub::fontFaceCacheMatches()", 1)[0]
assert "Txt::isTxtOrMd(filepath)" in compute
assert "contentKey_ = kSourceManagedContentKey" in compute
assert "ZipFile(filepath).computeContentKey(contentKey_)" in compute
assert "if (!Txt::isTxtOrMd(filepath)) computeContentKey();" not in epub

# Font-face validity is a header comparison, not a second full cache parse.
matches = epub.split("bool Epub::fontFaceCacheMatches()", 1)[1].split("\nbool Epub::", 1)[0]
assert "CssParser::fontFacesCacheKey(cachePath, cachedContentKey)" in matches
assert "cachedContentKey == contentKey_" in matches
key_read = css.split("bool CssParser::fontFacesCacheKey(", 1)[1].split("\n}", 1)[0]
assert "header[0] == CSS_CACHE_VERSION" in key_read
assert "header[1] <= MAX_FONT_FACES" in key_read

print("Section content identity integration: PASS")
