// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

// Its own executable: it replaces the global operator new to count allocations.

#include <gtest/gtest.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdlib>
#include <memory>
#include <new>
#include <vector>

#include <Robotiq/gripper/command.hpp>
#include <Robotiq/gripper/logger.hpp>
#include <Robotiq/gripper/modbus_client.hpp>
#include <Robotiq/gripper/serial.hpp>
#include <Robotiq/gripper/status.hpp>

#include "test_utils.hpp"

namespace {
std::atomic<std::size_t> g_allocations{0};
} // namespace

void* operator new(std::size_t size)
{
   ++g_allocations;
   if(void* memory = std::malloc(std::max<std::size_t>(size, 1)))
   {
      return memory;
   }
   throw std::bad_alloc();
}

void operator delete(void* memory) noexcept
{
   std::free(memory);
}

void operator delete(void* memory, std::size_t) noexcept
{
   std::free(memory);
}

namespace Robotiq::test {

namespace {
//! A transport that allocates nothing itself, so that every allocation
//! counted during an exchange is the driver's.
class PreloadedSerial : public Serial
{
public:
   void open() override { _open = true; }
   [[nodiscard]] bool isOpen() const override { return _open; }
   void close() override { _open = false; }

   [[nodiscard]] size_t readInto(uint8_t* buffer, size_t size, std::chrono::milliseconds timeout) override
   {
      if(timeout.count() == 0)
      {
         return 0;
      }
      const size_t count = std::min(size, _replyLength - _replyPosition);
      std::copy_n(_reply.begin() + static_cast<std::ptrdiff_t>(_replyPosition), count, buffer);
      _replyPosition += count;
      return count;
   }

   void writeFrom(const uint8_t*, size_t) override {}

   [[nodiscard]] std::chrono::milliseconds getTimeout() const override { return std::chrono::milliseconds{100}; }

   void preload(const std::vector<uint8_t>& reply)
   {
      _replyLength = std::min(reply.size(), _reply.size());
      std::copy_n(reply.begin(), _replyLength, _reply.begin());
      _replyPosition = 0;
   }

private:
   bool _open = false;
   std::array<uint8_t, 32> _reply{};
   size_t _replyLength = 0;
   size_t _replyPosition = 0;
};
} // namespace

TEST(TestExchangeAllocations, a_successful_exchange_allocates_nothing)
{
   auto serial = std::make_unique<PreloadedSerial>();
   PreloadedSerial* transport = serial.get();
   GripperModbusClient client(std::move(serial), kSlaveAddress, std::make_shared<NullLogger>());
   const GripperCommand command = GripperCommand::defaults();
   // Response: slave, FC 0x17, byte count 6, three registers, CRC.
   transport->preload(withCrc({kSlaveAddress, 0x17, 0x06, 0x31, 0x00, 0x00, 0x00, 0x03, 0x00}));

   const std::size_t before = g_allocations.load();
   const GripperStatus status = client.exchange(command);
   const std::size_t allocated = g_allocations.load() - before;

   EXPECT_EQ(allocated, 0u);
   EXPECT_EQ(status.position, 0x03);
}

// Shows that the count above can fail: the vector form is the one that costs.
TEST(TestExchangeAllocations, the_vector_read_allocates)
{
   PreloadedSerial transport;
   transport.preload({0x01, 0x02});

   const std::size_t before = g_allocations.load();
   const std::vector<uint8_t> bytes = transport.read(2, std::chrono::milliseconds{1});
   const std::size_t allocated = g_allocations.load() - before;

   EXPECT_GT(allocated, 0u);
   EXPECT_EQ(bytes.size(), 2u);
}

} // namespace Robotiq::test
