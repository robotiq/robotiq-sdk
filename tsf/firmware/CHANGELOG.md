# TSF-85 firmware changelog

What each firmware version changes for a user of the sensor, newest first.
It covers the 2.x firmware, for hardware revisions 2.2 and 2.3.
The firmware to use depends on the hardware revision: see
[Firmware compatibility](README.md#firmware-compatibility). `quick_connect`
prints the version a connected sensor runs, and
[`bootloader_host.py`](README.md) updates it. The update includes the
fingers: the hub reprograms them at its next start.

## 2.4.0

For hardware revisions 2.2 and 2.3.

- **Fix:** no more repeated samples in the data stream
  ([issue 29](https://github.com/robotiq/robotiq-sdk/issues/29)). On
  2.2.0, 11 to 28 % of the samples at 1 ms repeated the previous one,
  depending on the unit. On 2.4.0 no IMU sample is a repeat, and under 1 %
  of the dynamic samples equal the previous one, by chance, when the sensor
  is at rest.
- **New:** the host can set the full scale of the IMU's accelerometer and
  gyroscope, with USB commands `0xE6` (read) and `0xE7` (set). The default
  is the scale of 2.2.0 (±2 g, ±250 dps), so existing code reads the same
  values.
- No USB command is removed: code written for 2.2.0 works with 2.4.0.

## 2.2.0

First release for hardware revision 2.2, installed on the units at
production. Not in `bin/`.

- The hub stores its hardware revision and the serial numbers of the hub
  and the fingers; `quick_connect` shows them.
