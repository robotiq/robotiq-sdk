// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <nanobind/stl/chrono.h>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/string.h>

#include <Robotiq/detail/control.hpp>
#include <Robotiq/gripper.hpp>
#include <Robotiq/gripper/device_profile.hpp>

namespace {
template <typename Function, typename... Leading>
void defMotion(nb::module_& m, const char* name, Function function, const char* doc, Leading... leading)
{
   const std::chrono::milliseconds defaultTimeout = Robotiq::detail::kDefaultMotionTimeout;
   m.def(name,
         function,
         leading...,
         nb::kw_only(),
         nb::arg("speed"),
         nb::arg("effort"),
         nb::arg("timeout") = defaultTimeout,
         nb::call_guard<nb::gil_scoped_release>(),
         doc);
}
} // namespace

void bindControl(nb::module_& m)
{
   using namespace Robotiq;
   using namespace Robotiq::detail;

   nb::class_<MotionResult>(m, "MotionResult")
      .def_ro("outcome", &MotionResult::outcome)
      .def_ro("final_status", &MotionResult::finalStatus);

   nb::class_<State>(m, "State")
      .def_ro("opening_metres", &State::openingMetres)
      .def_ro("object_detection", &State::objectDetection);

   nb::class_<Health>(m, "Health")
      .def_ro("reachable", &Health::reachable)
      .def_ro("active", &Health::active)
      .def_ro("fault", &Health::fault)
      .def_ro("needs_recover", &Health::needsRecover)
      .def_ro("has_major_fault", &Health::hasMajorFault);

   defMotion(m,
             "move_to",
             &moveTo,
             "Move the fingers to an opening in metres and block until the motion ends.\n\n"
             "speed is in metres per second and effort is 0 to 1; both are required and keyword-only, and timeout is "
             "a datetime.timedelta. Returns a MotionResult. How the arguments convert, and what each outcome means, is "
             "documented on Robotiq::detail::moveTo in the C++ SDK.\n\n"
             "TimedOut means the call stopped waiting, not that the motion was cancelled: the request stays in force, "
             "so the fingers may still move afterwards. There is no stop call: send another command to replace it. "
             "After a TimedOut, read get_health and then get_state.\n\n"
             "Provisional: this function will change when the SDK's public control API is defined.",
             nb::arg("gripper"),
             nb::arg("opening_metres"),
             nb::arg("profile"));

   defMotion(m,
             "open",
             &detail::open,
             "Open the fingers fully and block until the motion ends. See move_to for the arguments and for what "
             "TimedOut means.\n\n"
             "Provisional: this function will change when the SDK's public control API is defined.",
             nb::arg("gripper"),
             nb::arg("profile"));

   defMotion(m,
             "close",
             &detail::close,
             "Close the fingers fully and block until the motion ends. StoppedOnObject means the fingers stopped "
             "before the closed position, on a part or on anything else between them. See move_to for the arguments "
             "and for what TimedOut means.\n\n"
             "Provisional: this function will change when the SDK's public control API is defined.",
             nb::arg("gripper"),
             nb::arg("profile"));

   m.def("get_state",
         &getState,
         nb::arg("gripper"),
         nb::arg("profile"),
         "Read the opening in metres and the object detection from the latest status. Non-blocking.\n\n"
         "Only current while get_health(gripper).reachable is true. opening_metres is None when the profile cannot "
         "convert the position.\n\n"
         "Provisional: this function will change when the SDK's public control API is defined.");

   m.def("get_health",
         &getHealth,
         nb::arg("gripper"),
         "Read the link, activation and fault state from the latest status. Non-blocking.\n\n"
         "See Robotiq::detail::getHealth in the C++ SDK for when the fields are stale and what needs_recover and "
         "has_major_fault cover: needs_recover reads the gripper's fault only, has_major_fault the controller's as "
         "well.\n\n"
         "Provisional: this function will change when the SDK's public control API is defined.");

   m.def("describe_faults",
         &describeFaults,
         nb::arg("fault"),
         "Name the faults of a FaultStatus for a message to a person, such as \"gripper fault ActionDelayed "
         "(0x05); controller fault EmergencyStop (0x0C)\", or None when there is no fault to report. A communication "
         "gap (GripperFault.NoCommunication) is not reported, since it clears on its own; a controller fault always "
         "is. The wording is for people: do not parse it.\n\n"
         "Provisional: this function will change when the SDK's public control API is defined.");
}
