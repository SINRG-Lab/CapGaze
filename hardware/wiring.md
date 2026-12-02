# Five-channel acquisition hardware

This is a wiring specification for the existing Teensy 3.2, five copper electrodes, frame, and RPR-220. No new PCB or physical assembly was manufactured or tested in this task. The source compiles for the board, but wiring, signal quality, and acquisition rate still need bench verification.

## Wiring

| Connection | Endpoint |
|---|---|
| Capacitive channel 0 | Teensy pin 17 → insulated electrode 0 |
| Capacitive channel 1 | Teensy pin 16 → insulated electrode 1 |
| Capacitive channel 2 | Teensy pin 19 → insulated electrode 2 |
| Capacitive channel 3 | Teensy pin 15 → insulated electrode 3 |
| Capacitive channel 4 | Teensy pin 18 → insulated electrode 4 |
| RPR LED drive | Teensy pin 10 → 470 Ω resistor → RPR pin 1 (anode) |
| RPR LED return | RPR pin 2 (cathode) → GND |
| RPR phototransistor output | RPR pin 4 (collector) → A0 / physical pin 14 |
| RPR collector pull-up | 3.3 V → 68 kΩ → same collector/A0 node |
| RPR phototransistor return | RPR pin 3 (emitter) → GND |
| Bypass | 100 nF between 3.3 V and GND near the sensor wiring |

Use the device package orientation in the ROHM drawing, not just a left-to-right guess. The [ROHM RPR-220 datasheet, page 1](https://media.digikey.com/pdf/Data%20Sheets/Rohm%20PDFs/RPR-220.pdf) identifies pin 3 as emitter and pin 4 as collector. Check the part/package actually installed.

The series resistor is deliberately higher than the legacy 220 Ω value. Two existing 220 Ω resistors in series (440 Ω) are an alternative. At 3.3 V even the zero-forward-voltage upper bound is 7.5 mA with 440 Ω, below PJRC's recommended 10 mA GPIO output limit. Typical LED current will be lower. Reduced illumination may require repositioning the sensor; no signal amplitude is guaranteed. See [PJRC Teensy 3.2 specifications](https://www.pjrc.com/store/teensy32.html).

```mermaid
flowchart LR
  D10[Teensy pin 10] --> RLED[470 ohm]
  RLED --> AN[RPR pin 1: LED anode]
  CA[RPR pin 2: LED cathode] --> GND[GND]
  V[3.3 V] --> RP[68 kohm]
  RP --> C[RPR pin 4: collector]
  C --> A0[Teensy A0 / pin 14]
  E[RPR pin 3: emitter] --> GND
```

## Electrode and frame assembly

Reuse `frame.STL` and the existing adjustable frame. Keep channel order physically labeled. Record the pad dimensions, insulation, placement, contact pressure, lead length, shield connections, and arc adjustment used in each real session; the repository does not uniquely specify all of them. Do not connect grounded shields to the sense pads. Keep the copper insulated and do initial signal checks off the body. The assembly and IR illumination have not been evaluated for near-eye safety; this documentation is not a certification of human-use suitability.

[The PJRC pinout](https://www.pjrc.com/teensy/card7a_rev3_web.pdf) supports these five touch pins. The [PJRC touchRead implementation](https://github.com/PaulStoffregen/cores/blob/master/teensy3/touch.c) describes roughly 50 counts/pF with its default settings. That is an approximate conversion, not a calibrated sensor transfer function. Its capacitance-dependent blocking reads are why achieved rates must be measured instead of inferred from a configured rate.

## Bench bring-up

1. With power disconnected, verify resistor values, pin numbering, insulation, and absence of shorts. Connect USB, then confirm the 3.3 V rail.
2. Upload the firmware with the board set to Teensy 3.1/3.2 and USB Serial. No HID mouse motion is performed.
3. Send `HELLO`, then `START 525`, each followed by a newline. Each `D,1,...` line contains five fractional capacitive counts (each the mean of 100 consecutive `touchRead()` calls), LED-off/on ADC values, device timing, and transport counters. Send `STOP` to stop.
4. Move a nonconductive reflector near the RPR sensor. With the pull-up circuit, `off - on` should generally increase with stronger reflection. Check that neither ADC value is stuck at 0 or 4095; adjust sensor distance/pull-up if necessary and record any change.
5. Confirm each electrode responds independently to coupling changes and is not constant or saturated. The firmware leaves the LED off between paired readings; it does not claim the paper's power figures.
6. The default request is 525 Hz (`software/config.json`). Check actual `time`, `acquisition_us`, `missed`, and `tx_dropped` to confirm the board keeps up: 5 channels × 100 `touchRead()` calls must fit in the ~1.9 ms frame period, otherwise frames are missed and `acquisition_us` exceeds the period (flag bit 2). `START 525` requests a cadence; it does not promise 525 Hz.

Power is not estimated from CSV values. Measuring LED, sensor, and total board power requires separate electrical instrumentation and a stated supply/duty-cycle boundary.

Capacitive averaging runs before transmission and is recorded as `touch_average=100` in the firmware handshake. The host saves those averages directly in `raw.csv`. The 100 reads are taken consecutively, not paced at the requested frame rate; use `acquisition_us` to inspect the acquisition duration.
