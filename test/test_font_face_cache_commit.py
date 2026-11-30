from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "lib/Epub/Epub.cpp").read_text()
body = source.split("CssParser::ParseResult Epub::parseCssFiles", 1)[1].split("// load in the meta data", 1)[0]
assert "saveFontFaces(contentKey_)" in body
assert "fontFaceCacheMatches()" in source
assert "loadFontFaces(cachePath" in source
load = source.split("bool Epub::load(", 1)[1]
assert "cacheLoadResult = CssParser::CacheLoadResult::Invalid" in load
failure = body.split("if (!cssParser->saveFontFaces(contentKey_))", 1)[1].split("#endif", 1)[0]
assert "cssParser->deleteCache()" in failure
assert '"/sections"' in failure
assert "return CssParser::ParseResult::Error" in failure
print("Font-face cache commit integration: PASS")
