#pragma once

#include <cstdlib>

#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_INTERNAL 2
#define MALLOC_CAP_8BIT 4

inline void* heap_caps_malloc(const size_t size, const size_t) { return std::malloc(size); }
inline void* heap_caps_realloc(void* memory, const size_t size, const size_t) { return std::realloc(memory, size); }
inline void heap_caps_free(void* memory) { std::free(memory); }
