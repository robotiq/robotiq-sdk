// SPDX-License-Identifier: BSD-3-Clause
// Copyright (c) 2016 Shahbaz Youssefi
// Copyright (c) 2026 Robotiq
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are met:
//
//    * Redistributions of source code must retain the above copyright
//      notice, this list of conditions and the following disclaimer.
//
//    * Redistributions in binary form must reproduce the above copyright
//      notice, this list of conditions and the following disclaimer in the
//      documentation and/or other materials provided with the distribution.
//
//    * Neither the name of the copyright holder nor the names of its
//      contributors may be used to endorse or promote products derived from
//      this software without specific prior written permission.
//
// THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
// AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
// IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
// ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
// LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
// CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
// SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
// INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
// CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
// ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
// POSSIBILITY OF SUCH DAMAGE.

// Robotiq Tactile Sensor C++ SDK
// Based on Robotiq Tactile Sensor UI.

#ifndef ROBOTIQ_TACTILE_SENSOR_H
#define ROBOTIQ_TACTILE_SENSOR_H

#include "finger_data.h"
#include <thread>
#include <memory>
#include <atomic>
#include <mutex>
#include <chrono>
#include <condition_variable>
#include <string>
#include <vector>
#include <stdint.h>

/**
 * @brief Full scale of the fingertip IMU's accelerometer
 *
 * The ICM-20948's FS_SEL code. Raw counts per g: 16384, 8192, 4096, 2048.
 */
enum class AccelRange : uint8_t
{
    G2,
    G4,
    G8,
    G16
};

/**
 * @brief Full scale of the fingertip IMU's gyroscope
 *
 * The ICM-20948's FS_SEL code. Raw counts per dps: 131, 65.5, 32.8, 16.4.
 */
enum class GyroRange : uint8_t
{
    Dps250,
    Dps500,
    Dps1000,
    Dps2000
};

/**
 * @brief The range of the fingertip IMU, selected with USB command 0xE7
 *
 * Needs hub firmware 2.4.0; an older hub runs at IMU_RANGE_DEFAULT.
 */
struct ImuRange
{
    AccelRange accel;
    GyroRange gyro;
};

inline bool operator==(const ImuRange& a, const ImuRange& b)
{
    return a.accel == b.accel && a.gyro == b.gyro;
}

inline bool operator!=(const ImuRange& a, const ImuRange& b)
{
    return !(a == b);
}

/// ±2 g / ±250 dps: the hub's own default, and the only range before firmware 2.4.0.
constexpr ImuRange IMU_RANGE_DEFAULT = {AccelRange::G2, GyroRange::Dps250};

/// ±16 g / ±2000 dps: the range the SDK selects unless told otherwise.
constexpr ImuRange IMU_RANGE_MAX = {AccelRange::G16, GyroRange::Dps2000};

/// Raw accelerometer counts per g, as the ICM-20948 datasheet gives them.
inline double lsbPerG(AccelRange range)
{
    static const double LSB[] = {16384.0, 8192.0, 4096.0, 2048.0};
    return LSB[static_cast<int>(range)];
}

/// Raw gyroscope counts per degree per second, as the ICM-20948 datasheet gives them.
inline double lsbPerDps(GyroRange range)
{
    static const double LSB[] = {131.0, 65.5, 32.8, 16.4};
    return LSB[static_cast<int>(range)];
}

/// The full scale in g: 2, 4, 8 or 16.
inline int fullScaleG(AccelRange range)
{
    return 2 << static_cast<int>(range);
}

/// The full scale in degrees per second: 250, 500, 1000 or 2000.
inline int fullScaleDps(GyroRange range)
{
    return 250 << static_cast<int>(range);
}

/**
 * @brief The IMU range of each finger, as the hub reports it
 */
struct ImuRanges
{
    /// False for a finger the hub has no range for: absent, or reconnecting.
    bool known[FINGER_COUNT];
    ImuRange finger[FINGER_COUNT];
};

/**
 * @class RobotiqTactileSensor
 * @brief Cross-platform C++ SDK for Robotiq Tactile Sensor
 *
 * This class provides a threaded interface to communicate with Robotiq tactile sensors
 * via USB serial port. Data is collected in a background thread at configurable rates
 * and delivered via callback function.
 *
 * Call start() and the destructor from one thread: they join the read thread.
 */
class RobotiqTactileSensor
{
public:
    /**
     * @brief Constructor - Opens serial port and starts data collection
     * @param portName Serial port path (e.g., "/dev/ttyACM0" or the udev alias
     *        "/dev/rq_tsf85_0" on Linux, "COM3" on Windows)
     * @param dataCallback Function pointer called when new sensor data
     *        arrives, on the read thread. An exception it throws ends
     *        collection and disconnects; getLastError() reports it.
     * @param period_ms Sampling period in milliseconds, 1 to 255 (default:
     *        1 ms for 1 kHz); outside that range the port is not opened
     * @param imuRange IMU range to select before streaming starts (default:
     *        the widest, ±16 g / ±2000 dps). Every sample delivered is at it.
     *        A hub before firmware 2.4.0 has only ±2 g / ±250 dps: scale with
     *        getImuRange(). The SDK asks the firmware version first, and waits
     *        up to 1 s for each reply. A hub that does not confirm the range
     *        still connects, with getLastError() saying so.
     */
    RobotiqTactileSensor(const char* portName,
                         void (*dataCallback)(const Fingers&),
                         unsigned int period_ms = 1,
                         ImuRange imuRange = IMU_RANGE_MAX);

    /**
     * @brief Destructor - Stops thread and closes port
     *
     * Never call from the data callback, which runs on the thread it joins:
     * that terminates the program.
     */
    ~RobotiqTactileSensor();

    /**
     * @brief Check that the sensor is connected
     * @return false when the port could not be opened or the sensor was lost
     */
    bool isConnected() const;

    /**
     * @brief Get last error message
     * @return Error description string (empty if no error); once the sensor
     *         is lost, the cause. Valid until the next call on this object;
     *         read it from the thread that makes the calls.
     */
    const char* getLastError() const;

    /**
     * @brief Get current data rate in bytes/sec
     * @return Data rate
     */
    uint64_t getDataRate() const;

    /**
     * @brief Manually stop data collection
     *
     * Returns at once: the data callback may still fire shortly after.
     */
    void stop();

    /**
     * @brief Manually start data collection (after stop)
     *
     * Called from the data callback, it does nothing while collecting;
     * after stop(), it ends collection instead.
     */
    void start();

    /**
     * @brief Query the firmware version string from the sensor
     *
     * Needs data collection running. Called from the data callback, it
     * ends collection instead.
     *
     * @param version Output parameter receiving the ASCII firmware version
     * @param timeout_ms Maximum time to wait for a reply (default 2000 ms)
     * @return false on failure; getLastError() says why
     */
    bool getFirmwareVersion(std::string& version, unsigned int timeout_ms = 2000);

    /**
     * @brief Read the IMU range of each finger, to scale the raw counts
     *
     * Asks a hub of firmware 2.4.0 or later (USB command 0xE6). An older hub
     * runs at IMU_RANGE_DEFAULT, which this returns without asking. Needs
     * data collection running; called from the data callback, it ends
     * collection instead.
     *
     * @param ranges Output parameter receiving the range of each finger
     * @param timeout_ms Maximum time to wait for a reply (default 1000 ms)
     * @return false on failure; getLastError() says why
     */
    bool getImuRange(ImuRanges& ranges, unsigned int timeout_ms = 1000);

    /**
     * @brief Select the IMU range of both fingers (USB command 0xE7)
     *
     * Samples delivered after it returns true are at the new range; the few
     * delivered during the call may be at either. A finger reconnecting
     * meanwhile takes the range a few milliseconds later. Needs hub firmware
     * 2.4.0 and data collection running; called from the data callback, it
     * ends collection instead.
     *
     * @param range The range to select
     * @param timeout_ms Maximum time to wait for the hub (default 1000 ms)
     * @return false when the hub is older than 2.4.0, did not answer, or a
     *         finger kept another range; getLastError() says why
     */
    bool setImuRange(const ImuRange& range, unsigned int timeout_ms = 1000);

    /**
     * @brief Calculate baseline values by averaging 1000 samples
     *
     * This function collects 1000 samples from the sensor and calculates
     * the average value for each taxel. These baseline values are stored
     * in the Fingers structure and can be subtracted from future readings.
     * Needs data collection running. Called from the data callback, it
     * ends collection instead.
     *
     * @param baseline Reference to Fingers structure to store baseline values
     * @return true if baseline calculated successfully, false otherwise
     */
    bool findBaseline(Fingers& baseline);

private:
    // Internal thread function
    void threadLoop();

    // Throws Robotiq::common::SerialError when the port fails.
    void collectData();

    // So a sensor left streaming does not fill the next open's input.
    void sendStopCommand() noexcept;

    // Closes the port and disconnects; the first cause is kept.
    void endCollection(const std::string& cause);

    void setLastError(const std::string& error);

    // The lock, on m_mutex, proves the caller holds it.
    bool isConnected(const std::unique_lock<std::mutex>& lock) const;

    void sendVersionRequest();

    // Before the read thread runs: the firmware version, then the range.
    // Throws Robotiq::common::SerialError when the port fails.
    void selectImuRangeAtConnection(const ImuRange& range);

    // Sends a command and waits for the reply carrying the same command,
    // skipping any other packet. Before the read thread runs only.
    bool exchange(uint8_t command, const uint8_t* data, uint8_t length,
                  std::vector<uint8_t>& reply, std::chrono::milliseconds timeout);

    // 0xE6 or 0xE7, through the read thread.
    bool queryImuRange(uint8_t command, const uint8_t* data, uint8_t length,
                       ImuRanges& ranges, unsigned int timeout_ms, const char* what);

    void sendImuRangeRequest(uint8_t command, const uint8_t* data);

    bool onReadThread() const;

    // A Robotiq::common::SerialPort, whose versioned namespace stays out of
    // this header.
    class Port;

    // Null when the open failed. Once the read thread runs, only it touches
    // the port: the serial transport is not thread-safe.
    std::unique_ptr<Port> m_port;

    std::thread m_thread;
    // Set by threadLoop() itself: start() may still be assigning m_thread.
    std::atomic<std::thread::id> m_readThreadId;

    // Callback
    void (*m_dataCallback)(const Fingers&);

    // Configuration
    // As the start command sends it; set once checked.
    uint8_t m_period;
    std::string m_portName;

    // Buffers
    std::vector<char> m_receiveBuffer;

    // Data rate tracking
    std::atomic<uint64_t> m_dataRate;

    // Baseline calculation
    std::atomic<bool> m_calculatingBaseline;
    std::vector<Fingers> m_baselineSamples;
    std::mutex m_baselineMutex;

    // Closed: never opened (the open failed or the period was rejected).
    // Stopped: by stop(), still connected. Lost: the read thread failed;
    // m_lossCause says why.
    enum class State
    {
        Closed,
        Collecting,
        Stopped,
        Lost
    };

    // Guards the fields below, shared with the read thread.
    mutable std::mutex m_mutex;
    std::condition_variable m_stateChanged;
    State m_state;
    std::string m_lastError;
    std::string m_lossCause;
    bool m_versionRequested;
    bool m_versionReady;
    std::string m_firmwareVersion;
    std::string m_versionError;
    // Whether the hub's firmware (2.4.0) knows 0xE6 / 0xE7.
    bool m_imuRangeSelectable;
    // A 0xE6 or 0xE7 for the read thread to send (0: none), the command
    // whose reply is awaited, and that reply.
    uint8_t m_imuRangeCommand;
    uint8_t m_imuRangeData[2];
    uint8_t m_imuRangeAwaited;
    bool m_imuRangeReady;
    uint8_t m_imuRangeReply[2 * FINGER_COUNT];
    std::string m_imuRangeError;
    // One range query at a time: the hub answers two 0xE7 with one reply.
    std::mutex m_imuRangeCallMutex;

    // Prevent copying
    RobotiqTactileSensor(const RobotiqTactileSensor&) = delete;
    RobotiqTactileSensor& operator=(const RobotiqTactileSensor&) = delete;
};

#endif // ROBOTIQ_TACTILE_SENSOR_H
