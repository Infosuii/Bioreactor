#include <Arduino.h>

// Uno R3 bench design: SEN0161 analog output to A0.
constexpr uint8_t PROBE_PIN = A0;
constexpr unsigned long INTERVAL_MS = 1000;
constexpr int SAMPLES = 20;
constexpr int AVERAGING_WINDOW = 20;

// Linear fit to the pH 4, 7, and 10 buffer readings from 2 December 2026.
constexpr float PH_PER_ADC_COUNT = 0.0648627513f;
constexpr float PH_OFFSET = -18.52431424f;

unsigned int sampleSums[AVERAGING_WINDOW] = {};
unsigned long windowSum = 0;
int windowIndex = 0;
int windowCount = 0;

void setup() {
  Serial.begin(115200);
  Serial.println(F("pH probe test: ADC on A0; dosing outputs unused"));
}

void loop() {
  unsigned int sum = 0;
  for (int i = 0; i < SAMPLES; ++i) {
    sum += analogRead(PROBE_PIN);
    delay(10);
  }
  windowSum -= sampleSums[windowIndex];
  sampleSums[windowIndex] = sum;
  windowSum += sum;
  windowIndex = (windowIndex + 1) % AVERAGING_WINDOW;
  if (windowCount < AVERAGING_WINDOW) {
    ++windowCount;
  }

  const float adc = windowSum / float(windowCount * SAMPLES);
  Serial.print(F("adc="));
  Serial.print(adc, 2);
  const float ph = adc * PH_PER_ADC_COUNT + PH_OFFSET;
  Serial.print(F(", pH="));
  Serial.println(ph, 4);
  delay(INTERVAL_MS - SAMPLES * 10);
}
