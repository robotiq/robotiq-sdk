// Copyright (c) 2023 PickNik, Inc.
// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include <chrono>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace Robotiq {

//! \ingroup transport
//! \brief Byte-level transport to the gripper hardware — the transport
//! extension point.
//!
//! The driver talks to the hardware through an implementation of this
//! interface: the built-in OS serial transport on a desktop, an
//! application's own (a TCP-serial bridge, an MCU UART/DMA transport),
//! or a scripted connection in tests. Link parameters (port, baud rate,
//! timeout, ...) are fixed at construction of the implementation — see
//! SerialConfig — so a connection cannot be silently reconfigured while
//! open.
//!
//! \warning On an RTOS, readInto() MUST yield the CPU while awaiting bytes
//! (e.g. interrupt/DMA completion signalled through a semaphore): it
//! runs on the exchange thread, and a busy-wait there starves
//! lower-priority tasks — see the caveats in
//! ports/threadx/threadx_platform.hpp.
//!
//! \see makeFakeGripper() for testing without hardware; ports/threadx/ for a
//! reference MCU transport.
class Serial
{
public:
   virtual ~Serial() = default;

   //! \brief Open the configured link.
   //! \throw SerialIOException when the port cannot be opened/configured.
   virtual void open() = 0;

   //! \return true if the link is currently open.
   [[nodiscard]] virtual bool isOpen() const = 0;

   //! Close the link. Safe to call when already closed.
   virtual void close() = 0;

   //! \brief Read up to \p size bytes from the serial port into the
   //!        caller's buffer.
   //!
   //! The exchange loop reads through this member, several times per
   //! exchange: an implementation must not allocate here.
   //! \param buffer Where the bytes go; at least \p size bytes long.
   //! \param size Maximum number of bytes to read.
   //! \param timeout How long to wait for bytes to arrive. A zero timeout
   //!        returns only what is instantly available (used to drain
   //!        stale bytes before a request).
   //! \return The number of bytes received — possibly fewer than \p size,
   //!         or zero when nothing arrived in time.
   //! \throw SerialIOException on wire-level failure.
   [[nodiscard]] virtual size_t readInto(uint8_t* buffer, size_t size, std::chrono::milliseconds timeout) = 0;

   //! \brief Write \p size bytes to the serial port from the caller's
   //!        buffer.
   //!
   //! The exchange loop writes through this member, once per exchange: an
   //! implementation must not allocate here.
   //! \throw SerialIOException on timeout or wire-level failure.
   virtual void writeFrom(const uint8_t* data, size_t size) = 0;

   //! \brief Read up to \p size bytes into a new vector: readInto() for a
   //!        caller outside the exchange loop, at the cost of an allocation.
   //!
   //! Not virtual: the driver never calls it, so an implementation that
   //! still overrides it must fail to compile rather than be ignored.
   //! \return The bytes received — possibly fewer than \p size, or empty
   //!         when nothing arrived in time.
   //! \throw SerialIOException on wire-level failure.
   [[nodiscard]] std::vector<uint8_t> read(size_t size, std::chrono::milliseconds timeout);

   //! \brief Write a vector of bytes: writeFrom() for a caller that holds
   //!        one. Not virtual, as read().
   //! \throw SerialIOException on timeout or wire-level failure.
   void write(const std::vector<uint8_t>& data);

   //! \return The per-transaction read/write timeout of this connection.
   [[nodiscard]] virtual std::chrono::milliseconds getTimeout() const = 0;
};
} // namespace Robotiq
