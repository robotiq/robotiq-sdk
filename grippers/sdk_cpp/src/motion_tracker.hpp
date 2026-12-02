// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include <chrono>
#include <optional>

#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/command.hpp>
#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/status.hpp>

namespace Robotiq::detail {

//! How long after the gripper echoes a request a status that is not Moving
//! is still taken for a leftover of the previous motion.
//!
//! Measured on a 2F-85 over RS-485 on 2026-12-02: across 18 free-air moves
//! at speed 0, 128 and 255, the first status echoing the request already
//! reported Moving every time, about 19 ms (one exchange) after the send.
//! The window is a margin for other firmware and slower links, not a bound
//! taken from that measurement.
inline constexpr std::chrono::milliseconds kMotionStartWindow{200};

//! What stands between a gripper and a motion, read from its status and its
//! link.
struct Readiness
{
   bool reachable; //!< the link is operational
   bool active; //!< the activation is complete
   bool majorGripperFault; //!< the gripper reports a major fault
   bool majorControllerFault; //!< the controller reports a major fault

   //! \return Whether a motion can start.
   [[nodiscard]] bool canMove() const;
};

//! \param status The most recent status of the gripper.
//! \param connectionState The state of the link.
//! \return The readiness the gripper is in.
[[nodiscard]] Readiness readinessOf(const GripperStatus& status, ConnectionState connectionState);

//! \brief Decides what a blocking motion does next from the exchanges it
//!        has seen.
//!
//! Pure: it reads the timestamps of the exchanges, never the clock, and
//! never waits. The caller sends, waits and feeds it.
class MotionTracker
{
public:
   //! What the caller does next.
   struct Step
   {
      //! Send the command, keep waiting, or stop with an outcome.
      enum class Kind
      {
         Send,
         Wait,
         Done
      };

      Kind kind; //!< what to do
      std::optional<GripperCommand>
         command; //!< the block to send when \ref kind is Send, or to put back in force when Done
      std::optional<MotionOutcome> outcome; //!< how the motion ended, when \ref kind is Done

      [[nodiscard]] static Step send(const GripperCommand& command);
      [[nodiscard]] static Step wait();
      [[nodiscard]] static Step done(MotionOutcome outcome);
      [[nodiscard]] static Step done(MotionOutcome outcome, const GripperCommand& restore);
   };

   //! \param command The command that starts the motion.
   //! \param deadline When to give up.
   MotionTracker(const GripperCommand& command, std::chrono::steady_clock::time_point deadline);

   //! \param latest The most recent exchange, before anything is sent.
   //! \param connectionState The state of the link, before anything is sent.
   //! \return The first step: Done with MotionOutcome::NotReady when the
   //!         gripper cannot move. Send with the command otherwise, except
   //!         that a gripper which stopped at the requested position and
   //!         would ignore a new speed or effort is first sent the command
   //!         with ActionRequestBit::GoTo cleared; observe() then sends the
   //!         whole command once the gripper shows the bit cleared.
   [[nodiscard]] Step start(const StampedExchange& latest, ConnectionState connectionState);

   //! \param exchange An exchange completed after the last command sent.
   //! \return The next step. An exchange that carries a command other than the
   //!         last one sent is no evidence about the request: Wait. An exchange
   //!         stamped at or after the deadline ends the motion as timedOut() does.
   [[nodiscard]] Step observe(const StampedExchange& exchange);

   //! \return The Done step for when the deadline has passed.
   //!         When the last command sent was the GoTo-cleared command of a
   //!         restart, it carries the full command to put back in force.
   [[nodiscard]] Step timedOut();

private:
   enum class Phase
   {
      AwaitingGoToCleared,
      AwaitingGoToSet,
      AwaitingEcho,
      AwaitingMotion,
      AwaitingStop
   };

   [[nodiscard]] Step observeGoToCleared(const StampedExchange& exchange);
   [[nodiscard]] Step observeGoToSet(const StampedExchange& exchange);
   [[nodiscard]] Step observeEcho(const StampedExchange& exchange);
   [[nodiscard]] Step observeMotion(const StampedExchange& exchange);
   [[nodiscard]] Step observeStop(const StampedExchange& exchange);
   [[nodiscard]] Step beginMotionWatch(const StampedExchange& exchange);

   GripperCommand _requested;
   GripperCommand _lastSent;
   std::chrono::steady_clock::time_point _deadline;
   Phase _phase = Phase::AwaitingEcho;
   std::chrono::steady_clock::time_point _echoTime{};
};

} // namespace Robotiq::detail
