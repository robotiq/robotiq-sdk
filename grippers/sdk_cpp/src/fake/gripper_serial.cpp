// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "fake/gripper_serial.hpp"

#include <algorithm>

#include "fake/gripper_server.hpp"

namespace Robotiq::fake {

GripperSerial::GripperSerial(GripperServer& gripperServer)
   : _gripperServer(gripperServer)
{
}

void GripperSerial::open()
{
   _open = true;
}

bool GripperSerial::isOpen() const
{
   return _open;
}

void GripperSerial::close()
{
   _open = false;
}

size_t GripperSerial::readInto(uint8_t* buffer, size_t size, std::chrono::milliseconds timeout)
{
   if(timeout.count() == 0)
   {
      return 0; // drains see no stale bytes; replies only exist after a request
   }
   const std::vector<uint8_t> reply = _gripperServer.drain(size);
   std::copy(reply.begin(), reply.end(), buffer);
   return reply.size();
}

void GripperSerial::writeFrom(const uint8_t* data, size_t size)
{
   _gripperServer.deliver(std::vector<uint8_t>(data, data + size));
}

std::chrono::milliseconds GripperSerial::getTimeout() const
{
   return std::chrono::milliseconds{100};
}
} // namespace Robotiq::fake
