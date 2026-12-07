// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <Robotiq/gripper/fault_status.hpp>

void bindFaultStatus(nb::module_& m)
{
   using namespace Robotiq;
   nb::enum_<GripperFault>(m, "GripperFault")
      .value("None_", GripperFault::None)
      .value("Reserved1", static_cast<GripperFault>(0x01))
      .value("Reserved2", static_cast<GripperFault>(0x02))
      .value("Reserved6", static_cast<GripperFault>(0x06))
      .value("BrakeProblem", GripperFault::BrakeProblem)
      .value("BlockedAtStart", GripperFault::BlockedAtStart)
      .value("ActionDelayed", GripperFault::ActionDelayed)
      .value("ActivationRequired", GripperFault::ActivationRequired)
      .value("OverTemperature", GripperFault::OverTemperature)
      .value("NoCommunication", GripperFault::NoCommunication)
      .value("UnderVoltage", GripperFault::UnderVoltage)
      .value("AutomaticReleaseInProgress", GripperFault::AutomaticReleaseInProgress)
      .value("InternalFault", GripperFault::InternalFault)
      .value("ActivationFault", GripperFault::ActivationFault)
      .value("Overcurrent", GripperFault::Overcurrent)
      .value("AutomaticReleaseComplete", GripperFault::AutomaticReleaseComplete);

   nb::enum_<ControllerFault>(m, "ControllerFault")
      .value("None_", ControllerFault::None)
      .value("Reserved1", static_cast<ControllerFault>(0x01))
      .value("Reserved2", static_cast<ControllerFault>(0x02))
      .value("Reserved3", static_cast<ControllerFault>(0x03))
      .value("Reserved6", static_cast<ControllerFault>(0x06))
      .value("Reserved7", static_cast<ControllerFault>(0x07))
      .value("Reserved8", static_cast<ControllerFault>(0x08))
      .value("Reserved10", static_cast<ControllerFault>(0x0a))
      .value("Reserved11", static_cast<ControllerFault>(0x0b))
      .value("Reserved13", static_cast<ControllerFault>(0x0d))
      .value("Reserved15", static_cast<ControllerFault>(0x0f))
      .value("Supply24VNotDetected", ControllerFault::Supply24VNotDetected)
      .value("NoDeviceDetected", ControllerFault::NoDeviceDetected)
      .value("CommunicationNotReady", ControllerFault::CommunicationNotReady)
      .value("EmergencyStop", ControllerFault::EmergencyStop)
      .value("Overcurrent", ControllerFault::Overcurrent);

   nb::enum_<FaultSeverity>(m, "FaultSeverity")
      .value("None_", FaultSeverity::None)
      .value("Warning", FaultSeverity::Warning)
      .value("Minor", FaultSeverity::Minor)
      .value("Major", FaultSeverity::Major);

   m.def("severity", nb::overload_cast<GripperFault>(&severity), nb::arg("fault"));
   m.def("severity", nb::overload_cast<ControllerFault>(&severity), nb::arg("fault"));

   nb::class_<FaultStatus>(m, "FaultStatus")
      .def("gripper_fault", &FaultStatus::gripperFault)
      .def("controller_fault", &FaultStatus::controllerFault)
      .def("raw", &FaultStatus::raw);
}
