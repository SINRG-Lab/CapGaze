#include <Arduino.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// Host performs calibration/inference. This firmware only acquires and timestamps.
constexpr uint8_t PINS[5] = {17, 16, 19, 15, 18};
constexpr uint16_t TOUCH_SAMPLES = 100;
constexpr uint8_t RPR_LED = 10;
constexpr uint8_t RPR_ADC = A0;
constexpr uint32_t RPR_PERIOD_US = 10000;
uint32_t periodUs = 10000, nextSample = 0, lastRpr = 0;
uint32_t seq = 0, missed = 0, txDropped = 0, rprSeq = 0;
uint16_t offAdc = 0, onAdc = 0;
bool running = false;
char command[48], pending[220];
size_t commandLen = 0, pendingLen = 0, sent = 0;
bool commandOverflow = false;

void pumpTx() {
  if (sent < pendingLen) {
    const int room = Serial.availableForWrite();
    if (room > 0) {
      size_t n = min(static_cast<size_t>(room), pendingLen - sent);
      sent += Serial.write(reinterpret_cast<const uint8_t *>(pending + sent), n);
    }
  }
}

void hello() {
  Serial.println("#CAPGAZE,1,teensy32,17:16:19:15:18,adc12,host_inference,touch_average=100");
}

void processCommand() {
  command[commandLen] = '\0';
  if (!strcmp(command, "HELLO") && !running) hello();
  else if (!strcmp(command, "STOP")) {
    running = false;
    digitalWrite(RPR_LED, LOW);
  } else if (!strncmp(command, "START ", 6) && !running && sent == pendingLen) {
    char *end = nullptr;
    long rate = strtol(command + 6, &end, 10);
    if (*end == '\0' && rate >= 10 && rate <= 1000) {
      periodUs = 1000000UL / static_cast<uint32_t>(rate);
      seq = missed = txDropped = rprSeq = 0;
      nextSample = micros();
      lastRpr = nextSample - RPR_PERIOD_US;
      running = true;
    } else Serial.println("#ERROR,rate_must_be_10_to_1000");
  }
}

void setup() {
  Serial.begin(921600);
  pinMode(RPR_LED, OUTPUT);
  digitalWrite(RPR_LED, LOW);
  analogReadResolution(12);
  analogReadAveraging(4);
  for (uint8_t pin : PINS) pinMode(pin, INPUT);
}

void loop() {
  pumpTx();
  // Bounded parser: no String allocation or blocking readStringUntil.
  for (int budget = 48; budget && Serial.available(); --budget) {
    char c = Serial.read();
    if (c == '\n') {
      if (!commandOverflow) processCommand();
      commandLen = 0;
      commandOverflow = false;
    } else if (c != '\r') {
      if (commandLen < sizeof(command)-1) command[commandLen++] = c;
      else commandOverflow = true;
    }
  }
  if (!running || !Serial) return;
  uint32_t start = micros();
  if (static_cast<int32_t>(start - nextSample) < 0) return;
  uint32_t skipped = (start - nextSample) / periodUs;
  missed += skipped;
  nextSample += (skipped + 1) * periodUs;
  uint32_t frameSeq = seq++;
  // Preserve whole newline-delimited records; account for backpressure explicitly.
  if (sent < pendingLen) { ++txDropped; return; }
  double sensor[5];
  for (size_t i = 0; i < 5; ++i) {
    uint32_t sum = 0;
    for (uint16_t trial = 0; trial < TOUCH_SAMPLES; ++trial) {
      sum += touchRead(PINS[i]);
    }
    sensor[i] = static_cast<double>(sum) / TOUCH_SAMPLES;
  }
  uint8_t flags = 0;
  uint32_t now = micros();
  if (static_cast<uint32_t>(now - lastRpr) >= RPR_PERIOD_US) {
    digitalWrite(RPR_LED, LOW);
    delayMicroseconds(200);
    offAdc = analogRead(RPR_ADC);
    digitalWrite(RPR_LED, HIGH);
    delayMicroseconds(200);
    onAdc = analogRead(RPR_ADC);
    digitalWrite(RPR_LED, LOW); // off between differential pairs
    lastRpr = micros();
    ++rprSeq;
    flags |= 1; // new RPR reading in this frame
  }
  uint32_t acquisitionUs = micros() - start;
  if (acquisitionUs > periodUs) flags |= 2;
  int n = snprintf(pending, sizeof(pending),
    "D,1,%lu,%lu,%.4f,%.4f,%.4f,%.4f,%.4f,%lu,%u,%u,%lu,%lu,%lu,%u\n",
    static_cast<unsigned long>(frameSeq), static_cast<unsigned long>(start),
    sensor[0], sensor[1], sensor[2], sensor[3], sensor[4],
    static_cast<unsigned long>(rprSeq), offAdc, onAdc,
    static_cast<unsigned long>(acquisitionUs), static_cast<unsigned long>(missed),
    static_cast<unsigned long>(txDropped), flags);
  if (n > 0 && static_cast<size_t>(n) < sizeof(pending)) {
    pendingLen = n;
    sent = 0;
  } else { ++txDropped; pendingLen = sent = 0; }
  pumpTx();
}
