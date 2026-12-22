#pragma once

// Small CRT surface used by the legacy C++ engine. Only included by the replay target.
#include <algorithm>
#include <cerrno>
#include <cmath>
#include <cstring>
#include <strings.h>

inline int _strcmpi(const char* a, const char* b) { return strcasecmp(a, b); }
inline int _stricmp(const char* a, const char* b) { return strcasecmp(a, b); }
inline size_t strnlen_s(const char* s, size_t n) { return s ? strnlen(s, n) : 0; }
inline int strncpy_s(char* dst, size_t size, const char* src, size_t limit) {
    if (!dst || !size) return EINVAL;
    const auto n = strnlen_s(src, std::min(size, limit));
    if (!src || n == size) {
        dst[0] = 0;
        return src ? ERANGE : EINVAL;
    }
    std::memcpy(dst, src, n);
    dst[n] = 0;
    return 0;
}
inline int strcpy_s(char* dst, size_t size, const char* src) {
    return strncpy_s(dst, size, src, size);
}
