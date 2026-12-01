#pragma once

namespace ybxkosync {
inline bool testEnabled = true;
inline bool testActive = true;
inline bool testNativeAccount = true;

inline bool isEnabled() { return testEnabled; }
inline bool isActive() { return testActive; }
inline bool isNativeAccount() { return testNativeAccount; }
}  // namespace ybxkosync
