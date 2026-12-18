// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <Robotiq/gripper/serial.hpp>

namespace Robotiq {

std::vector<uint8_t> Serial::read(size_t size, std::chrono::milliseconds timeout)
{
   std::vector<uint8_t> data(size);
   data.resize(readInto(data.data(), size, timeout));
   return data;
}

void Serial::write(const std::vector<uint8_t>& data)
{
   writeFrom(data.data(), data.size());
}

} // namespace Robotiq
