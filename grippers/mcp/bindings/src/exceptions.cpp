// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <Robotiq/gripper/driver_exception.hpp>
#include <Robotiq/gripper/serial_io_exception.hpp>

namespace {
struct GripperErrorTag : std::exception
{
};
} // namespace

void bindExceptions(nb::module_& m)
{
   nb::exception<GripperErrorTag> base(m, "GripperError", PyExc_Exception);
   nb::exception<Robotiq::DriverException>(m, "DriverException", base);
   nb::exception<Robotiq::SerialIOException>(m, "SerialIOException", base);
}
