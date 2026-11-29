#pragma once

template <typename... Args>
inline void ttfEpdFontTestLog(const Args&...) {}

#define LOG_ERR(...) ttfEpdFontTestLog(__VA_ARGS__)
#define LOG_INF(...) ttfEpdFontTestLog(__VA_ARGS__)
#define LOG_DBG(...) ttfEpdFontTestLog(__VA_ARGS__)
