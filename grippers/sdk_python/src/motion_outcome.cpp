// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <Robotiq/detail/motion_outcome.hpp>

void bindMotionOutcome(nb::module_& m)
{
   using Robotiq::detail::MotionOutcome;
   nb::enum_<MotionOutcome>(m, "MotionOutcome")
      .value("Reached", MotionOutcome::Reached)
      .value("StoppedOnObject", MotionOutcome::StoppedOnObject)
      .value("TimedOut", MotionOutcome::TimedOut)
      .value("NotSent", MotionOutcome::NotSent)
      .value("NotReady", MotionOutcome::NotReady);
}
