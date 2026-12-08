// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <nanobind/stl/unique_ptr.h>

#include <Robotiq/gripper/fake/gripper_factory.hpp>

void bindGripperFactory(nb::module_& m)
{
   using namespace Robotiq;
   m.def(
      "make_fake_gripper",
      [](const ConnectionConfig& config) { return makeFakeGripper(config); },
      nb::arg("config") = ConnectionConfig{},
      nb::call_guard<nb::gil_scoped_release>(),
      "Create a gripper backed by an in-process simulated device, for tests and bring-up without hardware. "
      "Only the Modbus slave address and connection_frequency of config apply; the serial settings are ignored. "
      "Motion is instant, and there is no object detection and no fault injection. See Robotiq::makeFakeGripper "
      "in the C++ SDK for the frequency range and the errors.");
}
