from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
book_font = (ROOT / "src/BookFontSystem.cpp").read_text()
epub_header = (ROOT / "lib/Epub/Epub.h").read_text()
epub_source = (ROOT / "lib/Epub/Epub.cpp").read_text()

open_body = book_font.split("void BookFontSystem::open(", 1)[1].split("void BookFontSystem::close()", 1)[0]
assert "if (epub_ == epub) return" not in open_body
assert "epub->refreshContentKey()" in open_body, "BookFontSystem must refresh identity for same-Epub reopens"
assert open_body.index("epub->refreshContentKey()") < open_body.index("CssParser::loadFontFaces")
assert "contentKey != epub->getContentKey()" not in open_body

assert "refreshContentKey()" in epub_header
refresh_body = epub_source.split("uint32_t Epub::refreshContentKey()", 1)[1].split("\n}\n", 1)[0]
assert "computeContentKey()" in refresh_body, "refreshContentKey must rescan the current EPUB bytes"

print("Book font cache identity integration: PASS")
