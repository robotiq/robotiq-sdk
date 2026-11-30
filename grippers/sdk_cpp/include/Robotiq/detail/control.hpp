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
//! units::speedToRegister() and units::effortToRegister() describe; when
//! one of them cannot, nothing is sent and the call reports
//! MotionOutcome::NotSent. The gripper must be activated first, see
//! activate(): one that is not does not move, and the call reports
//! MotionOutcome::TimedOut. The request stays in force after
//! MotionOutcome::TimedOut, so the fingers may still move afterwards.
//! Asking again for the opening the fingers already stopped at starts no
//! motion, whatever the new speed or effort, and reports that stop. The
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
//! after a second without an exchange, clears on its own.
[[nodiscard]] Health getHealth(const Gripper& gripper);

} // namespace Robotiq::detail
