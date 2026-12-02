// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "gripper_test_helpers.hpp"

#include <gtest/gtest.h>

#include <utility>

#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/logger.hpp>
#include <Robotiq/gripper/serial_io_exception.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/wait.hpp>

#include "test_utils.hpp"

namespace Robotiq::test {

Gripper makeGripper(InstrumentedFakeGripperServer& fakeServer,
                    std::chrono::milliseconds period,
                    std::shared_ptr<Platform> platform)
{
   return Gripper(std::make_unique<fake::GripperSerial>(fakeServer.server),
                  kSlaveAddress,
                  period,
                  std::move(platform),
                  std::make_shared<NullLogger>());
}

void WriteFailingSerial::write(const std::vector<uint8_t>& data)
{
   if(failing.load())
   {
      throw SerialIOException("injected wire failure");
   }
   GripperSerial::write(data);
}

std::unique_ptr<Gripper> makeStalledGripper(InstrumentedFakeGripperServer& fakeServer,
                                            const std::function<void(Gripper&)>& beforeLinkFails)
{
   auto serial = std::make_unique<WriteFailingSerial>(fakeServer.server);
   WriteFailingSerial& link = *serial;
   auto gripper = std::make_unique<Gripper>(std::move(serial),
                                            kSlaveAddress,
                                            kFastPeriod,
                                            makeDefaultPlatform(),
                                            std::make_shared<NullLogger>());
   if(beforeLinkFails)
   {
      beforeLinkFails(*gripper);
   }
   link.failing.store(true);
   EXPECT_TRUE(pollFor([&] { return gripper->connectionState() == ConnectionState::Faulted; }, kWait));
   return gripper;
}

void latchFaultAndWait(InstrumentedFakeGripperServer& fakeServer, Gripper& gripper, GripperFault fault)
{
   fakeServer.model.setFault(fault);
   ASSERT_TRUE(waitFor(
      gripper,
      [fault](const StampedExchange& exchange) { return exchange.status.faultStatus.gripperFault() == fault; },
      kWait));
}

} // namespace Robotiq::test
