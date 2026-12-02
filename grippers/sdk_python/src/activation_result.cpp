// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <Robotiq/gripper/activation_result.hpp>

void bindActivationResult(nb::module_& m)
{
   nb::enum_<Robotiq::ActivationResult>(m, "ActivationResult")
      .value("Activated", Robotiq::ActivationResult::Activated)
      .value("AlreadyActive", Robotiq::ActivationResult::AlreadyActive)
      .value("FaultLatched", Robotiq::ActivationResult::FaultLatched)
      .value("Timeout", Robotiq::ActivationResult::Timeout);
}
