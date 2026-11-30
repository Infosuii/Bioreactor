/*
 * Bench controller for the ENGF0001 water test rig's geared Hall stirrer.
 * Target board: Arduino Nano ESP32, ESP32 Arduino core 3.x.
 *
 * D2 reads the 70-pulse/revolution Hall encoder. Confirm the signal is
 * 3.3 V compatible before connecting it. D10 drives the gate circuit of
 * the lab-approved low-side MOSFET driver. Confirm the driver has a gate
 * pull-down, flyback protection, and a common ground with the Nano.
 *
 * Open Serial Monitor at 115200 with a newline ending. The motor stays off
 * at boot. Send RPM 600 to start, RPM 750 to change target, or STOP to stop.
 * Log target RPM, measured RPM and PWM to tune against a tachometer.
 * Status: 0 stopped, 1 running, 2 missing Hall pulses, 3 PWM setup failed.
 * The PI gains are bench starting values and need tuning on the fitted rig.
 */

#include <Arduino.h>
#include <cstdlib>
#include <cstring>

namespace {
constexpr uint8_t hallPin = D2;
constexpr uint8_t pwmPin = D10;
constexpr uint32_t pulsesPerRevolution = 70;
constexpr uint32_t minTargetRpm = 500;
constexpr uint32_t maxTargetRpm = 1000;

constexpr uint32_t pwmFrequencyHz = 7800;
constexpr uint8_t pwmBits = 10;
constexpr uint32_t maxPwm = (1U << pwmBits) - 1;
constexpr uint32_t controlPeriodUs = 20000;
constexpr uint32_t telemetryPeriodMs = 100;
// Ignore edges closer together than a shaft speed of 1500 RPM would allow.
constexpr uint32_t minPulsePeriodUs = 60000000UL / (1500 * pulsesPerRevolution);
constexpr uint32_t pulseTimeoutUs = 150000;
constexpr uint32_t startupTimeoutUs = 2000000;

constexpr float proportionalGain = 0.0010f;
constexpr float integralGain = 0.0005f;
constexpr float dutyRisePerSecond = 0.50f;

enum Status : uint8_t { stopped, running, missingPulses, pwmSetupFailed };

struct HallSnapshot {
  uint32_t count;
  uint32_t lastEdgeUs;
};

portMUX_TYPE hallLock = portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t pulseCount = 0;
volatile uint32_t lastEdgeUs = 0;
HallSnapshot previousSample{};
uint32_t previousControlUs = 0;
uint32_t previousTelemetryMs = 0;
uint32_t startedUs = 0;
uint32_t countAtStart = 0;
uint32_t targetRpm = 0;
float measuredRpm = 0.0f;
float integral = 0.0f;
float duty = 0.0f;
Status status = stopped;

void ARDUINO_ISR_ATTR recordHallEdge() {
  const uint32_t now = micros();
  portENTER_CRITICAL_ISR(&hallLock);
  if (pulseCount == 0 || now - lastEdgeUs >= minPulsePeriodUs) {
    lastEdgeUs = now;
    pulseCount = pulseCount + 1;
  }
  portEXIT_CRITICAL_ISR(&hallLock);
}

HallSnapshot readHall() {
  portENTER_CRITICAL(&hallLock);
  const HallSnapshot sample{pulseCount, lastEdgeUs};
  portEXIT_CRITICAL(&hallLock);
  return sample;
}

void stopMotor(Status reason) {
  targetRpm = 0;
  integral = 0.0f;
  duty = 0.0f;
  if (status != pwmSetupFailed) {
    ledcWrite(pwmPin, 0);
    status = reason;
  }
}

void handleCommand(const char* command) {
  if (strcmp(command, "STOP") == 0) {
    stopMotor(stopped);
    return;
  }
  if (strncmp(command, "RPM ", 4) != 0) {
    Serial.println("Use RPM 500..1000 or STOP.");
    return;
  }

  const char* value = command + 4;
  char* end;
  const long requested = strtol(value, &end, 10);
  if (end == value || *end != '\0' || requested < minTargetRpm ||
      requested > maxTargetRpm) {
    Serial.println("Target must be a whole number from 500 to 1000 RPM.");
    return;
  }
  if (status == pwmSetupFailed) {
    Serial.println("PWM setup failed. Motor stays off.");
    return;
  }
  if (status != running) {
    countAtStart = readHall().count;
    startedUs = micros();
    status = running;
  }
  targetRpm = static_cast<uint32_t>(requested);
}

void readCommands() {
  static char command[24];
  static size_t length = 0;
  static bool overflow = false;

  // Limit per-pass work so bursts of serial input cannot starve control.
  for (uint8_t i = 0; i < 32 && Serial.available(); ++i) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\r') {
      continue;
    }
    if (ch == '\n') {
      if (!overflow && length > 0) {
        command[length] = '\0';
        handleCommand(command);
      }
      length = 0;
      overflow = false;
    } else if (length < sizeof(command) - 1) {
      command[length++] = ch;
    } else {
      overflow = true;
    }
  }
}

void updateControl(const HallSnapshot& sample, uint32_t now, uint32_t elapsedUs) {
  const uint32_t pulses = sample.count - previousSample.count;
  const bool pulseIsRecent = sample.count != 0 && now - sample.lastEdgeUs < pulseTimeoutUs;
  const uint32_t edgeSpanUs = sample.lastEdgeUs - previousSample.lastEdgeUs;
  if (!pulseIsRecent) {
    measuredRpm = 0.0f;
  } else if (previousSample.count != 0 && pulses != 0 && edgeSpanUs != 0) {
    // Use actual edge times, so the sample window need not contain whole rotations.
    measuredRpm = (60000000.0f / pulsesPerRevolution) * pulses / edgeSpanUs;
  }
  previousSample = sample;

  if (status != running) {
    return;
  }
  const bool sawPulseSinceStart = sample.count != countAtStart;
  if ((sawPulseSinceStart && !pulseIsRecent) ||
      (!sawPulseSinceStart && now - startedUs >= startupTimeoutUs)) {
    stopMotor(missingPulses);
    return;
  }

  const float dt = min(elapsedUs * 1.0e-6f, 0.05f);
  const float error = static_cast<float>(targetRpm) - measuredRpm;
  const float proportional = proportionalGain * error;
  const float dutyLimit = min(duty + dutyRisePerSecond * dt, 1.0f);
  const float candidateIntegral = constrain(integral + integralGain * error * dt, 0.0f, 1.0f);
  const float candidateDuty = proportional + candidateIntegral;
  // Stop the integral accumulating in the direction of an active output limit.
  if ((error >= 0.0f && candidateDuty <= dutyLimit) ||
      (error < 0.0f && candidateDuty >= 0.0f)) {
    integral = candidateIntegral;
  }
  duty = constrain(proportional + integral, 0.0f, dutyLimit);
  ledcWrite(pwmPin, static_cast<uint32_t>(duty * maxPwm + 0.5f));
}
}  // namespace

void setup() {
  pinMode(pwmPin, OUTPUT);
  digitalWrite(pwmPin, LOW);
  if (!ledcAttach(pwmPin, pwmFrequencyHz, pwmBits)) {
    status = pwmSetupFailed;
  } else {
    ledcWrite(pwmPin, 0);
  }

  Serial.begin(115200);
  pinMode(hallPin, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(hallPin), recordHallEdge, RISING);
  previousControlUs = micros();
}

void loop() {
  readCommands();
  if (micros() - previousControlUs >= controlPeriodUs) {
    const HallSnapshot sample = readHall();
    const uint32_t now = micros();
    const uint32_t elapsedUs = now - previousControlUs;
    previousControlUs = now;
    updateControl(sample, now, elapsedUs);
  }

  const uint32_t nowMs = millis();
  if (nowMs - previousTelemetryMs >= telemetryPeriodMs) {
    previousTelemetryMs = nowMs;
    Serial.printf("Target_RPM:%lu\tMeasured_RPM:%.1f\tPWM_pct:%.1f\tStatus:%u\n",
                  static_cast<unsigned long>(targetRpm), measuredRpm, duty * 100.0f,
                  static_cast<unsigned int>(status));
  }
}
