// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include "fake/gripper_serial.hpp"
#include <atomic>
#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include <Robotiq/gripper.hpp>
#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/gripper/platform.hpp>

#include "fake_gripper_fixture.hpp"

namespace Robotiq::test {

inline constexpr std::chrono::milliseconds kFastPeriod{1};
//! Slow enough that the next cycle is always still ahead when a wait
//! starts, so what a sync test observes is a real wait.
inline constexpr std::chrono::milliseconds kSyncPeriod{20};
//! Long enough for any event a test waits on to happen, on a loaded machine
//! too.
inline constexpr std::chrono::seconds kWait{2};

//! A Gripper exchanging with \p fakeServer. Returned as a prvalue: Gripper is
//! neither copyable nor movable, and C++17's guaranteed elision is what lets
//! a factory hand one back by value anyway.
Gripper makeGripper(InstrumentedFakeGripperServer& fakeServer,
                    std::chrono::milliseconds period,
                    std::shared_ptr<Platform> platform = makeDefaultPlatform());

//! GripperSerial whose writes fail while failing is set — a link
//! that starts healthy, drops out, and comes back. Failing on write
//! keeps the fake's reply streams free of stale responses.
class WriteFailingSerial : public fake::GripperSerial
{
public:
   using fake::GripperSerial::GripperSerial;

   void write(const std::vector<uint8_t>& data) override;

   std::atomic<bool> failing{false};
};

//! A gripper whose link has already failed for good: no exchange will ever
//! complete again, so nothing but the stop can end a wait on it.
//! \param beforeLinkFails Called with the live gripper before its link is cut, to bring it to the state the test needs.
std::unique_ptr<Gripper> makeStalledGripper(InstrumentedFakeGripperServer& fakeServer,
                                            const std::function<void(Gripper&)>& beforeLinkFails = {});

//! Sets \p fault on the fake and waits until an exchange shows it.
void latchFaultAndWait(InstrumentedFakeGripperServer& fakeServer, Gripper& gripper, GripperFault fault);

} // namespace Robotiq::test
