#pragma once
// Boot with empty non-volatile storage.
struct Preferences {
  bool begin(const char*, bool) { return true; }
  bool isKey(const char*) { return false; }
  int getInt(const char*, int fallback) { return fallback; }
  float getFloat(const char*, float fallback) { return fallback; }
  size_t getBytesLength(const char*) { return 0; }
  size_t getBytes(const char*, void*, size_t) { return 0; }
  size_t putBytes(const char*, const void*, size_t n) { return n; }
};
