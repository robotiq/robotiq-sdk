// SPDX-License-Identifier: BSD-3-Clause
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

// Robotiq Tactile Sensor C++ SDK - Quick Start Example

#include "RobotiqTactileSensor.h"
#include <iostream>
#include <iomanip>
#include <cmath>
#include <csignal>
#include <atomic>
#include <chrono>

// Global flag for graceful shutdown
std::atomic<bool> g_running(true);

// Gate that suppresses the streaming display until baseline is complete
std::atomic<bool> g_baselineDone(false);

// Global baseline data
Fingers g_baseline = {0};

// The IMU range of each finger, to turn raw counts into g and dps; read once
// connected, before the display starts.
ImuRange g_imuRange[FINGER_COUNT] = {IMU_RANGE_MAX, IMU_RANGE_MAX};

// Display update throttling (limit to ~30 Hz for smooth terminal display)
static std::chrono::steady_clock::time_point g_lastDisplayUpdate;
static const int DISPLAY_UPDATE_INTERVAL_MS = 16;  // ~30 Hz (adjust: 16ms=60Hz, 50ms=20Hz)

void signalHandler(int signum)
{
    std::cout << "\nReceived signal " << signum << ", shutting down..." << std::endl;
    g_running = false;
}

// Callback function that receives sensor data
void onSensorData(const Fingers& data)
{
    // Don't display anything until baseline calculation is done — otherwise
    // the streaming display would overwrite the connection / firmware /
    // baseline-progress messages printed from main().
    if (!g_baselineDone)
        return;

    // Throttle display updates to prevent terminal overload
    auto now = std::chrono::steady_clock::now();
    auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - g_lastDisplayUpdate).count();

    // THIS is for a smooth display in the terminal, feel free to remove or adjust
    if (elapsed < DISPLAY_UPDATE_INTERVAL_MS)
    {
        return;  // Skip this update - terminal can't keep up with 1000 Hz
    }

    g_lastDisplayUpdate = now;

    // Clear entire screen and move cursor to row 1, column 1
    std::cout << "\033[2J\033[1;1H" << std::flush;

    std::cout << "========================================" << std::endl;
    std::cout << "  Robotiq Tactile Sensor Quick Start" << std::endl;
    std::cout << "========================================" << std::endl;
    std::cout << "Timestamp: " << data.timestamp << " ms" << std::endl;
    std::cout << std::endl;

    // Display data for both fingers
    for (int f = 0; f < FINGER_COUNT; f++)
    {
        std::cout << "--- Finger " << f << " ---" << std::endl;
        std::cout << std::endl;

        // Display static tactile array (7x4 grid) - baseline subtracted
        std::cout << "Static Tactile (7x4 pressure grid, baseline-subtracted):" << std::endl;

        for (int row = 0; row < FINGER_STATIC_TACTILE_ROW; row++)
        {
            std::cout << "  ";
            for (int col = 0; col < FINGER_STATIC_TACTILE_COL; col++)
            {
                int idx = row * FINGER_STATIC_TACTILE_COL + col;
                int16_t value = data.finger[f].staticTactile[idx] - g_baseline.finger[f].baseline[idx];
                std::cout << std::setw(6) << value << " ";
            }
            std::cout << std::endl;
        }
        std::cout << std::endl;

        // Display dynamic tactile (raw value)
        std::cout << "Dynamic Tactile: " << data.finger[f].dynamicTactile[0] << std::endl;
        std::cout << std::endl;

        // Display accelerometer, in g
        const double perG = lsbPerG(g_imuRange[f].accel);
        std::cout << std::fixed << std::setprecision(3)
                  << "Accelerometer:  "
                  << "X=" << data.finger[f].accelerometer[0] / perG << ", "
                  << "Y=" << data.finger[f].accelerometer[1] / perG << ", "
                  << "Z=" << data.finger[f].accelerometer[2] / perG << " g" << std::endl;

        // Display gyroscope, in degrees per second
        const double perDps = lsbPerDps(g_imuRange[f].gyro);
        std::cout << std::setprecision(1)
                  << "Gyroscope:      "
                  << "X=" << data.finger[f].gyroscope[0] / perDps << ", "
                  << "Y=" << data.finger[f].gyroscope[1] / perDps << ", "
                  << "Z=" << data.finger[f].gyroscope[2] / perDps << " dps" << std::endl;

        // Display per-finger timestamp
        std::cout << "Timestamp:      " << data.finger[f].timestamp << std::endl;

    }

    std::cout << "Press Ctrl+C to exit..." << std::endl;
    std::cout << std::flush;  // Ensure all output is written to terminal
}

int main(int argc, char* argv[])
{
    // Disable output buffering for immediate terminal updates
    std::cout.setf(std::ios::unitbuf);

    // Set up signal handler for graceful shutdown
    signal(SIGINT, signalHandler);
    signal(SIGTERM, signalHandler);

    // Determine serial port
    const char* portName = "/dev/rq_tsf85_0";  // Default for Linux
    if (argc > 1)
        portName = argv[1];

    std::cout << "========================================" << std::endl;
    std::cout << "  Robotiq Tactile Sensor Quick Start" << std::endl;
    std::cout << "========================================" << std::endl;
    std::cout << "Connecting to: " << portName << std::endl;
    std::cout << "Sampling rate: 1000 Hz (1ms period)" << std::endl;
    std::cout << std::endl;

    // Create sensor instance (will start data collection automatically)
    RobotiqTactileSensor sensor(portName, onSensorData, 1);

    // Check if connection was successful
    if (!sensor.isConnected())
    {
        std::cerr << "ERROR: " << sensor.getLastError() << std::endl;
        std::cerr << std::endl;
        std::cerr << "Usage: " << argv[0] << " [serial_port]" << std::endl;
        std::cerr << "  serial_port: Serial port path (default: /dev/rq_tsf85_0)" << std::endl;
        std::cerr << "  Examples: /dev/rq_tsf85_0 (Linux), /dev/ttyACM0 (Linux), COM3 (Windows)" << std::endl;
        return 1;
    }

    std::cout << "Connected! Waiting for initial data..." << std::endl;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));

    // Query and print firmware version
    std::string fwVersion;
    if (sensor.getFirmwareVersion(fwVersion))
    {
        std::cout << "Firmware version: " << fwVersion << std::endl;
    }
    else
    {
        std::cout << "Warning: could not read firmware version ("
                  << sensor.getLastError() << ")" << std::endl;
    }

    // The SDK selected the widest IMU range when it connected; a hub before
    // firmware 2.4.0 has only +/-2 g / +/-250 dps.
    ImuRanges ranges = {};
    if (sensor.getImuRange(ranges))
    {
        for (int f = 0; f < FINGER_COUNT; f++)
        {
            // A finger reconnecting takes the range the SDK selected.
            if (ranges.known[f])
                g_imuRange[f] = ranges.finger[f];
            std::cout << "Finger " << f << " IMU range: +/-" << fullScaleG(g_imuRange[f].accel) << " g / +/-"
                      << fullScaleDps(g_imuRange[f].gyro) << " dps" << std::endl;
        }
    }
    else
    {
        std::cout << "Warning: could not read the IMU range (" << sensor.getLastError()
                  << "), assuming +/-16 g / +/-2000 dps" << std::endl;
    }
    std::cout << std::endl;

    std::cout << "Calculating baseline (1000 samples, ~1 second)..." << std::endl;
    std::cout << "Please do not touch the sensor..." << std::endl;
    std::cout << std::endl;

    auto startTime = std::chrono::steady_clock::now();

    // Calculate baseline (average of 1000 samples)
    if (!sensor.findBaseline(g_baseline))
    {
        std::cerr << "ERROR: Failed to calculate baseline: " << sensor.getLastError() << std::endl;
        return 1;
    }

    auto endTime = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration_cast<std::chrono::milliseconds>(endTime - startTime).count();

    std::cout << "Baseline calculated successfully in " << duration << " ms!" << std::endl;
    std::cout << "Starting data display..." << std::endl;
    std::cout << std::endl;

    // Initialize display throttling timestamp
    g_lastDisplayUpdate = std::chrono::steady_clock::now();

    // Now allow the callback to render to the terminal
    g_baselineDone = true;

    // Main loop - just wait for Ctrl+C
    while (g_running)
    {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));

        if (!sensor.isConnected())
        {
            std::cerr << "\nERROR: " << sensor.getLastError() << std::endl;
            return 1;
        }
    }

    std::cout << std::endl;
    std::cout << "Shutting down sensor..." << std::endl;
    // Sensor destructor will handle cleanup

    return 0;
}
