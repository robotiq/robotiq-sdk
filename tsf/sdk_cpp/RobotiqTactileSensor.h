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
#include <condition_variable>
#include <string>
#include <vector>
#include <stdint.h>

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
     */
    RobotiqTactileSensor(const char* portName,
                         void (*dataCallback)(const Fingers&),
                         unsigned int period_ms = 1);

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

    // Prevent copying
    RobotiqTactileSensor(const RobotiqTactileSensor&) = delete;
    RobotiqTactileSensor& operator=(const RobotiqTactileSensor&) = delete;
};

#endif // ROBOTIQ_TACTILE_SENSOR_H
