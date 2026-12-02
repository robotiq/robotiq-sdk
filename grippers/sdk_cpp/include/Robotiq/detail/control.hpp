// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

//! \brief One blocking call per action: move, open, close, read the state,
//!        read the health. Internal: the shape of these functions is not
//!        settled, and it may change in any release.
//!
//! open() and close() share their names with the operating system's file
//! functions: inside namespace Robotiq::detail, write the operating
//! system's ones ::open() and ::close().

#pragma once

#include <chrono>
#include <optional>

#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/status.hpp>

namespace Robotiq {
class Gripper;
struct DeviceProfile;
} // namespace Robotiq

namespace Robotiq::detail {

//! How long moveTo(), open() and close() let a motion take unless told
//! otherwise.
inline constexpr std::chrono::seconds kDefaultMotionTimeout{10};

//! What moveTo(), open() and close() return.
struct MotionResult
{
   MotionOutcome outcome; //!< how the motion ended
   GripperStatus finalStatus; //!< the status the outcome was decided on
};

//! \brief Move the fingers to an opening and block until they stop, at the
//!        requested opening or on an object, or until \p timeout elapses.
//!
//! The opening, speed and effort convert as units::openingToRegister(),
//! units::speedToRegister() and units::effortToRegister() describe. An
//! opening outside the profile's range is clamped to the nearest end, and
//! the call reports MotionOutcome::Reached when the fingers get there. When
//! a quantity cannot convert (a non-finite opening, a non-finite or
//! negative speed or effort, or a profile the conversion cannot use),
//! nothing is sent and the call reports MotionOutcome::NotSent. When the
//! gripper cannot move, nothing is sent either and the call reports
//! MotionOutcome::NotReady at once: the link is not operational, the
//! activation is not complete (see activate()), or a major gripper or
//! controller fault is latched (see recoverFromFault()). A \p timeout of
//! zero or less is no special case: the command is still sent, and the call
//! reports MotionOutcome::TimedOut at once. The request stays in force after
//! MotionOutcome::TimedOut, so the fingers may still move afterwards; send
//! another command to replace it.
//! Asking again for the opening the fingers already stopped at would leave
//! the gripper ignoring the new speed and effort, so moveTo() then restarts
//! the motion by clearing and setting ActionRequestBit::GoTo. The
//! caller is the one commander of \p gripper for the duration of the call;
//! see Gripper.
MotionResult moveTo(Gripper& gripper,
                    double openingMetres,
                    const DeviceProfile& profile,
                    double speedMetresPerSecond,
                    double effort,
                    std::chrono::milliseconds timeout = kDefaultMotionTimeout);

//! \brief Open the fingers fully: moveTo() the profile's maxOpening.
MotionResult open(Gripper& gripper,
                  const DeviceProfile& profile,
                  double speedMetresPerSecond,
                  double effort,
                  std::chrono::milliseconds timeout = kDefaultMotionTimeout);

//! \brief Close the fingers fully: moveTo() the profile's minOpening.
MotionResult close(Gripper& gripper,
                   const DeviceProfile& profile,
                   double speedMetresPerSecond,
                   double effort,
                   std::chrono::milliseconds timeout = kDefaultMotionTimeout);

//! Where the fingers are and whether they hold something; see getState().
struct State
{
   //! Distance between the fingers, in metres; empty when the profile given
   //! to getState() is one the conversion cannot use. See
   //! units::openingFromRegister().
   std::optional<double> openingMetres;

   //! The gripper's own object detection (gOBJ). DetectedWhileClosing or
   //! DetectedWhileOpening means the fingers stopped on an object.
   ObjectDetection objectDetection;
};

//! \brief Read the opening and the object detection from the latest status.
//!
//! Non-blocking.
[[nodiscard]] State getState(const Gripper& gripper, const DeviceProfile& profile);

//! Link, activation and fault state of the gripper.
struct Health
{
   bool reachable; //!< the exchange cycle is succeeding (ConnectionState::Operational)
   bool active; //!< the activation is complete (ActivationState::Complete)
   FaultStatus fault; //!< the fault codes of the latest status
   bool needsRecover; //!< a major gripper fault is latched: only recoverFromFault() clears it
};

//! \brief Read the link, activation and fault state from the latest status.
//!
//! Non-blocking. When \ref Health::reachable is false the other fields
//! describe the last status received, which may be stale.
//!
//! Only a fault of FaultSeverity::Major sets \ref Health::needsRecover. A
//! minor one such as GripperFault::NoCommunication, which a gripper reports
//! after a second without an exchange, clears on its own. Only the gripper
//! fault sets it. A major controller fault (ControllerFault::EmergencyStop,
//! ControllerFault::Overcurrent) comes from a Robotiq controller unit placed
//! between the robot and the gripper; it makes moveTo() report
//! MotionOutcome::NotReady, but whether recoverFromFault() clears it has not
//! been checked on hardware, so check severity() of
//! FaultStatus::controllerFault() as well.
[[nodiscard]] Health getHealth(const Gripper& gripper);

} // namespace Robotiq::detail
