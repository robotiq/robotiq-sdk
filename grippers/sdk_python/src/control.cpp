#include "module.hpp"

#include <nanobind/stl/chrono.h>
#include <nanobind/stl/optional.h>

#include <Robotiq/detail/control.hpp>
#include <Robotiq/gripper.hpp>
#include <Robotiq/gripper/device_profile.hpp>

void bindControl(nb::module_& m)
{
   using namespace Robotiq;
   using namespace Robotiq::detail;
   const std::chrono::milliseconds defaultTimeout = kDefaultMotionTimeout;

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
      .def_ro("needs_recover", &Health::needsRecover);

   m.def("move_to",
         &moveTo,
         nb::arg("gripper"),
         nb::arg("opening_metres"),
         nb::arg("profile"),
         nb::kw_only(),
         nb::arg("speed"),
         nb::arg("effort"),
         nb::arg("timeout") = defaultTimeout,
         nb::call_guard<nb::gil_scoped_release>(),
         "Move the fingers to an opening in metres and block until the motion ends.\n\n"
         "speed is in metres per second and effort is 0 to 1; both are required and keyword-only, and timeout is "
         "a datetime.timedelta.\n\n"
         "The gripper must be activated first: one that is not does not move, and the call reports TimedOut after "
         "the timeout. An opening outside the profile's range is clamped to the nearest end and still reports "
         "Reached. A speed outside the profile's range is brought to the nearest end (a speed of zero becomes "
         "the slowest speed, not a stop) and an effort above 1 saturates; an effort of 0 is the gripper's minimum "
         "force, not none. NotSent means nothing was sent because the opening, speed or effort is NaN, infinite, "
         "or a negative speed or effort. A timeout of zero or less does not stop the request being sent: the call "
         "returns TimedOut at once and the fingers move. Asking again for the opening "
         "the fingers already hold starts no motion "
         "and ignores a new speed or effort.\n\n"
         "TimedOut means the call stopped waiting, not that the motion was cancelled: the request stays in force, "
         "so the fingers may still move afterwards, for example when a lost link comes back. Send another command "
         "to replace it; there is no stop call. After a TimedOut, read get_health and then get_state.\n\n"
         "The caller must be the gripper's only commander for the whole call. The GIL is released, so two threads "
         "must not command one gripper at once.");

   m.def("open",
         &detail::open,
         nb::arg("gripper"),
         nb::arg("profile"),
         nb::kw_only(),
         nb::arg("speed"),
         nb::arg("effort"),
         nb::arg("timeout") = defaultTimeout,
         nb::call_guard<nb::gil_scoped_release>(),
         "Open the fingers fully and block until the motion ends. See move_to for the arguments and for what "
         "TimedOut means.");

   m.def("close",
         &detail::close,
         nb::arg("gripper"),
         nb::arg("profile"),
         nb::kw_only(),
         nb::arg("speed"),
         nb::arg("effort"),
         nb::arg("timeout") = defaultTimeout,
         nb::call_guard<nb::gil_scoped_release>(),
         "Close the fingers fully and block until the motion ends. StoppedOnObject means the fingers stopped "
         "before the closed position, on a part or on anything else between them. See move_to for the arguments "
         "and for what TimedOut means.");

   m.def("get_state",
         &getState,
         nb::arg("gripper"),
         nb::arg("profile"),
         "Read the opening in metres and the object detection from the latest status. Returns at once and never "
         "touches the bus.\n\n"
         "Only valid while get_health(gripper).reachable is true: after a dropped link it keeps returning the last "
         "values. opening_metres is None when the profile cannot convert the position.");

   m.def("get_health",
         &getHealth,
         nb::arg("gripper"),
         "Read the link, activation and fault state from the latest status. Returns at once and never touches "
         "the bus.\n\n"
         "When reachable is false every other field is the last status received and may be stale. needs_recover "
         "is true only for a major gripper fault, which only recover_from_fault clears; it does not cover "
         "controller faults, so also check severity(health.fault.controller_fault()).");
}
