# TSF-85 USB protocol

The Master Hub is a USB CDC serial device. The C++ SDK
([`sdk_cpp`](sdk_cpp/)) and the Python tools
([`sensor_quickstart/protocol.py`](sensor_quickstart/protocol.py)) implement
this protocol; this page is for hosts that talk to the hub directly.

## Frames

Commands and replies share one frame format:

| Byte | Content |
|---|---|
| 0 | `0x9A`, start of frame |
| 1 | CRC, not checked by the firmware: send `0x00` (see [#96](https://github.com/robotiq/robotiq-sdk/issues/96)) |
| 2 | Command |
| 3 | Data length, 0 to 255 |
| 4… | Data |

A reply carries the command it answers. While the hub streams, replies arrive
among the sensor packets: match on the command and the data length.

## Commands

| Command | Data | Reply |
|---|---|---|
| `0x58` start / stop streaming | `[period ms]`, 1 to 255; `0` stops | Sensor packets, command `0x58` |
| `0xE3` firmware version | none | The version in ASCII, for example `2.4.0` |
| `0xE4` device info (firmware 2.1.0) | none | 3 rows of 16 bytes: the hub, finger 0, finger 1 |
| `0xE6` IMU range (firmware 2.4.0) | none | `[f0 accel, f0 gyro, f1 accel, f1 gyro]` |
| `0xE7` select the IMU range (firmware 2.4.0) | `[accel, gyro]` | As `0xE6` |

## Sensor packets

The data of a sensor packet is a sequence of fields. Each field starts with a
byte holding the sensor type (high 4 bits) and the finger (bits 2–3), followed
by big-endian values:

| Type | Sensor | Values |
|---|---|---|
| `0x10` | Static tactile | 28 × uint16, 7 rows of 4 |
| `0x20` | Dynamic tactile | 1 × int16 |
| `0x30` | Accelerometer | 3 × int16, raw counts |
| `0x40` | Gyroscope | 3 × int16, raw counts |
| `0x60` | Temperature | 1 × int16 |
| `0x70` | Timestamp | 1 × uint64 |

## IMU full scale

From firmware 2.4.0, the host selects the full scale of the accelerometer and
the gyroscope of both fingers. Each byte of `0xE6` and `0xE7` is an ICM-20948
FS_SEL code; `0xFF` while a finger's range is unknown (reconnecting, or no
finger). Divide the raw counts by the sensitivity of the range in use:

| Code | Accelerometer | Counts per g | Gyroscope | Counts per dps |
|---|---|---|---|---|
| 0 (default) | ±2 g | 16384 | ±250 dps | 131 |
| 1 | ±4 g | 8192 | ±500 dps | 65.5 |
| 2 | ±8 g | 4096 | ±1000 dps | 32.8 |
| 3 | ±16 g | 2048 | ±2000 dps | 16.4 |

Examples: `9A 00 E6 00` reads the range; `9A 00 E7 02 03 03` selects
±16 g / ±2000 dps.

- **The `0xE7` reply comes once every connected finger applied the request**
  (or gave up after 10 attempts). Sensor packets after the reply are at the
  new scale. A reply that differs from the request means a finger kept its
  range. A code above 3, or a length other than 2, gets the reply at once,
  with nothing changed.
- **A finger reconnecting when `0xE7` arrives** shows `0xFF` in the reply and
  takes the range a few milliseconds later. The hub also sends the range again
  to a finger that reconnects.
- **Two `0xE7` sent before the reply get one reply.** An invalid `0xE7` sent in
  the meantime is answered first.
- **The hub keeps the range in RAM.** It goes back to the default at power-up,
  when USB is deconfigured (unplug, host suspend), and when the host closes the
  serial port, which drops DTR. A host that clears DTR once the port is open,
  as the C++ SDK does, has nothing to drop at close and leaves the range it
  selected to the next host. (On Linux and macOS, opening the port may raise
  DTR for a moment before the SDK clears it, which can reset the range; the
  SDK selects its range after that.) So a host should select the
  range it wants when it connects, or read it with `0xE6` and scale with it.
- **Hubs before 2.4.0 don't answer `0xE6` or `0xE7`**: no reply means
  ±2 g / ±250 dps. Read the firmware version (`0xE3`) first to avoid waiting
  for a reply that never comes.

What the tools do when they connect:

| Tool | Range selected |
|---|---|
| C++ SDK | ±16 g / ±2000 dps, or the range passed to the constructor |
| `quick_connect`, web viewer | ±2 g / ±250 dps, or `--accel-range` / `--gyro-range` |
