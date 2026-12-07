// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <Robotiq/gripper/status.hpp>

void bindStatus(nb::module_& m)
{
   using namespace Robotiq;
   nb::enum_<ActivationState>(m, "ActivationState")
      .value("Reset", ActivationState::Reset)
      .value("InProgress", ActivationState::InProgress)
      .value("Reserved", ActivationState::Reserved)
      .value("Complete", ActivationState::Complete);

   nb::enum_<ObjectDetection>(m, "ObjectDetection")
      .value("Moving", ObjectDetection::Moving)
      .value("DetectedWhileOpening", ObjectDetection::DetectedWhileOpening)
      .value("DetectedWhileClosing", ObjectDetection::DetectedWhileClosing)
      .value("AtRequestedPosition", ObjectDetection::AtRequestedPosition);

   nb::class_<GripperStatusFlags>(m, "GripperStatusFlags")
      .def("activated", &GripperStatusFlags::activated)
      .def("go_to_enabled", &GripperStatusFlags::goToEnabled)
      .def("activation_state", &GripperStatusFlags::activationState)
      .def("object_detection", &GripperStatusFlags::objectDetection)
      .def("raw", &GripperStatusFlags::raw);

   nb::class_<GripperStatus>(m, "GripperStatus")
      .def_ro("gripper_status", &GripperStatus::gripperStatus)
      .def_ro("fault_status", &GripperStatus::faultStatus)
      .def_ro("position_request_echo", &GripperStatus::positionRequestEcho)
      .def_ro("position", &GripperStatus::position)
      .def_ro("current", &GripperStatus::current);
}
