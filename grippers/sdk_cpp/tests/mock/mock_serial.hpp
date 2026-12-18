// Copyright (c) 2023 PickNik, Inc.
// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include <gmock/gmock.h>

#include <algorithm>
#include <chrono>
#include <vector>

#include <Robotiq/gripper/serial.hpp>

namespace Robotiq::test {
class MockSerial : public Robotiq::Serial
{
public:
   MOCK_METHOD(void, open, (), (override));
   MOCK_METHOD(bool, isOpen, (), (override, const));
   MOCK_METHOD(void, close, (), (override));
   // Not Serial's members: they stand for its transfers, as vectors a test can set expectations on.
   MOCK_METHOD(std::vector<uint8_t>, read, (size_t size, std::chrono::milliseconds timeout), ());
   MOCK_METHOD(void, write, (const std::vector<uint8_t>& buffer), ());
   MOCK_METHOD(std::chrono::milliseconds, getTimeout, (), (override, const));

   [[nodiscard]] size_t readInto(uint8_t* buffer, size_t size, std::chrono::milliseconds timeout) override
   {
      const std::vector<uint8_t> data = read(size, timeout);
      const size_t count = std::min(data.size(), size);
      std::copy_n(data.begin(), count, buffer);
      return count;
   }

   void writeFrom(const uint8_t* data, size_t size) override { write(std::vector<uint8_t>(data, data + size)); }
};
} // namespace Robotiq::test
