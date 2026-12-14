#pragma once
// One sketch per test executable. These fakes model serial input, the clock and
// pin writes only. No electrical, USB or control performance is simulated.
#include <algorithm>
#include <cassert>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <string>

#define ARDUINO_NANO_ESP32 1
#define ARDUINO_ARCH_ESP32 1
#define ARDUINO_USB_CDC_ON_BOOT 1
#define ARDUINO_USB_MODE 0
#define ARDUINO_ISR_ATTR
using std::isfinite;
using std::min;
using portMUX_TYPE = int;
constexpr int portMUX_INITIALIZER_UNLOCKED = 0;
constexpr int LOW = 0, HIGH = 1, OUTPUT = 1, INPUT_PULLUP = 2, ADC_11db = 3,
              RISING = 4;
constexpr int A0 = 14, A1 = 15, A2 = 16, D2 = 2, D5 = 5, D6 = 6, D9 = 9,
              D10 = 10;
uint32_t clockMs = 0, inputMv = 1650;
int pins[20] = {};
uint32_t millis() { return clockMs; }
uint32_t micros() { return clockMs * 1000; }
void delay(int ms) { clockMs += ms; }
void delayMicroseconds(int) {}
void pinMode(int, int) {}
void digitalWrite(int pin, int value) { pins[pin] = value; }
int digitalRead(int pin) { return pins[pin]; }
void analogWrite(int pin, int value) { pins[pin] = value; }
bool ledcAttach(int, int, int) { return true; }
bool ledcWrite(int pin, int value) {
  pins[pin] = value;
  return true;
}
void analogReadResolution(int) {}
void analogSetPinAttenuation(int, int) {}
uint32_t analogReadMilliVolts(int) { return inputMv; }
int digitalPinToInterrupt(int pin) { return pin; }
void attachInterrupt(int, void (*)(), int) {}
void portENTER_CRITICAL(int*) {}
void portEXIT_CRITICAL(int*) {}
void portENTER_CRITICAL_ISR(int*) {}
void portEXIT_CRITICAL_ISR(int*) {}
float constrain(float v, float low, float high) {
  return std::clamp(v, low, high);
}

struct String : std::string {
  using std::string::string;
  String substring(size_t start) const { return String(c_str() + start); }
  bool startsWith(const char* s) const { return find(s) == 0; }
  bool isEmpty() const { return empty(); }
  void trim() {
    erase(0, find_first_not_of(" \t"));
    erase(find_last_not_of(" \t") + 1);
  }
  void toLowerCase() {
    for (auto& c : *this) c = std::tolower((unsigned char)c);
  }
};
struct {
  std::string rx;
  bool connected = true;
  operator bool() const { return connected; }
  void begin(int) {}
  void setTxTimeoutMs(int) {}
  int available() const { return rx.size(); }
  int availableForWrite() const { return 128; }
  char read() {
    char ch = rx.at(0);
    rx.erase(0, 1);
    return ch;
  }
  template <class... Args>
  void println(Args...) {}
  template <class... Args>
  void printf(Args...) {}
} Serial;
