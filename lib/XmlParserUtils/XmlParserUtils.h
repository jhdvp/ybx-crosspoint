#pragma once

#include <expat.h>

#include <cstring>

#if defined(CROSSPOINT_TEST)
inline thread_local int xmlParserCreateCalls = 0;
inline thread_local int failXmlParserCreateAtCall = -1;
#endif

inline XML_Parser createXmlParser() {
#if defined(CROSSPOINT_TEST)
  if (++xmlParserCreateCalls == failXmlParserCreateAtCall) return nullptr;
#endif
  return XML_ParserCreate(nullptr);
}

// Safely tear down an expat parser: stop processing, clear callbacks, free, and null the pointer.
inline void destroyXmlParser(XML_Parser& parser) {
  if (!parser) return;
  XML_StopParser(parser, XML_FALSE);
  XML_SetElementHandler(parser, nullptr, nullptr);
  XML_SetCharacterDataHandler(parser, nullptr);
  XML_ParserFree(parser);
  parser = nullptr;
}

inline const char* xmlLocalName(const char* qName) {
  if (!qName) return "";
  const char* const separator = std::strchr(qName, ':');
  return separator ? separator + 1 : qName;
}

inline bool xmlLocalNameEquals(const char* qName, const char* expected) {
  return std::strcmp(xmlLocalName(qName), expected) == 0;
}
