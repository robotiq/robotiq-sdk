// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

//! \brief The OS serial port the Robotiq SDKs share, internal to them.
//! Failures throw SerialError. Not thread-safe.

#pragma once

#include <Robotiq/common/abi.hpp>

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <string>

namespace Robotiq::common {
inline namespace ROBOTIQ_COMMON_ABI {
class SerialPort
{
public:
   SerialPort() = default;
   ~SerialPort();

   SerialPort(const SerialPort&) = delete;
   SerialPort& operator=(const SerialPort&) = delete;

   // Open \p port at \p baudrate, 8N1, no flow control, raw. An open port
   // is closed first; a failed open leaves it closed.
   void open(const std::string& port, uint32_t baudrate);

   // Release the handle. Safe to call when already closed.
   void close();

   // Bytes actually read — fewer than size when the deadline passed first. A
   // zero timeout takes only what is buffered.
   [[nodiscard]] size_t read(uint8_t* data, size_t size, std::chrono::milliseconds timeout);

   // Waits up to \p timeout for the first byte, then returns what is
   // buffered, up to \p size; 0 when nothing arrived.
   [[nodiscard]] size_t readSome(uint8_t* data, size_t size, std::chrono::milliseconds timeout);

   // Bytes actually written; a short count means the write timed out. A
   // zero timeout never times out.
   [[nodiscard]] size_t write(const uint8_t* data, size_t size, std::chrono::milliseconds timeout);

   // Block until the bytes written have left; false when the timeout passed
   // first. It bounds the driver's output queue, not the final tcdrain().
   // On Windows it only checks the port is open, without waiting for the
   // wire: write() already waited, within its timeout, for the driver to
   // take the bytes, and FlushFileBuffers() would wait for a stalled device
   // without bound. A zero timeout never times out.
   [[nodiscard]] bool drain(std::chrono::milliseconds timeout);

private:
   // Full waits for the whole count, Some for the first chunk.
   enum class ReadMode
   {
      Full,
      Some,
   };

   [[nodiscard]] size_t read(uint8_t* data, size_t size, std::chrono::milliseconds timeout, ReadMode mode);

#ifdef _WIN32
   // The COMMTIMEOUTS the handle currently carries, so a steady exchange
   // does not re-enter the driver on every read; -1 until open() applies
   // the first set. All fields live in one struct, hence one cache.
   void setTimeouts(ReadMode mode, int64_t readMs, int64_t writeMs);

   void* _handle = nullptr; // HANDLE, kept untyped to spare callers <windows.h>
   ReadMode _readMode = ReadMode::Full;
   int64_t _readTimeoutMs = -1;
   int64_t _writeTimeoutMs = -1;
#else
   int _fd = -1;
   uint32_t _baudrate = 0;
#endif
};
} // namespace ROBOTIQ_COMMON_ABI
} // namespace Robotiq::common
