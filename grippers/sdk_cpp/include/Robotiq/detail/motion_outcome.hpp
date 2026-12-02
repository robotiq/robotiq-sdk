// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include <string_view>

namespace Robotiq::detail {
//! How a blocking motion — moveTo(), open() or close() — ended.
enum class MotionOutcome
{
   Reached, //!< the fingers stopped at the requested opening
   StoppedOnObject, //!< the fingers stopped on an object before the requested opening
   TimedOut, //!< the command never arrived, or the fingers never stopped
             //!< before the timeout elapsed. Compare the final status's
             //!< positionRequestEcho with the requested position: equal
             //!< means the fingers never stopped, different means the
             //!< command never arrived. This holds only if the request
             //!< differed from the echo before the call
   NotSent, //!< nothing was sent: the opening, speed or effort is not
            //!< finite, the speed or effort is negative, or the profile
            //!< cannot be used for the conversion
   NotReady, //!< nothing was sent: the gripper cannot move. The link is not
             //!< operational, the activation is not complete, or a major
             //!< gripper or controller fault is latched; getHealth() tells which
};

//! \param outcome Outcome of moveTo(), open() or close().
//! \return A short name for \p outcome.
[[nodiscard]] constexpr std::string_view toString(MotionOutcome outcome)
{
   switch(outcome)
   {
   case MotionOutcome::Reached:
      return "Reached";
   case MotionOutcome::StoppedOnObject:
      return "StoppedOnObject";
   case MotionOutcome::TimedOut:
      return "TimedOut";
   case MotionOutcome::NotSent:
      return "NotSent";
   case MotionOutcome::NotReady:
      return "NotReady";
   }
   return "Unrecognized";
}
} // namespace Robotiq::detail
