# Robotiq Tactile Sensor C++ SDK

A lightweight, cross-platform C++ SDK for interfacing with Robotiq tactile sensors via USB. This SDK provides a simple, threaded API for collecting high-frequency (1KHz) sensor data from tactile arrays, IMU sensors.

Contains
- Quick_start.cpp script for displaying sensor output in terminal
- setup_and_run.sh script for building sdk, setting permissions, applying udev rules (needs utils folder) 
- test_data_flow.cpp script for checking data rate
- test_packat_analysis.cpp checks that logic to validate data is working


## Requirements

### Build Dependencies

- **C++17 compiler and CMake 3.16+**: the floor all robotiq-sdk C++ SDKs share ([toolchain](../../README.md#c-toolchain)). Only the SDK's own sources need C++17: its public headers stay C++11-clean, so code that uses the SDK can still build as C++11.
- **A full robotiq-sdk checkout**: the SDK compiles in the serial transport it shares with the grippers SDK (`common/serial` at the repository root). No serial library to install.

### Runtime Dependencies

- **USB Permissions** (Linux only): User must have access to serial ports

## Installation

run
```bash
bash setup_and_run.sh
```

this script:
- builds the SDK, 
- finds and installs the correct dependancies
-  sets the udev rules and sensor permissions 
- launches Quick_start.cpp which connects to the sensors and visulizes the ouput in the terminal . 

launch just quick start with

```
  ./build/Quick_start /dev/rq_tsf85_0  
```

The `Quick_start` example displays real-time sensor data with ASCII visualization of the tactile pressure arrays. There is a logic in the script that waits for a 
DISPLAY_UPDATE_INTERVAL_MS (currently set to 16ms) to ensure a nice smooth visulization. THis can be tuned. The packets are still sent and recieved at 1000hz. 

### Example Output

```
========================================
  Robotiq Tactile Sensor Quick Start
========================================
Timestamp: 15234 ms

--- Finger 0 ---


Static Tactile (7x4 pressure grid, baseline-subtracted):
     -24      4      2      1 
      -9      0      4      0 
      -3     -8     -6     -1 
       4      8      3      5 
     -12      1     16     18 
      -2     14      2     -5 
      15     13     -3      6 

Dynamic Tactile: 4

Accelerometer:  X=0.021, Y=0.991, Z=0.044 g
Gyroscope:      X=-7.7, Y=6.8, Z=-6.0 dps
Timestamp:      27678
```


### Building by hand (any platform)

`setup_and_run.sh` is for Linux with `apt-get`. Elsewhere, or to build without it, from the repository root:

```bash
cmake -S tsf/sdk_cpp -B build/tsf -DCMAKE_BUILD_TYPE=Release
cmake --build build/tsf --config Release
```

On Windows the port is a `COMx` name: `build\tsf\Release\Quick_start.exe COM4`.

The unit tests play the sensor on a pseudo-terminal, so they need no hardware. They fetch GoogleTest when it is not installed, hence off by default:

```bash
cmake -S tsf/sdk_cpp -B build/tsf -DCMAKE_BUILD_TYPE=Release -DTSF_BUILD_TESTS=ON
cmake --build build/tsf --config Release
ctest --test-dir build/tsf -C Release
```

On Windows, which has no pseudo-terminals, only the tests that need none run.

## API Reference

### RobotiqTactileSensor Class

```cpp
class RobotiqTactileSensor
{
public:
    // Constructor: Opens port and starts data collection. period_ms is 1 to
    // 255; outside that range the port is not opened. The callback runs on
    // the read thread; an exception it throws ends collection.
    // Before streaming, it selects imuRange on hub firmware 2.4.0 and later.
    RobotiqTactileSensor(const char* portName,
                         void (*dataCallback)(const Fingers&),
                         unsigned int period_ms = 1,
                         ImuRange imuRange = IMU_RANGE_MAX);

    // Destructor: Stops thread and closes port
    ~RobotiqTactileSensor();

    // False when the port could not be opened, or once the sensor is lost
    // at runtime (unplugged, port error) or the callback threw, which also
    // stops data collection
    bool isConnected() const;

    // Get last error message; after a runtime loss, its cause
    const char* getLastError() const;

    // Get current data rate (bytes/sec)
    uint64_t getDataRate() const;

    // Manually stop/start data collection
    void stop();
    void start();

    // Query the firmware version; needs data collection running
    bool getFirmwareVersion(std::string& version, unsigned int timeout_ms = 2000);

    // Read the IMU range of each finger (0xE6); IMU_RANGE_DEFAULT before
    // firmware 2.4.0. Needs data collection running
    bool getImuRange(ImuRanges& ranges, unsigned int timeout_ms = 1000);

    // Select the IMU range of both fingers (0xE7); needs firmware 2.4.0 and
    // data collection running
    bool setImuRange(const ImuRange& range, unsigned int timeout_ms = 1000);

    // Average 1000 samples into baseline
    bool findBaseline(Fingers& baseline);
};
```

### IMU range

The accelerometer and gyroscope values are raw counts. Their scale depends on
the IMU range, which the host selects on hub firmware 2.4.0 and later (see
[USB_PROTOCOL.md](../USB_PROTOCOL.md#imu-full-scale)):

| `AccelRange` | Counts per g | `GyroRange` | Counts per dps |
|---|---|---|---|
| `G2` | 16384 | `Dps250` | 131 |
| `G4` | 8192 | `Dps500` | 65.5 |
| `G8` | 4096 | `Dps1000` | 32.8 |
| `G16` | 2048 | `Dps2000` | 16.4 |

**The SDK selects the widest range, ±16 g / ±2000 dps, when it connects**, and
before streaming starts, so every sample it delivers is at that range. Earlier
versions of the SDK left the hub at ±2 g / ±250 dps: on firmware 2.4.0, the
raw counts are now 8 times smaller. To keep the old scale, pass
`IMU_RANGE_DEFAULT` to the constructor. A hub before firmware 2.4.0 has only
±2 g / ±250 dps, whatever the constructor asks.

Scale with the range the hub reports:

```cpp
ImuRanges ranges = {};
if (sensor.getImuRange(ranges) && ranges.known[0])
{
    double g = data.finger[0].accelerometer[1] / lsbPerG(ranges.finger[0].accel);
    double dps = data.finger[0].gyroscope[0] / lsbPerDps(ranges.finger[0].gyro);
}
```

`setImuRange()` changes the range while streaming: samples delivered after it
returns are at the new range. A finger the hub has no range for (`known` false)
is reconnecting, and takes the range the SDK selected a few milliseconds later.

### Data Structures

```cpp
struct FingerData
{
    uint16_t staticTactile[28];      // 4x7 pressure array (row-major)
    int16_t dynamicTactile[1];       // Change in pressure
    int16_t accelerometer[3];        // X, Y, Z (raw counts, see IMU range)
    int16_t gyroscope[3];            // X, Y, Z (raw counts, see IMU range)
    int16_t magnetometer[3];         // X, Y, Z (raw ADC values)
    int16_t freebyte;             // unassigned byte (raw ADC value)
    uint16_t baseline[FINGER_STATIC_TACTILE_COUNT]; //place to save a baseline value to bias the sensors

};

struct Fingers
{
    int64_t timestamp;               // Milliseconds since start
    FingerData finger[2];            // 2 fingers
};
```


### Static Tactile Array Access

The `staticTactile` array is stored in row-major order:

```cpp
// Access element at row r, column c (0-indexed)
int index = row * FINGER_STATIC_TACTILE_COL + col;
uint16_t pressure = data.finger[f].staticTactile[index];

// Example: Access top-left corner
uint16_t topLeft = data.finger[0].staticTactile[0];

// Example: Access bottom-right corner
uint16_t bottomRight = data.finger[0].staticTactile[27];
```



## Troubleshooting

### refresh rate

the signal should be sent and recieved at 1000hz. run
```bash
./build/test_data_flow
```
to see if samples are being read at 1ms

### Example Output

```
========================================
  Data Flow Test
========================================
Connecting to: /dev/rq_tsf85_0

Connected! Monitoring data flow...
Press Ctrl+C to exit

Received 100 samples. Last timestamp: 100 ms
Received 200 samples. Last timestamp: 200 ms
Received 300 samples. Last timestamp: 300 ms
Received 400 samples. Last timestamp: 400 ms
```

Next, you can check that the dynamic data is being read correctly. A packt is considered "valid" if the dynamic data byte has a valudvalue in it. if you are losing packets it could be because this value is not being read correctly. check 

```bash
./build/test_packet_analysis
```

### Example Output

```
========================================
  Packet Analysis Test
========================================
This will show how many packets contain dynamic tactile data

Connected! Analyzing packets...
Let this run for 5-10 seconds...

Packets: 100, With dynamic: 100 (100%)
Packets: 200, With dynamic: 200 (100%)
Packets: 300, With dynamic: 300 (100%)
```

if you are losing reresh rate, but all packets recieved are valid, there could be issues with your sensors, cables, or usb permissions. Try running the TactileSensor UI or the SensorQuickstart python scripts and see if the problem persists. 

### Linux: Permission Denied

Add user to `dialout` group for serial port access:

```bash
sudo usermod -a -G dialout $USER
# Log out and log back in for changes to take effect
```

Aplly `udev` rules in the utils folder:

```bash
# Create udev rule
./apply_udev_rule.sh

#find sensor
./find_sensor_devices.sh

#give permissions
./set_sesnor_permissions.sh
```

### Connection Fails

1. **Verify port name**: Use `ls /dev/ttyACM*` (Linux), or after udev rule look for `/dev/rq_tsf85_*`
2. **Check cable**: Ensure USB cable is properly connected
3. **Test with other software**: Verify sensor works with original UI or the SensorQuickstart python script
4. **Check baud rate**: SDK uses 115200 baud (hardware default)

### No Data Received

1. **Check the connection**: if `isConnected()` turned false, `getLastError()` says why the port was lost
2. **Verify power**: Ensure sensor has adequate USB power
3. **Test with lower rate**: Try `period_ms = 10` instead of `1`

## Performance Notes

- **Default Rate**: 1ms period = 1000 samples/second
- **Typical Data Rate**: 9000-10000 bytes/second at 1ms period
- **CPU Usage**: ~2-5% on modern systems (background thread)
- **Latency**: Sub-millisecond from sensor to callback

## Architecture

The SDK uses a non blocking threaded architecture:

```
User Application Thread          Background USB Thread
-------------------              ---------------------

RobotiqTactileSensor()
  Open and configure the port
                        ------>  Start thread
                                 Send autosend command

                                 Loop:
                                   Wait for USB data
                                   Parse packets
Your callback() <-------           Call callback()

~RobotiqTactileSensor() ------>  Stop autosend
                                 Join thread
                                 Close port
```



**BSD 3-Clause License**

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the BSD 3-Clause conditions are met.

See [LICENSE](../../LICENSE) for details.

## Credits

- **Original UI Implementation**: Shahbaz Youssefi (2016)
- **C++ SDK Adaptation**: 2026
- **USB Protocol**: Based on Robotiq tactile sensor hardware specification

## Support

For issues, questions, or contributions:

1. Check this README and troubleshooting section
2. Review the `Quick_start.cpp` example
3. Examine the original tactile_sensor_ui implementation
4. Open an issue in the project repository

## References

- [Robotiq Sensor Documentation](https://robotiq.com/)
- Original tactile_sensor_ui: `../tactile_sensor_ui/`
