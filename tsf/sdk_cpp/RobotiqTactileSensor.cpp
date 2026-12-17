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

#include "RobotiqTactileSensor.h"
#include <cassert>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <exception>
#include <stdexcept>
#include <thread>
#include <tuple>
#include <utility>

#include <Robotiq/common/serial_error.hpp>
#include <Robotiq/common/serial_port.hpp>

class RobotiqTactileSensor::Port : public Robotiq::common::SerialPort
{
};

// ============================================================================
// USB Protocol Definitions (Preserved from original communicator.cpp)
// ============================================================================

enum UsbPacketSpecial
{
    USB_PACKET_START_BYTE = 0x9A,
    USB_PACKET_HEADER_SIZE = 4,
    USB_PACKET_MAX_DATA_SIZE = 256,
    USB_PACKET_MAX_SIZE = USB_PACKET_HEADER_SIZE + USB_PACKET_MAX_DATA_SIZE,
};

enum UsbCommands
{
    USB_COMMAND_READ_SENSORS = 0x61,
    USB_COMMAND_AUTOSEND_SYNC_SENSORS = 0x58,
    USB_COMMAND_AUTOSEND_ASYNC_SENSORS = 0x59,
    USB_COMMAND_ENTER_BOOTLOADER = 0xE2,
    USB_COMMAND_GET_VERSION = 0xE3,
    USB_COMMAND_GET_IMU_RANGE = 0xE6,
    USB_COMMAND_SET_IMU_RANGE = 0xE7,
};

// 0xE6 and 0xE7 reply [f0 accel, f0 gyro, f1 accel, f1 gyro]: FS_SEL codes,
// above 3 (0xFF) for a finger whose range is unknown.
static const uint8_t IMU_RANGE_REPLY_SIZE = 2 * FINGER_COUNT;
static const uint8_t IMU_RANGE_CODES = 4;

// Sensor types occupy the higher 4 bits, the 2 bits lower than that identify finger,
// and the lower 2 bits is used as an index.
enum UsbSensorType
{
    USB_SENSOR_TYPE_STATIC_TACTILE = 0x10,
    USB_SENSOR_TYPE_DYNAMIC_TACTILE = 0x20,
    USB_SENSOR_TYPE_ACCELEROMETER = 0x30,
    USB_SENSOR_TYPE_GYROSCOPE = 0x40,
    USB_SENSOR_TYPE_TEMPERATURE = 0x60,
    USB_SENSOR_TYPE_TIMESTAMP = 0x70,
};

struct UsbPacket
{
    uint8_t start_byte;
    uint8_t crc8;           // over command, data_length and data
    uint8_t command;        // 4 bits of flag (MSB) and 4 bits of command (LSB)
    uint8_t data_length;
    uint8_t data[USB_PACKET_MAX_DATA_SIZE];
};

// ============================================================================
// CRC-8 Implementation
// ============================================================================
// The firmware ignores the CRC: this returns the packet's own crc8 field, so
// received packets always pass and sent ones carry 0.

static uint8_t calcCrc8(uint8_t *data, size_t len)
{
    (void)len;
    return data[-1];
}



// ============================================================================
// USB Protocol Helper Functions
// ============================================================================

static const uint32_t USB_BAUDRATE = 115200;

// The largest frame takes ~23 ms at USB_BAUDRATE.
static const std::chrono::milliseconds USB_WRITE_TIMEOUT(100);

// Only sets how soon the read thread notices stop() and a version request.
static const std::chrono::milliseconds USB_READ_TIMEOUT(1);

// For each reply awaited while connecting.
static const std::chrono::milliseconds USB_REPLY_TIMEOUT(1000);

// False on a timeout.
static bool usbSend(Robotiq::common::SerialPort& port, uint8_t command,
                    const uint8_t *payload = nullptr, uint8_t length = 0)
{
    // crc8 must go out as 0 (see calcCrc8()).
    UsbPacket packet = {};
    packet.start_byte = USB_PACKET_START_BYTE;
    packet.command = command;
    packet.data_length = length;
    if (length > 0)
        memcpy(packet.data, payload, length);
    uint8_t *p = (uint8_t *)&packet;
    packet.crc8 = calcCrc8(p + 2, packet.data_length + 2);

    const size_t size = packet.data_length + USB_PACKET_HEADER_SIZE;
    const size_t sent = port.write(p, size, USB_WRITE_TIMEOUT);
    return sent == size && port.drain(USB_WRITE_TIMEOUT);
}

static bool usbReadByte(UsbPacket *packet, unsigned int *readSoFar, uint8_t d)
{
    uint8_t *p = (uint8_t *)packet;

    // Make sure start byte is seen
    if (*readSoFar == 0 && d != USB_PACKET_START_BYTE)
        return false;

    // Buffer the byte (making sure not to overflow the packet)
    if (*readSoFar < USB_PACKET_MAX_SIZE)
        p[*readSoFar] = d;
    ++*readSoFar;

    // If length is read, stop when done
    if (*readSoFar > 3 && *readSoFar >= (unsigned)packet->data_length + USB_PACKET_HEADER_SIZE)
    {
        *readSoFar = 0;

        // If CRC is ok, we have a new packet!  Return it.
        if (packet->crc8 == calcCrc8(p + 2, packet->data_length + 2))
            return true;

        // If CRC is not ok, find the next start byte and shift the packet back
        // in hopes of getting back in sync
        for (unsigned int i = 1; i < (unsigned)packet->data_length + USB_PACKET_HEADER_SIZE; ++i)
            if (p[i] == USB_PACKET_START_BYTE)
            {
                memmove(p, p + i, packet->data_length + USB_PACKET_HEADER_SIZE - i);
                *readSoFar = packet->data_length + USB_PACKET_HEADER_SIZE - i;
                break;
            }
    }

    return false;
}

static inline uint16_t parseBigEndian2(uint8_t *data)
{
    return (uint16_t)data[0] << 8 | data[1];
}

static uint8_t extractUint16(uint16_t *to, uint16_t toCount, uint8_t *data, unsigned int size)
{
    unsigned int cur;

    // Extract 16-bit values.  If not enough data, extract as much data as available
    for (cur = 0; 2 * cur + 1 < size && cur < toCount; ++cur)
        to[cur] = parseBigEndian2(&data[2 * cur]);

    // Return number of bytes read
    return cur * 2;
}

static inline uint64_t parseBigEndian8(uint8_t *data)
{
    return  (uint64_t)data[0] << 56 | (uint64_t)data[1] << 48
          | (uint64_t)data[2] << 40 | (uint64_t)data[3] << 32
          | (uint64_t)data[4] << 24 | (uint64_t)data[5] << 16
          | (uint64_t)data[6] << 8  | (uint64_t)data[7];
}

static unsigned int extractUint64(uint64_t *to, unsigned int toCount, uint8_t *data, unsigned int size)
{
    unsigned int cur;

    for (cur = 0; 8 * cur + 7 < size && cur < toCount; ++cur)
        to[cur] = parseBigEndian8(&data[8 * cur]);

    return cur * 8;
}

static void parseSensors(UsbPacket *packet, Fingers *fingers)
{
    for (unsigned int i = 0; i < packet->data_length;)
    {
        uint8_t sensorType = packet->data[i] & 0xF0;
        uint8_t f = packet->data[i] >> 2 & 0x03;
        ++i;

        if (f >= FINGER_COUNT)
            continue;

        uint8_t *sensorData = packet->data + i;
        unsigned int sensorDataBytes = packet->data_length - i;

        switch (sensorType)
        {
        case USB_SENSOR_TYPE_DYNAMIC_TACTILE:
            i += extractUint16((uint16_t *)fingers->finger[f].dynamicTactile,
                             FINGER_DYNAMIC_TACTILE_COUNT, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        case USB_SENSOR_TYPE_STATIC_TACTILE:
            i += extractUint16(fingers->finger[f].staticTactile,
                             FINGER_STATIC_TACTILE_COUNT, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        case USB_SENSOR_TYPE_ACCELEROMETER:
            i += extractUint16((uint16_t *)fingers->finger[f].accelerometer,
                             3, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        case USB_SENSOR_TYPE_GYROSCOPE:
            i += extractUint16((uint16_t *)fingers->finger[f].gyroscope,
                             3, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        case USB_SENSOR_TYPE_TEMPERATURE:
            i += extractUint16((uint16_t *)&fingers->finger[f].temperature,
                             1, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        case USB_SENSOR_TYPE_TIMESTAMP:
            i += extractUint64(&fingers->finger[f].timestamp,
                             1, sensorData, sensorDataBytes);
            fingers->finger[f].newDataAvailable = true;
            break;
        default:
            // Unknown sensor type — consume only the type byte (already done)
            // and continue, so forward-compatible additions don't kill the parse.
            break;
        }
    }
}

// An unreadable version is given the benefit of the doubt.
static bool firmwareAtLeast(const std::string& version, int major, int minor, int patch)
{
    for (size_t i = 0; i < version.size(); ++i)
    {
        int a = 0, b = 0, c = 0;
        if (std::isdigit(static_cast<unsigned char>(version[i])) &&
            (i == 0 || !std::isdigit(static_cast<unsigned char>(version[i - 1]))) &&
            std::sscanf(version.c_str() + i, "%d.%d.%d", &a, &b, &c) == 3)
            return std::make_tuple(a, b, c) >= std::make_tuple(major, minor, patch);
    }
    return true;
}

static ImuRanges decodeImuRanges(const uint8_t* reply)
{
    ImuRanges ranges = {};
    for (int f = 0; f < FINGER_COUNT; ++f)
    {
        const uint8_t accel = reply[2 * f];
        const uint8_t gyro = reply[2 * f + 1];
        ranges.known[f] = accel < IMU_RANGE_CODES && gyro < IMU_RANGE_CODES;
        if (ranges.known[f])
            ranges.finger[f] = {static_cast<AccelRange>(accel), static_cast<GyroRange>(gyro)};
    }
    return ranges;
}

static std::string describe(const ImuRange& range)
{
    return "+/-" + std::to_string(fullScaleG(range.accel)) + " g / +/-" +
           std::to_string(fullScaleDps(range.gyro)) + " dps";
}

// Empty when every finger that reports a range took the one requested; one
// reconnecting reports none, and takes it a few milliseconds later.
static std::string refusal(const ImuRanges& applied, const ImuRange& requested)
{
    std::string message;
    for (int f = 0; f < FINGER_COUNT; ++f)
        if (applied.known[f] && applied.finger[f] != requested)
            message += (message.empty() ? "" : "; ") + std::string("finger ") + std::to_string(f) + " kept " +
                       describe(applied.finger[f]) + " instead of " + describe(requested);
    return message;
}

// ============================================================================
// RobotiqTactileSensor Implementation
// ============================================================================

RobotiqTactileSensor::RobotiqTactileSensor(const char* portName,
                                           void (*dataCallback)(const Fingers&),
                                           unsigned int period_ms,
                                           ImuRange imuRange)
    : m_readThreadId(std::thread::id())
    , m_dataCallback(dataCallback)
    , m_period(0)
    , m_portName(portName)
    , m_receiveBuffer(1024)
    , m_dataRate(0)
    , m_calculatingBaseline(false)
    , m_state(State::Closed)
    , m_versionRequested(false)
    , m_versionReady(false)
    , m_imuRangeSelectable(false)
    , m_imuRangeCommand(0)
    , m_imuRangeData{}
    , m_imuRangeAwaited(0)
    , m_imuRangeReady(false)
    , m_imuRangeReply{}
{
    // The start command carries the period in one byte, where 0 stops.
    if (period_ms < 1 || period_ms > 255)
    {
        m_lastError = "Sampling period must be 1 to 255 ms, got " + std::to_string(period_ms);
        return;
    }
    m_period = static_cast<uint8_t>(period_ms);

    auto port = std::make_unique<Port>();
    try
    {
        port->open(portName, USB_BAUDRATE);
    }
    catch (const Robotiq::common::SerialError& error)
    {
        m_lastError = error.what();
        return;
    }
    m_port = std::move(port);

    try
    {
        selectImuRangeAtConnection(imuRange);
    }
    catch (const Robotiq::common::SerialError& error)
    {
        m_lastError = error.what();
        m_port->close();
        m_port.reset();
        return;
    }

    m_state = State::Collecting;
    m_thread = std::thread(&RobotiqTactileSensor::threadLoop, this);
}

RobotiqTactileSensor::~RobotiqTactileSensor()
{
    if (onReadThread())
    {
        std::fputs("RobotiqTactileSensor: deleted from its own data callback\n", stderr);
        std::terminate();
    }

    stop();
    if (m_thread.joinable())
        m_thread.join();
}

bool RobotiqTactileSensor::isConnected() const
{
    std::unique_lock<std::mutex> lk(m_mutex);
    return isConnected(lk);
}

bool RobotiqTactileSensor::isConnected(const std::unique_lock<std::mutex>& lock) const
{
    assert(lock.owns_lock() && lock.mutex() == &m_mutex);
    (void)lock;
    return m_state == State::Collecting || m_state == State::Stopped;
}

const char* RobotiqTactileSensor::getLastError() const
{
    std::lock_guard<std::mutex> lk(m_mutex);
    return m_state == State::Lost ? m_lossCause.c_str() : m_lastError.c_str();
}

uint64_t RobotiqTactileSensor::getDataRate() const
{
    return m_dataRate;
}

void RobotiqTactileSensor::stop()
{
    {
        std::lock_guard<std::mutex> lk(m_mutex);
        if (m_state != State::Collecting)
            return;
        m_state = State::Stopped;
    }
    m_stateChanged.notify_all();
}

void RobotiqTactileSensor::start()
{
    if (onReadThread())
    {
        {
            std::lock_guard<std::mutex> lk(m_mutex);
            if (m_state == State::Collecting)
                return;
        }
        // After stop(): ends collection, through threadLoop(), as the
        // thread cannot join itself.
        throw std::logic_error("start() called from the data callback after stop()");
    }

    {
        std::lock_guard<std::mutex> lk(m_mutex);
        if (m_state != State::Stopped)
            return;
    }
    // The old thread's stop command goes out before the new start command.
    // It can lose the sensor meanwhile (#65); untested, as a pty cannot
    // time the loss to that command.
    if (m_thread.joinable())
        m_thread.join();
    {
        std::lock_guard<std::mutex> lk(m_mutex);
        if (m_state != State::Stopped)
            return;
        m_state = State::Collecting;
        m_versionRequested = false;
        m_imuRangeCommand = 0;
    }
    m_thread = std::thread(&RobotiqTactileSensor::threadLoop, this);
}

bool RobotiqTactileSensor::getFirmwareVersion(std::string& version, unsigned int timeout_ms)
{
    // Only the read thread delivers the reply.
    if (onReadThread())
        throw std::logic_error("getFirmwareVersion() called from the data callback");
    std::unique_lock<std::mutex> lk(m_mutex);
    if (!isConnected(lk))
    {
        m_lastError = "Cannot query firmware version: sensor not connected";
        return false;
    }
    if (m_state == State::Stopped)
    {
        m_lastError = "Cannot query firmware version: data collection is stopped";
        return false;
    }

    m_versionReady = false;
    m_versionError.clear();
    m_firmwareVersion.clear();
    m_versionRequested = true;

    if (!m_stateChanged.wait_for(lk, std::chrono::milliseconds(timeout_ms), [this] {
            return m_versionReady || !m_versionError.empty() || m_state != State::Collecting;
        }))
    {
        m_lastError = "Timeout waiting for firmware version reply";
        return false;
    }
    if (m_versionReady)
    {
        version = m_firmwareVersion;
        return true;
    }
    m_lastError = m_versionError.empty()
                      ? "Data collection stopped before the firmware version reply"
                      : m_versionError;
    return false;
}

bool RobotiqTactileSensor::getImuRange(ImuRanges& ranges, unsigned int timeout_ms)
{
    // Only the read thread delivers the reply.
    if (onReadThread())
        throw std::logic_error("getImuRange() called from the data callback");
    if (!m_imuRangeSelectable)
    {
        std::unique_lock<std::mutex> lk(m_mutex);
        if (!isConnected(lk))
        {
            m_lastError = "Cannot read the IMU range: sensor not connected";
            return false;
        }
        for (int f = 0; f < FINGER_COUNT; ++f)
        {
            ranges.known[f] = true;
            ranges.finger[f] = IMU_RANGE_DEFAULT;
        }
        return true;
    }
    return queryImuRange(USB_COMMAND_GET_IMU_RANGE, nullptr, 0, ranges, timeout_ms, "read the IMU range");
}

bool RobotiqTactileSensor::setImuRange(const ImuRange& range, unsigned int timeout_ms)
{
    if (onReadThread())
        throw std::logic_error("setImuRange() called from the data callback");
    if (!m_imuRangeSelectable)
    {
        setLastError("Cannot select the IMU range: the hub's firmware is older than 2.4.0");
        return false;
    }
    const uint8_t data[2] = {static_cast<uint8_t>(range.accel), static_cast<uint8_t>(range.gyro)};
    ImuRanges applied = {};
    if (!queryImuRange(USB_COMMAND_SET_IMU_RANGE, data, sizeof data, applied, timeout_ms, "select the IMU range"))
        return false;
    const std::string refused = refusal(applied, range);
    if (refused.empty())
        return true;
    setLastError("The hub did not select the IMU range: " + refused);
    return false;
}

bool RobotiqTactileSensor::queryImuRange(uint8_t command, const uint8_t* data, uint8_t length,
                                         ImuRanges& ranges, unsigned int timeout_ms, const char* what)
{
    std::lock_guard<std::mutex> oneAtATime(m_imuRangeCallMutex);
    std::unique_lock<std::mutex> lk(m_mutex);
    if (!isConnected(lk))
    {
        m_lastError = std::string("Cannot ") + what + ": sensor not connected";
        return false;
    }
    if (m_state == State::Stopped)
    {
        m_lastError = std::string("Cannot ") + what + ": data collection is stopped";
        return false;
    }

    m_imuRangeCommand = command;
    if (length > 0)
        memcpy(m_imuRangeData, data, length);
    m_imuRangeAwaited = command;
    m_imuRangeReady = false;
    m_imuRangeError.clear();

    const bool ended = m_stateChanged.wait_for(lk, std::chrono::milliseconds(timeout_ms), [this] {
        return m_imuRangeReady || !m_imuRangeError.empty() || m_state != State::Collecting;
    });
    m_imuRangeAwaited = 0;
    m_imuRangeCommand = 0;
    if (!ended)
    {
        m_lastError = "Timeout waiting for the IMU range reply";
        return false;
    }
    if (m_imuRangeReady)
    {
        ranges = decodeImuRanges(m_imuRangeReply);
        return true;
    }
    m_lastError = m_imuRangeError.empty() ? "Data collection stopped before the IMU range reply" : m_imuRangeError;
    return false;
}

void RobotiqTactileSensor::setLastError(const std::string& error)
{
    std::lock_guard<std::mutex> lk(m_mutex);
    m_lastError = error;
}

bool RobotiqTactileSensor::findBaseline(Fingers& baseline)
{
    // Only the read thread delivers the samples.
    if (onReadThread())
        throw std::logic_error("findBaseline() called from the data callback");
    {
        std::unique_lock<std::mutex> lk(m_mutex);
        if (!isConnected(lk))
        {
            m_lastError = "Cannot calculate baseline: sensor not connected";
            return false;
        }
        if (m_state == State::Stopped)
        {
            m_lastError = "Cannot calculate baseline: data collection is stopped";
            return false;
        }
    }

    // Initialize baseline to zero
    memset(&baseline, 0, sizeof(Fingers));

    // Reserve space for 1000 samples
    m_baselineMutex.lock();
    m_baselineSamples.clear();
    m_baselineSamples.reserve(1000);
    m_calculatingBaseline = true;
    m_baselineMutex.unlock();

    // Give thread time to start collecting samples
    std::this_thread::sleep_for(std::chrono::milliseconds(50));

    // Wait for 1000 samples to be collected
    // The threadLoop will fill m_baselineSamples when m_calculatingBaseline is true
    size_t sampleCount = 0;
    size_t lastCount = 0;
    int timeout_counter = 0;
    const int MAX_TIMEOUT = 500; // 5 seconds max (500 * 10ms)

    while (sampleCount < 1000)
    {
        std::this_thread::sleep_for(std::chrono::milliseconds(10));

        // Check sample count within mutex (thread-safe)
        m_baselineMutex.lock();
        sampleCount = m_baselineSamples.size();
        m_baselineMutex.unlock();

        // Debug output every 100ms to show progress
        if (timeout_counter % 10 == 0 && sampleCount != lastCount)
        {
            // Don't print anything yet, just track
            lastCount = sampleCount;
        }

        // Check if still connected
        if (!isConnected())
        {
            m_calculatingBaseline = false;
            setLastError("Connection lost during baseline calculation");
            return false;
        }

        // Timeout protection - but give more detail
        timeout_counter++;
        if (timeout_counter >= MAX_TIMEOUT)
        {
            m_calculatingBaseline = false;
            char errBuf[256];
            snprintf(errBuf, sizeof(errBuf),
                    "Timeout during baseline calculation (collected %zu/1000 samples)",
                    sampleCount);
            setLastError(errBuf);
            return false;
        }
    }

    // Calculate averages
    m_baselineMutex.lock();
    m_calculatingBaseline = false;

    // Accumulate values for each taxel
    uint32_t accumulator[FINGER_COUNT][FINGER_STATIC_TACTILE_COUNT] = {0};

    for (const auto& sample : m_baselineSamples)
    {
        for (int f = 0; f < FINGER_COUNT; f++)
        {
            for (int i = 0; i < FINGER_STATIC_TACTILE_COUNT; i++)
            {
                accumulator[f][i] += sample.finger[f].staticTactile[i];
            }
        }
    }

    // Calculate averages and store in baseline
    for (int f = 0; f < FINGER_COUNT; f++)
    {
        for (int i = 0; i < FINGER_STATIC_TACTILE_COUNT; i++)
        {
            baseline.finger[f].baseline[i] = accumulator[f][i] / 1000;
        }
    }

    m_baselineSamples.clear();
    m_baselineMutex.unlock();

    return true;
}

bool RobotiqTactileSensor::onReadThread() const
{
    return m_readThreadId == std::this_thread::get_id();
}

void RobotiqTactileSensor::threadLoop()
{
    m_readThreadId = std::this_thread::get_id();
    try
    {
        collectData();
    }
    catch (const Robotiq::common::SerialError& error)
    {
        endCollection(std::string("Connection lost: ") + error.what());
    }
    // From the data callback, or out of memory: the port still works.
    catch (const std::exception& error)
    {
        sendStopCommand();
        endCollection(std::string("Data collection stopped: ") + error.what());
    }
    catch (...)
    {
        sendStopCommand();
        endCollection("Data collection stopped: unknown exception");
    }

    {
        std::lock_guard<std::mutex> lk(m_mutex);
        m_versionRequested = false;
        m_imuRangeCommand = 0;
    }
    m_stateChanged.notify_all();
    // A later thread may reuse the id.
    m_readThreadId = std::thread::id();
}

void RobotiqTactileSensor::sendStopCommand() noexcept
{
    // Best effort: the port closes next either way.
    try
    {
        const uint8_t stopPeriod = 0;
        (void)usbSend(*m_port, USB_COMMAND_AUTOSEND_SYNC_SENSORS, &stopPeriod, 1);
    }
    catch (...)
    {
    }
}

void RobotiqTactileSensor::endCollection(const std::string& cause)
{
    // Closed so a re-plugged sensor gets its name back.
    m_port->close();
    m_dataRate = 0;
    std::lock_guard<std::mutex> lk(m_mutex);
    if (m_state != State::Lost)
    {
        m_lossCause = cause;
        m_state = State::Lost;
    }
}

void RobotiqTactileSensor::collectData()
{
    UsbPacket recv = {};
    unsigned int recvSoFar = 0;

    // Timer for timestamps
    auto startTime = std::chrono::steady_clock::now();

    // Timer and info used to calculate data rate
    auto dataRateTime = std::chrono::steady_clock::now();
    unsigned int receivedBytes = 0;

    // Gathered data
    Fingers fingers = {0};

    if (!usbSend(*m_port, USB_COMMAND_AUTOSEND_SYNC_SENSORS, &m_period, 1))
        throw Robotiq::common::SerialError("the sensor did not take the start command");

    uint8_t* buffer = reinterpret_cast<uint8_t*>(m_receiveBuffer.data());
    while (true)
    {
        bool versionRequested = false;
        uint8_t imuRangeCommand = 0;
        uint8_t imuRangeData[2] = {};
        {
            std::lock_guard<std::mutex> lk(m_mutex);
            if (m_state != State::Collecting)
                break;
            std::swap(versionRequested, m_versionRequested);
            std::swap(imuRangeCommand, m_imuRangeCommand);
            memcpy(imuRangeData, m_imuRangeData, sizeof imuRangeData);
        }
        if (versionRequested)
            sendVersionRequest();
        if (imuRangeCommand != 0)
            sendImuRangeRequest(imuRangeCommand, imuRangeData);

        int64_t available = static_cast<int64_t>(m_port->readSome(
            buffer, m_receiveBuffer.size(), USB_READ_TIMEOUT));
        if (available == 0)
            continue;

        // Show progress
        receivedBytes += available;
        auto now = std::chrono::steady_clock::now();
        auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - dataRateTime).count();
        if (elapsed > 200)
        {
            m_dataRate = (uint64_t)receivedBytes * 1000 / elapsed;
            receivedBytes = 0;
            dataRateTime = now;
        }

        // Parse packets and store sensor values
        for (int64_t i = 0; i < available; ++i)
        {
            if (usbReadByte(&recv, &recvSoFar, m_receiveBuffer[i]))
            {
                // Firmware-version reply: hand off to any waiting getFirmwareVersion() call
                if (recv.command == USB_COMMAND_GET_VERSION)
                {
                    {
                        std::lock_guard<std::mutex> lk(m_mutex);
                        m_firmwareVersion.assign(
                            reinterpret_cast<const char *>(recv.data),
                            recv.data_length);
                        m_versionReady = true;
                    }
                    m_stateChanged.notify_all();
                    continue;
                }

                if (recv.command == USB_COMMAND_GET_IMU_RANGE || recv.command == USB_COMMAND_SET_IMU_RANGE)
                {
                    {
                        std::lock_guard<std::mutex> lk(m_mutex);
                        if (recv.command == m_imuRangeAwaited && recv.data_length == IMU_RANGE_REPLY_SIZE)
                        {
                            memcpy(m_imuRangeReply, recv.data, IMU_RANGE_REPLY_SIZE);
                            m_imuRangeReady = true;
                        }
                    }
                    m_stateChanged.notify_all();
                    continue;
                }

                // Any other non-sensor reply is ignored to avoid mis-parsing
                if (recv.command != USB_COMMAND_AUTOSEND_SYNC_SENSORS &&
                    recv.command != USB_COMMAND_AUTOSEND_ASYNC_SENSORS &&
                    recv.command != USB_COMMAND_READ_SENSORS)
                {
                    continue;
                }

                parseSensors(&recv, &fingers);

                // A packet may carry data for one or both fingers. Fire the
                // callback once per packet whenever any finger was updated.
                bool anyNew = false;
                for (int f = 0; f < FINGER_COUNT; f++)
                    if (fingers.finger[f].newDataAvailable)
                    {
                        anyNew = true;
                        break;
                    }

                if (anyNew)
                {
                    auto timestamp = std::chrono::steady_clock::now();
                    fingers.timestamp = std::chrono::duration_cast<std::chrono::milliseconds>(
                        timestamp - startTime).count();

                    // If calculating baseline, store sample instead of calling callback
                    if (m_calculatingBaseline)
                    {
                        m_baselineMutex.lock();
                        if (m_baselineSamples.size() < 1000)
                        {
                            m_baselineSamples.push_back(fingers);
                        }
                        m_baselineMutex.unlock();
                    }
                    else if (m_dataCallback)
                    {
                        m_dataCallback(fingers);
                    }

                    // Clear flags so the next packet starts fresh
                    for (int f = 0; f < FINGER_COUNT; f++)
                        fingers.finger[f].newDataAvailable = false;
                }
            }
        }
    }

    // Best effort: the port closes next either way.
    const uint8_t stopPeriod = 0;
    (void)usbSend(*m_port, USB_COMMAND_AUTOSEND_SYNC_SENSORS, &stopPeriod, 1);
}

void RobotiqTactileSensor::sendVersionRequest()
{
    if (usbSend(*m_port, USB_COMMAND_GET_VERSION))
        return;
    {
        std::lock_guard<std::mutex> lk(m_mutex);
        m_versionError = "Failed to send GET_VERSION command";
    }
    m_stateChanged.notify_all();
}

void RobotiqTactileSensor::sendImuRangeRequest(uint8_t command, const uint8_t* data)
{
    const bool set = command == USB_COMMAND_SET_IMU_RANGE;
    if (usbSend(*m_port, command, set ? data : nullptr, set ? 2 : 0))
        return;
    {
        std::lock_guard<std::mutex> lk(m_mutex);
        m_imuRangeError = "Failed to send the IMU range command";
    }
    m_stateChanged.notify_all();
}

void RobotiqTactileSensor::selectImuRangeAtConnection(const ImuRange& range)
{
    std::vector<uint8_t> reply;
    // Without a version, the range left by the last host is unknown: ask rather than assume the default.
    if (exchange(USB_COMMAND_GET_VERSION, nullptr, 0, reply, USB_REPLY_TIMEOUT) &&
        !firmwareAtLeast(std::string(reply.begin(), reply.end()), 2, 4, 0))
        return;
    m_imuRangeSelectable = true;

    const uint8_t data[2] = {static_cast<uint8_t>(range.accel), static_cast<uint8_t>(range.gyro)};
    if (!exchange(USB_COMMAND_SET_IMU_RANGE, data, sizeof data, reply, USB_REPLY_TIMEOUT) ||
        reply.size() != IMU_RANGE_REPLY_SIZE)
    {
        m_lastError = "The hub did not confirm the IMU range: read it with getImuRange()";
        return;
    }
    const std::string refused = refusal(decodeImuRanges(reply.data()), range);
    if (!refused.empty())
        m_lastError = "The hub did not select the IMU range: " + refused;
}

bool RobotiqTactileSensor::exchange(uint8_t command, const uint8_t* data, uint8_t length,
                                    std::vector<uint8_t>& reply, std::chrono::milliseconds timeout)
{
    if (!usbSend(*m_port, command, data, length))
    {
        char name[8];
        std::snprintf(name, sizeof name, "0x%02X", command);
        throw Robotiq::common::SerialError(std::string("the sensor did not take command ") + name);
    }

    UsbPacket packet = {};
    unsigned int readSoFar = 0;
    uint8_t* buffer = reinterpret_cast<uint8_t*>(m_receiveBuffer.data());
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    for (auto now = std::chrono::steady_clock::now(); now < deadline; now = std::chrono::steady_clock::now())
    {
        const size_t available = m_port->readSome(
            buffer, m_receiveBuffer.size(),
            std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now));
        // A hub left streaming by an earlier run sends samples meanwhile.
        for (size_t i = 0; i < available; ++i)
            if (usbReadByte(&packet, &readSoFar, buffer[i]) && packet.command == command)
            {
                reply.assign(packet.data, packet.data + packet.data_length);
                return true;
            }
    }
    return false;
}
