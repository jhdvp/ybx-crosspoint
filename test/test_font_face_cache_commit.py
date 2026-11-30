from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "lib/Epub/Epub.cpp").read_text()
body = source.split("CssParser::ParseResult Epub::parseCssFiles", 1)[1].split("// load in the meta data", 1)[0]
assert "saveFontFaces(contentKey_)" in body
assert "fontFaceCacheMatches()" in source
assert "loadFontFaces(" not in source
# The header comparison is the whole check: one cached face vector is enough.
assert "fontFacesCacheKey(cachePath, cachedContentKey)" in source
assert "cachedContentKey == contentKey_" in source
assert "contentKeyValid_ || contentKey_ == 0" in source
# Full font-face loading stays in the font system, which also cross-checks identity.
book_fonts = (ROOT / "src/BookFontSystem.cpp").read_text()
assert "loadFontFaces(epub->getCachePath(), faces, &contentKey)" in book_fonts
assert "contentKey != currentContentKey" in book_fonts
load = source.split("bool Epub::load(", 1)[1]
assert "cacheLoadResult = CssParser::CacheLoadResult::Invalid" in load
failure = body.split("if (!cssParser->saveFontFaces(contentKey_))", 1)[1].split("#endif", 1)[0]
assert "cssParser->deleteCache()" in failure
assert '"/sections"' in failure
assert "return CssParser::ParseResult::Error" in failure
print("Font-face cache commit integration: PASS")
