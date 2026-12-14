// ENGF0001 stirrer starter for the Arduino Nano ESP32 (ESP32 core 4.0.0).
// D2 reads the 70-pulse/rev Hall sensor. Check for a 3.3 V-compatible signal.
// D10 drives the lab MOSFET circuit. Check its flyback diode and gate pull-down.
// Serial Monitor: 115200 baud, Newline. Send RPM 600 to start or STOP to stop.

#include <Arduino.h>

#if !defined(ARDUINO_NANO_ESP32) || !ARDUINO_USB_CDC_ON_BOOT || ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 with the default Normal (TinyUSB) USB mode."
#endif


constexpr int hallPin = D2;
constexpr int motorPin = D10;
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
  if (pwmReady) ledcWrite(motorPin, 0);
}

void readSerialCommand() {
  static char line[16];
  static size_t used = 0;
  if (!Serial) {
    if (targetRpm) stopMotor();
    used = 0;
    for (int i = 0; i < 32 && Serial.available(); ++i) Serial.read();
    return;
  }
  // Read a bounded number of characters per pass so control keeps running.
  for (int i = 0; i < 32 && Serial.available(); ++i) {
    const char ch = Serial.read();
    if (ch != '\r' && ch != '\n') {
      if (ch < ' ' || ch > '~') used = sizeof(line);
      else if (used < sizeof(line)) line[used++] = ch;
      continue;
    }
    if (used > 0 && used < sizeof(line)) {
      line[used] = '\0';
      int rpm;
      char extra;
      if (strcmp(line, "STOP") == 0) {
        stopMotor();
      } else if (pwmReady && strncmp(line, "RPM ", 4) == 0 &&
                 sscanf(line + 4, "%4d %c", &rpm, &extra) == 1 &&
                 rpm >= 500 && rpm <= 1000) {
        if (targetRpm == 0) {
          startedUs = micros();
          sawPulseAfterStart = false;
        }
        targetRpm = rpm;
      } else {
        Serial.println("Use RPM 500..1000 or STOP.");
      }
    }
    used = 0;
  }
}

void setup() {
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);
  pinMode(motorPin, OUTPUT);
  digitalWrite(motorPin, LOW);
  pwmReady = ledcAttach(motorPin, 7800, 10);
  if (pwmReady) ledcWrite(motorPin, 0);
  else Serial.println("PWM setup failed. Motor stays off.");

  pinMode(hallPin, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(hallPin), countPulse, RISING);
  lastSampleUs = micros();
}

void loop() {
  readSerialCommand();
  if (micros() - lastSampleUs < sampleUs) return;

  // Copy the encoder readings together before the next interrupt changes them.
  portENTER_CRITICAL(&hallLock);
  const uint32_t count = pulseCount;
  const uint32_t lastEdge = lastPulseUs;
  portEXIT_CRITICAL(&hallLock);

  const uint32_t now = micros();
  const float seconds = (now - lastSampleUs) * 1e-6f;
  const float rpm = (count - previousCount) * 60.0f / (pulsesPerTurn * seconds);
  previousCount = count;
  lastSampleUs = now;

  if (targetRpm > 0) {
    const uint32_t sinceStart = now - startedUs;
    const uint32_t sincePulse = now - lastEdge;
    if (count != 0 && sincePulse <= sinceStart) sawPulseAfterStart = true;

    // Allow two seconds for the motor to start. Then require regular pulses.
    if (sawPulseAfterStart ? sincePulse >= 150000 : sinceStart >= 2000000) {
      stopMotor();
      Serial.println("Stopped: missing Hall pulses.");
    } else {
      const float error = targetRpm - rpm;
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
      ledcWrite(motorPin, lroundf(duty * maxPwm));
    }
  }

  Serial.printf("Target_RPM:%d\tMeasured_RPM:%.1f\tPWM_pct:%.1f\n", targetRpm, rpm, duty * 100);
}
