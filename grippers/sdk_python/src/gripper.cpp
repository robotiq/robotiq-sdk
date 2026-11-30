#include "module.hpp"

#include <nanobind/stl/chrono.h>
#include <nanobind/stl/shared_ptr.h>

#include <Robotiq/gripper.hpp>

void bindGripper(nb::module_& m)
{
   using namespace Robotiq;
   nb::class_<Gripper>(m, "Gripper")
      .def(
         "__init__",
         [](Gripper* self, const ConnectionConfig& config) { new(self) Gripper(config); },
         nb::arg("config"),
         nb::call_guard<nb::gil_scoped_release>(),
         "Connect to the gripper on the serial port named in config. Blocks while connecting.\n\n"
         "Raises SerialIOException when the port cannot be opened, and DriverException when no gripper answers or "
         "connection_frequency is negative or NaN. While the link is down connection_state() is Faulted and "
         "get_health(gripper).reachable is false; the SDK keeps trying and resumes by itself when the gripper "
         "answers again. A port that has disappeared (the cable was unplugged) is not reopened: drop every "
         "reference to the gripper and construct a new one. Dropping the last reference waits for the exchange "
         "thread to stop with the GIL held, which takes about one exchange period, and longer on a dead link.")
      .def("connection_state", &Gripper::connectionState);

   m.def("activate",
         &activate,
         nb::arg("gripper"),
         nb::arg("timeout") = std::chrono::milliseconds(kDefaultActivationTimeout),
         nb::call_guard<nb::gil_scoped_release>(),
         "Make sure the gripper is activated and block until it reports completion. timeout is a "
         "datetime.timedelta.\n\n"
         "A gripper that is not active runs its calibration sweep, moving the fingers through their full range; "
         "one that is already active is left alone. Returns FaultLatched without acting when a major fault is "
         "latched; only recover_from_fault clears one. Returns Timeout when completion did not arrive in time, "
         "which includes a link that is down. The caller must be the gripper's only commander for the whole call.");

   m.def("recover_from_fault",
         &recoverFromFault,
         nb::arg("gripper"),
         nb::arg("timeout") = std::chrono::milliseconds(kDefaultActivationTimeout),
         nb::call_guard<nb::gil_scoped_release>(),
         "Run the fault-recovery handshake, whether or not a fault is latched. Releases any grip and moves the "
         "fingers through their full range. Returns Activated, or Timeout when completion did not arrive in "
         "time. timeout is a datetime.timedelta. The caller must be the gripper's only commander for the whole "
         "call.");
}
