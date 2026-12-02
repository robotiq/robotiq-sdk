// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <nanobind/stl/optional.h>
#include <nanobind/stl/string_view.h>

#include <Robotiq/gripper/device_profile.hpp>
#include <Robotiq/gripper/device_profile_names.hpp>

void bindDeviceProfile(nb::module_& m)
{
   using Robotiq::DeviceProfile;
   nb::class_<DeviceProfile>(m, "DeviceProfile")
      .def_ro("min_speed", &DeviceProfile::minSpeed)
      .def_ro("max_speed", &DeviceProfile::maxSpeed)
      .def_ro("min_opening", &DeviceProfile::minOpening)
      .def_ro("max_opening", &DeviceProfile::maxOpening)
      .def_ro("open_position", &DeviceProfile::openPosition)
      .def_ro("closed_position", &DeviceProfile::closedPosition)
      .def_ro("knuckle_angle_per_count", &DeviceProfile::knuckleAnglePerCount)
      .def("register_position_range", &DeviceProfile::registerPositionRange)
      .def("opening_range", &DeviceProfile::openingRange)
      .def("has_knuckle", &DeviceProfile::hasKnuckle)
      .def("knuckle_angle_range", &DeviceProfile::knuckleAngleRange);

   m.def("profile_named", &Robotiq::profiles::profileNamed, nb::arg("name"));
}
