#pragma once

#include <Arduino.h>

#include "RigPins.h"

// Hall feedback and PI control from firmware/Stirrer/Stirrer.ino.
namespace Stirrer {

constexpr int pulsesPerTurn = 70;
constexpr int maxPwm = 1023;
constexpr uint32_t sampleUs = 100000;
constexpr uint32_t minimumPulseUs = 60000000UL / (1500 * pulsesPerTurn);

// TODO: Compare RPM with the bench tachometer, then tune these two gains.
constexpr float kp = 0.0010f;
constexpr float ki = 0.0005f;

portMUX_TYPE hallLock = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t pulseCount = 0;
volatile uint32_t lastPulseUs = 0;
uint32_t previousCount = 0;
uint32_t lastSampleUs = 0;
uint32_t startedUs = 0;
int targetRpm = 0;
float integral = 0;
float duty = 0;
bool pwmReady = false;
bool sawPulseAfterStart = false;

void ARDUINO_ISR_ATTR countPulse() {
  const uint32_t now = micros();
  portENTER_CRITICAL_ISR(&hallLock);
  if (pulseCount == 0 || now - lastPulseUs >= minimumPulseUs) {
    pulseCount = pulseCount + 1;
    lastPulseUs = now;
  }
  portEXIT_CRITICAL_ISR(&hallLock);
}

void stopMotor() {
  targetRpm = 0;
  integral = 0;
  duty = 0;
  if (pwmReady) ledcWrite(RigPins::stirrer, 0);
}

float measuredRpm = 0;

void printFeedback() {
  portENTER_CRITICAL(&hallLock);
  const uint32_t count = pulseCount;
  portEXIT_CRITICAL(&hallLock);
  Serial.printf("Hall=%s | edges=%lu | RPM=%.1f | stirrer PWM=%.1f%%\n",
                digitalRead(RigPins::hall) == HIGH ? "HIGH" : "LOW",
                static_cast<unsigned long>(count), measuredRpm, duty * 100.0f);
}

bool start(int rpm) {
  if (!pwmReady || rpm < 500 || rpm > 1000) return false;
  if (targetRpm == 0) {
    startedUs = micros();
    sawPulseAfterStart = false;
  }
  targetRpm = rpm;
  return true;
}

void begin() {
  pinMode(RigPins::stirrer, OUTPUT);
  digitalWrite(RigPins::stirrer, LOW);
  pwmReady = ledcAttach(RigPins::stirrer, 7800, 10);
  if (pwmReady) ledcWrite(RigPins::stirrer, 0);

  pinMode(RigPins::hall, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(RigPins::hall), countPulse, RISING);
  lastSampleUs = micros();
}

void update() {
  if (micros() - lastSampleUs < sampleUs) return;

  // Copy the encoder readings together before the next interrupt changes them.
  portENTER_CRITICAL(&hallLock);
  const uint32_t count = pulseCount;
  const uint32_t lastEdge = lastPulseUs;
  portEXIT_CRITICAL(&hallLock);

  const uint32_t now = micros();
  const float seconds = (now - lastSampleUs) * 1e-6f;
  measuredRpm = (count - previousCount) * 60.0f / (pulsesPerTurn * seconds);
  previousCount = count;
  lastSampleUs = now;

  if (targetRpm > 0) {
    const uint32_t sinceStart = now - startedUs;
    const uint32_t sincePulse = now - lastEdge;
    if (count != 0 && sincePulse <= sinceStart) sawPulseAfterStart = true;

    // Allow two seconds for the motor to start. Then require regular pulses.
    if (sawPulseAfterStart ? sincePulse >= 150000 : sinceStart >= 2000000) {
      stopMotor();
      Serial.println("ERR stirrer stopped: missing Hall pulses");
    } else {
      const float error = targetRpm - measuredRpm;
      const float proportional = kp * error;
      const float stepSeconds = min(seconds, 0.10f);
      const float dutyLimit = min(duty + 0.5f * stepSeconds, 1.0f);
      const float proposedIntegral = constrain(integral + ki * error * stepSeconds, 0.0f, 1.0f);
      const float proposedDuty = proportional + proposedIntegral;
      // Pause the integral if it would push harder against a duty limit.
      if (error >= 0 ? proposedDuty <= dutyLimit : proposedDuty >= 0) {
        integral = proposedIntegral;
      }
      duty = constrain(proportional + integral, 0.0f, dutyLimit);
      ledcWrite(RigPins::stirrer, lroundf(duty * maxPwm));
    }
  }
}

}  // namespace Stirrer
