// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "gripper_test_helpers.hpp"

#include <gtest/gtest.h>

#include <utility>

#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/logger.hpp>
#include <Robotiq/gripper/serial_io_exception.hpp>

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

void WriteFailingSerial::writeFrom(const uint8_t* data, size_t size)
{
   if(failing.load())
   {
      throw SerialIOException("injected wire failure");
   }
   GripperSerial::writeFrom(data, size);
}

std::unique_ptr<Gripper> makeStalledGripper(InstrumentedFakeGripperServer& fakeServer)
{
   auto serial = std::make_unique<WriteFailingSerial>(fakeServer.server);
   WriteFailingSerial& link = *serial;
   auto gripper = std::make_unique<Gripper>(std::move(serial),
                                            kSlaveAddress,
                                            kFastPeriod,
                                            makeDefaultPlatform(),
                                            std::make_shared<NullLogger>());
   link.failing.store(true);
   EXPECT_TRUE(pollFor([&] { return gripper->connectionState() == ConnectionState::Faulted; }, kWait));
   return gripper;
}

} // namespace Robotiq::test
