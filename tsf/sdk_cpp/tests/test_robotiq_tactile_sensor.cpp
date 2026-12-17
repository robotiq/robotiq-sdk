// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "RobotiqTactileSensor.h"

#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <future>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

#ifndef _WIN32
#include <Robotiq/common/serial_testing/pty_peer.hpp>
#endif

namespace {
using namespace std::chrono_literals;

#ifdef _WIN32
const std::string MISSING_PORT = "COM255";
#else
const std::string MISSING_PORT = "/dev/this_should_not_exist";
#endif

const std::vector<uint8_t> GET_VERSION = {0x9A, 0x00, 0xE3, 0x00};

// Beyond the tests' 10 s caps: a query that waits it out fails them.
const unsigned int LONG_QUERY_MS = 30000;

std::vector<uint8_t> autosend(uint8_t period_ms)
{
    return {0x9A, 0x00, 0x58, 0x01, period_ms};
}

// A sample frame: a temperature reading of \p value for finger 0.
std::vector<uint8_t> temperature(uint16_t value)
{
    return {0x9A, 0x00, 0x58, 0x03, 0x60, static_cast<uint8_t>(value >> 8), static_cast<uint8_t>(value & 0xFF)};
}

std::vector<uint8_t> versionReply(const std::string& version)
{
    std::vector<uint8_t> frame = {0x9A, 0x00, 0xE3, static_cast<uint8_t>(version.size())};
    frame.insert(frame.end(), version.begin(), version.end());
    return frame;
}

const std::vector<uint8_t> GET_IMU_RANGE = {0x9A, 0x00, 0xE6, 0x00};

std::vector<uint8_t> setImuRange(uint8_t accel, uint8_t gyro)
{
    return {0x9A, 0x00, 0xE7, 0x02, accel, gyro};
}

// The reply to 0xE6 (or 0xE7): the codes of finger 0, then finger 1.
std::vector<uint8_t> imuRangeReply(std::vector<uint8_t> codes, uint8_t command = 0xE6)
{
    std::vector<uint8_t> frame = {0x9A, 0x00, command, static_cast<uint8_t>(codes.size())};
    frame.insert(frame.end(), codes.begin(), codes.end());
    return frame;
}

const std::vector<uint8_t> MAX_RANGE_APPLIED = imuRangeReply({3, 3, 3, 3}, 0xE7);

// The callback is a plain function pointer: it reports through globals.
std::atomic<int> g_samples(0);
std::atomic<int> g_temperature(0);

void onSample(const Fingers& fingers)
{
    g_temperature = fingers.finger[0].temperature;
    ++g_samples;
}

void throwOnSample(const Fingers&)
{
    throw std::runtime_error("the callback failed");
}

void throwAnythingOnSample(const Fingers&)
{
    throw 42;
}

std::atomic<RobotiqTactileSensor*> g_sensorToRestart(nullptr);

void startOnSample(const Fingers& fingers)
{
    g_sensorToRestart.load()->start();
    onSample(fingers);
}

void stopThenStartOnSample(const Fingers&)
{
    g_sensorToRestart.load()->stop();
    g_sensorToRestart.load()->start();
}

void queryVersionOnSample(const Fingers&)
{
    std::string version;
    (void)g_sensorToRestart.load()->getFirmwareVersion(version);
}

void queryImuRangeOnSample(const Fingers&)
{
    ImuRanges ranges = {};
    (void)g_sensorToRestart.load()->getImuRange(ranges);
}

void findBaselineOnSample(const Fingers&)
{
    Fingers baseline = {};
    (void)g_sensorToRestart.load()->findBaseline(baseline);
}

template <typename Condition>
bool waitFor(Condition condition, std::chrono::milliseconds timeout = 10s)
{
    const auto deadline = std::chrono::steady_clock::now() + timeout;
    while (!condition())
    {
        if (std::chrono::steady_clock::now() > deadline)
            return false;
        std::this_thread::sleep_for(1ms);
    }
    return true;
}

TEST(ImuRange, ScalesFollowTheDatasheet)
{
    EXPECT_EQ(lsbPerG(AccelRange::G2), 16384.0);
    EXPECT_EQ(lsbPerG(AccelRange::G16), 2048.0);
    EXPECT_EQ(lsbPerDps(GyroRange::Dps250), 131.0);
    EXPECT_EQ(lsbPerDps(GyroRange::Dps1000), 32.8);
    EXPECT_EQ(lsbPerDps(GyroRange::Dps2000), 16.4);
    EXPECT_EQ(fullScaleG(AccelRange::G8), 8);
    EXPECT_EQ(fullScaleDps(GyroRange::Dps500), 500);
}

TEST(TactileSensor, OpenFailureReportsTheTransportMessage)
{
    RobotiqTactileSensor sensor(MISSING_PORT.c_str(), onSample);

    EXPECT_FALSE(sensor.isConnected());
    EXPECT_NE(std::string(sensor.getLastError()).find("'" + MISSING_PORT + "'"), std::string::npos)
        << sensor.getLastError();
}

TEST(TactileSensor, RejectsAPeriodItCannotSend)
{
    for (unsigned int period_ms : {0U, 256U})
    {
        RobotiqTactileSensor sensor(MISSING_PORT.c_str(), onSample, period_ms);

        EXPECT_FALSE(sensor.isConnected());
        EXPECT_EQ(std::string(sensor.getLastError()),
                  "Sampling period must be 1 to 255 ms, got " + std::to_string(period_ms));
    }
}

#ifndef _WIN32
using Robotiq::common::serial_testing::PtyPeer;

class TactileSensorOverPty : public ::testing::Test
{
protected:
    void SetUp() override
    {
        if (!m_hub.valid())
            GTEST_SKIP() << "no pseudo-terminal available on this machine";
        g_samples = 0;
        g_temperature = 0;
    }

    // A macOS pty holds what the SDK writes until the hub reads it: a
    // request left unread fails its drain. So the hub reads before the SDK
    // sends.
    std::future<std::vector<uint8_t> > hubReceiveAsync(size_t size)
    {
        return std::async(std::launch::async, [this, size] { return m_hub.receive(size); });
    }

    // What the hub does while the SDK connects: answer the firmware version,
    // then, from 2.4.0 on, the range, with \p rangeReply unless it is empty.
    // Returns what the SDK sent, the start command last.
    std::future<std::vector<std::vector<uint8_t> > > hubConnectAsync(const std::string& version,
                                                                     const std::vector<uint8_t>& rangeReply,
                                                                     bool asksTheRange)
    {
        return std::async(std::launch::async, [this, version, rangeReply, asksTheRange] {
            std::vector<std::vector<uint8_t> > frames;
            frames.push_back(m_hub.receive(GET_VERSION.size()));
            (void)m_hub.send(versionReply(version));
            if (asksTheRange)
            {
                frames.push_back(m_hub.receive(6));
                if (!rangeReply.empty())
                    (void)m_hub.send(rangeReply);
            }
            frames.push_back(m_hub.receive(5));
            return frames;
        });
    }

    void connect(unsigned int period_ms = 1, void (*callback)(const Fingers&) = onSample,
                 const std::string& version = "2.4.0", ImuRange imuRange = IMU_RANGE_MAX)
    {
        const bool asksTheRange = version >= "2.4.0";
        const std::vector<uint8_t> applied = imuRangeReply(
            {static_cast<uint8_t>(imuRange.accel), static_cast<uint8_t>(imuRange.gyro),
             static_cast<uint8_t>(imuRange.accel), static_cast<uint8_t>(imuRange.gyro)}, 0xE7);
        auto frames = hubConnectAsync(version, applied, asksTheRange);
        m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), callback, period_ms, imuRange));
        ASSERT_TRUE(m_sdk->isConnected()) << m_sdk->getLastError();
        ASSERT_STREQ(m_sdk->getLastError(), "");
        ASSERT_EQ(frames.get().back(), autosend(static_cast<uint8_t>(period_ms)));
    }

    PtyPeer m_hub;
    std::unique_ptr<RobotiqTactileSensor> m_sdk;
};

TEST_F(TactileSensorOverPty, StartsAndStopsStreaming)
{
    connect(5);

    // The hub reads while the SDK shuts down: a macOS pty holds written
    // bytes until then, and drops them when the port closes.
    std::future<std::vector<uint8_t> > stopFrame = std::async(std::launch::async, [this] {
        return m_hub.receive(5);
    });
    m_sdk.reset();

    EXPECT_EQ(stopFrame.get(), autosend(0));
}

TEST_F(TactileSensorOverPty, AcceptsTheLongestPeriodTheStartCommandCarries)
{
    connect(255);
}

TEST_F(TactileSensorOverPty, DeliversSamples)
{
    connect();

    ASSERT_TRUE(m_hub.send(temperature(0x0123)));

    EXPECT_TRUE(waitFor([] { return g_samples > 0; }));
    EXPECT_EQ(g_temperature, 0x0123);
}

TEST_F(TactileSensorOverPty, AnExceptionFromTheCallbackEndsCollectionAndStopsTheSensor)
{
    connect(1, throwOnSample);
    std::future<std::vector<uint8_t> > stopFrame = hubReceiveAsync(5);

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_EQ(stopFrame.get(), autosend(0));
    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: the callback failed");
}

TEST_F(TactileSensorOverPty, ANonStandardExceptionFromTheCallbackEndsCollectionAndStopsTheSensor)
{
    connect(1, throwAnythingOnSample);
    std::future<std::vector<uint8_t> > stopFrame = hubReceiveAsync(5);

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_EQ(stopFrame.get(), autosend(0));
    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: unknown exception");
}

TEST_F(TactileSensorOverPty, StartFromTheCallbackWhileCollectingDoesNothing)
{
    connect(1, startOnSample);
    g_sensorToRestart = m_sdk.get();

    ASSERT_TRUE(m_hub.send(temperature(1)));
    ASSERT_TRUE(m_hub.send(temperature(2)));

    // The second sample proves collection outlived the first start().
    EXPECT_TRUE(waitFor([] { return g_samples == 2; }));
    EXPECT_TRUE(m_sdk->isConnected()) << m_sdk->getLastError();
}

TEST_F(TactileSensorOverPty, StartFromTheCallbackAfterStopEndsCollection)
{
    connect(1, stopThenStartOnSample);
    g_sensorToRestart = m_sdk.get();

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: start() called from the data callback after stop()");
}

TEST_F(TactileSensorOverPty, AFirmwareVersionQueryFromTheCallbackEndsCollection)
{
    connect(1, queryVersionOnSample);
    g_sensorToRestart = m_sdk.get();

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: getFirmwareVersion() called from the data callback");
}

TEST_F(TactileSensorOverPty, FindBaselineFromTheCallbackEndsCollection)
{
    connect(1, findBaselineOnSample);
    g_sensorToRestart = m_sdk.get();

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: findBaseline() called from the data callback");
}

TEST_F(TactileSensorOverPty, ReadsTheFirmwareVersion)
{
    connect();

    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    std::future<bool> answered = std::async(std::launch::async, [&] {
        return m_sdk->getFirmwareVersion(version);
    });
    ASSERT_EQ(request.get(), GET_VERSION);
    ASSERT_TRUE(m_hub.send(versionReply("2.3.1")));

    EXPECT_TRUE(answered.get()) << m_sdk->getLastError();
    EXPECT_EQ(version, "2.3.1");
}

TEST_F(TactileSensorOverPty, SelectsTheWidestImuRangeBeforeStreaming)
{
    auto frames = hubConnectAsync("2.4.0", MAX_RANGE_APPLIED, true);

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));

    ASSERT_TRUE(m_sdk->isConnected()) << m_sdk->getLastError();
    EXPECT_STREQ(m_sdk->getLastError(), "");
    EXPECT_EQ(frames.get(), (std::vector<std::vector<uint8_t> >{GET_VERSION, setImuRange(3, 3), autosend(1)}));
}

TEST_F(TactileSensorOverPty, SelectsTheImuRangeAskedFor)
{
    auto frames = hubConnectAsync("2.4.0", imuRangeReply({2, 1, 2, 1}, 0xE7), true);

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample, 1, {AccelRange::G8, GyroRange::Dps500}));

    EXPECT_STREQ(m_sdk->getLastError(), "");
    EXPECT_EQ(frames.get()[1], setImuRange(2, 1));
}

TEST_F(TactileSensorOverPty, AHubThatDoesNotGiveItsVersionStillGetsTheImuRange)
{
    auto frames = std::async(std::launch::async, [this] {
        std::vector<std::vector<uint8_t> > received;
        received.push_back(m_hub.receive(GET_VERSION.size()));
        received.push_back(m_hub.receive(6));
        (void)m_hub.send(MAX_RANGE_APPLIED);
        received.push_back(m_hub.receive(5));
        return received;
    });

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));

    ASSERT_TRUE(m_sdk->isConnected()) << m_sdk->getLastError();
    EXPECT_STREQ(m_sdk->getLastError(), "");
    EXPECT_EQ(frames.get(), (std::vector<std::vector<uint8_t> >{GET_VERSION, setImuRange(3, 3), autosend(1)}));
}

TEST_F(TactileSensorOverPty, AHubThatDoesNotConfirmTheImuRangeStillConnects)
{
    auto frames = hubConnectAsync("2.4.0", {}, true);

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));

    EXPECT_TRUE(m_sdk->isConnected());
    EXPECT_STREQ(m_sdk->getLastError(), "The hub did not confirm the IMU range: read it with getImuRange()");
    EXPECT_EQ(frames.get().back(), autosend(1));
}

TEST_F(TactileSensorOverPty, AFingerThatKeepsItsRangeAtConnectionIsReported)
{
    auto frames = hubConnectAsync("2.4.0", imuRangeReply({3, 3, 0, 0}, 0xE7), true);

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));

    EXPECT_TRUE(m_sdk->isConnected());
    EXPECT_STREQ(m_sdk->getLastError(),
                 "The hub did not select the IMU range: finger 1 kept +/-2 g / +/-250 dps instead of +/-16 g / +/-2000 dps");
    frames.get();
}

TEST_F(TactileSensorOverPty, LeavesAHubBefore2_4_0AtItsOnlyImuRange)
{
    auto frames = hubConnectAsync("2.2.0", {}, false);

    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));
    ASSERT_TRUE(m_sdk->isConnected()) << m_sdk->getLastError();
    EXPECT_EQ(frames.get(), (std::vector<std::vector<uint8_t> >{GET_VERSION, autosend(1)}));

    ImuRanges ranges = {};
    ASSERT_TRUE(m_sdk->getImuRange(ranges, 20)) << m_sdk->getLastError();
    for (int f = 0; f < FINGER_COUNT; ++f)
    {
        EXPECT_TRUE(ranges.known[f]);
        EXPECT_EQ(ranges.finger[f], IMU_RANGE_DEFAULT);
    }
}

TEST_F(TactileSensorOverPty, SelectingAnImuRangeNeedsFirmware2_4_0)
{
    connect(1, onSample, "2.2.0");

    EXPECT_FALSE(m_sdk->setImuRange(IMU_RANGE_MAX, 20));
    EXPECT_STREQ(m_sdk->getLastError(), "Cannot select the IMU range: the hub's firmware is older than 2.4.0");
}

TEST_F(TactileSensorOverPty, ReadsTheImuRangeOfEachFinger)
{
    connect();

    ImuRanges ranges = {};
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_IMU_RANGE.size());
    std::future<bool> answered = std::async(std::launch::async, [&] { return m_sdk->getImuRange(ranges); });
    ASSERT_EQ(request.get(), GET_IMU_RANGE);
    ASSERT_TRUE(m_hub.send(temperature(1)));
    ASSERT_TRUE(m_hub.send(imuRangeReply({3, 3, 0xFF, 0xFF})));

    ASSERT_TRUE(answered.get()) << m_sdk->getLastError();
    EXPECT_TRUE(ranges.known[0]);
    EXPECT_EQ(ranges.finger[0], IMU_RANGE_MAX);
    EXPECT_FALSE(ranges.known[1]);
}

TEST_F(TactileSensorOverPty, SelectsAnImuRangeWhileStreaming)
{
    connect();

    std::future<std::vector<uint8_t> > request = hubReceiveAsync(6);
    std::future<bool> answered = std::async(std::launch::async, [&] { return m_sdk->setImuRange(IMU_RANGE_DEFAULT); });
    ASSERT_EQ(request.get(), setImuRange(0, 0));
    ASSERT_TRUE(m_hub.send(imuRangeReply({0, 0, 0xFF, 0xFF}, 0xE7)));

    EXPECT_TRUE(answered.get()) << m_sdk->getLastError();
    ASSERT_TRUE(m_hub.send(temperature(7)));
    EXPECT_TRUE(waitFor([] { return g_temperature == 7; }));
}

TEST_F(TactileSensorOverPty, AFingerThatKeepsItsRangeFailsTheSelection)
{
    connect();

    std::future<std::vector<uint8_t> > request = hubReceiveAsync(6);
    std::future<bool> answered = std::async(std::launch::async, [&] { return m_sdk->setImuRange(IMU_RANGE_DEFAULT); });
    ASSERT_EQ(request.get(), setImuRange(0, 0));
    ASSERT_TRUE(m_hub.send(imuRangeReply({0, 0, 3, 3}, 0xE7)));

    EXPECT_FALSE(answered.get());
    EXPECT_STREQ(m_sdk->getLastError(),
                 "The hub did not select the IMU range: finger 1 kept +/-16 g / +/-2000 dps instead of +/-2 g / +/-250 dps");
}

TEST_F(TactileSensorOverPty, AnImuRangeQueryTimesOutWithoutAReply)
{
    connect();
    ImuRanges ranges = {};
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_IMU_RANGE.size());

    EXPECT_FALSE(m_sdk->getImuRange(ranges, 20));
    EXPECT_STREQ(m_sdk->getLastError(), "Timeout waiting for the IMU range reply");
    EXPECT_EQ(request.get(), GET_IMU_RANGE);
}

TEST_F(TactileSensorOverPty, StopEndsAWaitingImuRangeQuery)
{
    connect();

    ImuRanges ranges = {};
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_IMU_RANGE.size());
    std::future<bool> answered = std::async(std::launch::async, [&] {
        return m_sdk->getImuRange(ranges, LONG_QUERY_MS);
    });
    ASSERT_EQ(request.get(), GET_IMU_RANGE);
    std::future<std::vector<uint8_t> > stopFrame = hubReceiveAsync(5);
    m_sdk->stop();

    ASSERT_EQ(answered.wait_for(10s), std::future_status::ready);
    EXPECT_FALSE(answered.get());
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped before the IMU range reply");
    EXPECT_EQ(stopFrame.get(), autosend(0));
}

TEST_F(TactileSensorOverPty, AnImuRangeQueryFromTheCallbackEndsCollection)
{
    connect(1, queryImuRangeOnSample);
    g_sensorToRestart = m_sdk.get();

    ASSERT_TRUE(m_hub.send(temperature(1)));

    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped: getImuRange() called from the data callback");
}

#ifdef __APPLE__
// Only a macOS pty holds a command until the hub reads it.
TEST_F(TactileSensorOverPty, ACommandTheSensorDoesNotTakeFailsTheConnection)
{
    m_sdk.reset(new RobotiqTactileSensor(m_hub.slavePath().c_str(), onSample));

    EXPECT_FALSE(m_sdk->isConnected());
    EXPECT_NE(std::string(m_sdk->getLastError()).find("the sensor did not take command 0xE3"), std::string::npos)
        << m_sdk->getLastError();
}
#endif

TEST_F(TactileSensorOverPty, LosingTheSensorDisconnectsAndReportsWhy)
{
    connect();

    // So the loss has a rate to zero.
    std::atomic<bool> streaming(true);
    std::thread sensorSide([&] {
        while (streaming && m_hub.send(temperature(1)))
            std::this_thread::sleep_for(1ms);
    });
    const bool rated = waitFor([this] { return m_sdk->getDataRate() > 0; });
    streaming = false;
    sensorSide.join();
    ASSERT_TRUE(rated);

    m_hub.hangUp();

    EXPECT_TRUE(waitFor([this] { return !m_sdk->isConnected(); }));
    EXPECT_EQ(m_sdk->getDataRate(), 0U);
    EXPECT_EQ(std::string(m_sdk->getLastError()).rfind("Connection lost: ", 0), 0U)
        << m_sdk->getLastError();
}

TEST_F(TactileSensorOverPty, AFirmwareVersionQueryEndsWhenTheSensorIsLost)
{
    connect();

    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    std::future<bool> answered = std::async(std::launch::async, [&] {
        return m_sdk->getFirmwareVersion(version, LONG_QUERY_MS);
    });
    ASSERT_EQ(request.get(), GET_VERSION);
    m_hub.hangUp();

    ASSERT_EQ(answered.wait_for(10s), std::future_status::ready);
    EXPECT_FALSE(answered.get());
    EXPECT_FALSE(m_sdk->isConnected());
    EXPECT_EQ(std::string(m_sdk->getLastError()).rfind("Connection lost: ", 0), 0U)
        << m_sdk->getLastError();
}

TEST_F(TactileSensorOverPty, AFirmwareVersionQueryNeedsCollectionRunning)
{
    connect();
    m_sdk->stop();

    std::string version;
    EXPECT_FALSE(m_sdk->getFirmwareVersion(version));
    EXPECT_STREQ(m_sdk->getLastError(), "Cannot query firmware version: data collection is stopped");
}

TEST_F(TactileSensorOverPty, FindBaselineNeedsCollectionRunning)
{
    connect();
    m_sdk->stop();

    Fingers baseline = {};
    EXPECT_FALSE(m_sdk->findBaseline(baseline));
    EXPECT_STREQ(m_sdk->getLastError(), "Cannot calculate baseline: data collection is stopped");
}

TEST_F(TactileSensorOverPty, AFirmwareVersionQueryTimesOutWithoutAReply)
{
    connect();

    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    EXPECT_FALSE(m_sdk->getFirmwareVersion(version, 20));
    EXPECT_STREQ(m_sdk->getLastError(), "Timeout waiting for firmware version reply");
    EXPECT_EQ(request.get(), GET_VERSION);
}

TEST_F(TactileSensorOverPty, AReplyLeftFromATimedOutQueryIsDroppedBeforeTheNextQuery)
{
    connect();
    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    ASSERT_FALSE(m_sdk->getFirmwareVersion(version, 20));
    ASSERT_EQ(request.get(), GET_VERSION);

    // The reply to the query that timed out, then a sample: once the sample
    // is in, the read thread has handled the reply too.
    ASSERT_TRUE(m_hub.send(versionReply("1.0.0")));
    ASSERT_TRUE(m_hub.send(temperature(1)));
    ASSERT_TRUE(waitFor([] { return g_samples > 0; }));

    request = hubReceiveAsync(GET_VERSION.size());
    EXPECT_FALSE(m_sdk->getFirmwareVersion(version, 20));
    EXPECT_STREQ(m_sdk->getLastError(), "Timeout waiting for firmware version reply");
    EXPECT_EQ(request.get(), GET_VERSION);
}

TEST_F(TactileSensorOverPty, StopEndsAWaitingFirmwareVersionQuery)
{
    connect();

    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    std::future<bool> answered = std::async(std::launch::async, [&] {
        return m_sdk->getFirmwareVersion(version, LONG_QUERY_MS);
    });
    ASSERT_EQ(request.get(), GET_VERSION);
    std::future<std::vector<uint8_t> > stopFrame = hubReceiveAsync(5);
    m_sdk->stop();

    ASSERT_EQ(answered.wait_for(10s), std::future_status::ready);
    EXPECT_FALSE(answered.get());
    EXPECT_STREQ(m_sdk->getLastError(), "Data collection stopped before the firmware version reply");
    EXPECT_EQ(stopFrame.get(), autosend(0));
}

TEST_F(TactileSensorOverPty, RestartsAfterStop)
{
    connect(5);
    std::future<std::vector<uint8_t> > stopFrame = hubReceiveAsync(5);
    m_sdk->stop();
    ASSERT_EQ(stopFrame.get(), autosend(0));

    std::future<std::vector<uint8_t> > startFrame = hubReceiveAsync(5);
    m_sdk->start();

    ASSERT_EQ(startFrame.get(), autosend(5));
    ASSERT_TRUE(m_hub.send(temperature(0x0042)));
    EXPECT_TRUE(waitFor([] { return g_samples > 0; }));
    EXPECT_EQ(g_temperature, 0x0042);

    std::string version;
    std::future<std::vector<uint8_t> > request = hubReceiveAsync(GET_VERSION.size());
    std::future<bool> answered = std::async(std::launch::async, [&] {
        return m_sdk->getFirmwareVersion(version);
    });
    ASSERT_EQ(request.get(), GET_VERSION);
    ASSERT_TRUE(m_hub.send(versionReply("2.3.1")));
    EXPECT_TRUE(answered.get()) << m_sdk->getLastError();
    EXPECT_EQ(version, "2.3.1");
}

TEST_F(TactileSensorOverPty, ReassemblesAFrameSplitAcrossReads)
{
    connect();
    const std::vector<uint8_t> frame = temperature(0x0123);

    for (int round = 1; round <= 16; ++round)
    {
        ASSERT_TRUE(m_hub.send(std::vector<uint8_t>(frame.begin(), frame.begin() + 3)));
        // Lets the read thread take the first half alone, as it mostly
        // does. The test passes either way: the pause only sets how many
        // rounds split.
        std::this_thread::sleep_for(5ms);
        ASSERT_TRUE(m_hub.send(std::vector<uint8_t>(frame.begin() + 3, frame.end())));
        ASSERT_TRUE(waitFor([round] { return g_samples == round; }));
    }
    EXPECT_EQ(g_temperature, 0x0123);
}

TEST_F(TactileSensorOverPty, SkipsBytesBeforeAStartByte)
{
    connect();
    std::vector<uint8_t> bytes = {0x01, 0x02, 0x03};
    const std::vector<uint8_t> frame = temperature(0x0123);
    bytes.insert(bytes.end(), frame.begin(), frame.end());

    ASSERT_TRUE(m_hub.send(bytes));

    EXPECT_TRUE(waitFor([] { return g_samples > 0; }));
    EXPECT_EQ(g_temperature, 0x0123);
    EXPECT_EQ(g_samples, 1);
}

TEST_F(TactileSensorOverPty, AReplyThatIsNotASampleSkipsTheCallback)
{
    connect();
    // A sample's payload under the bootloader command.
    std::vector<uint8_t> bytes = {0x9A, 0x00, 0xE2, 0x03, 0x60, 0x00, 0x07};
    const std::vector<uint8_t> frame = temperature(0x0123);
    bytes.insert(bytes.end(), frame.begin(), frame.end());

    ASSERT_TRUE(m_hub.send(bytes));

    // Frames are parsed in order: once the sample is in, so is the reply.
    EXPECT_TRUE(waitFor([] { return g_temperature == 0x0123; }));
    EXPECT_EQ(g_samples, 1);
}

TEST_F(TactileSensorOverPty, HandlesABurstLargerThanItsReadBuffer)
{
    connect();

    // 300 frames of 7 bytes: twice the 1024-byte receive buffer.
    std::vector<uint8_t> burst;
    for (int i = 0; i < 300; ++i)
    {
        const std::vector<uint8_t> frame = temperature(static_cast<uint16_t>(i));
        burst.insert(burst.end(), frame.begin(), frame.end());
    }
    ASSERT_TRUE(m_hub.send(burst));

    EXPECT_TRUE(waitFor([] { return g_samples == 300; })) << g_samples;
    EXPECT_EQ(g_temperature, 299);
}
#endif
} // namespace
