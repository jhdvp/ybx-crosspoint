#pragma once

#include <cstddef>

#define MALLOC_CAP_SPIRAM (1u << 0)
#define MALLOC_CAP_INTERNAL (1u << 1)
#define MALLOC_CAP_8BIT (1u << 2)

inline size_t heap_caps_get_largest_free_block(unsigned int) { return 1024 * 1024; }
inline size_t heap_caps_get_free_size(unsigned int) { return 1024 * 1024; }
