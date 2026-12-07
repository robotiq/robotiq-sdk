// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "module.hpp"

#include <nanobind/stl/chrono.h>
#include <nanobind/stl/string.h>

#include <Robotiq/gripper/connection_config.hpp>
#include <Robotiq/gripper/serial_config.hpp>

void bindConnectionConfig(nb::module_& m)
{
   using namespace Robotiq;
   nb::class_<SerialConfig>(m, "SerialConfig")
      .def(nb::init<>())
      .def_rw("port", &SerialConfig::port)
      .def_rw("baudrate", &SerialConfig::baudrate)
      .def_rw("timeout", &SerialConfig::timeout)
      .def_rw("latency_timer_ms", &SerialConfig::latencyTimerMs);

   nb::class_<ConnectionConfig>(m, "ConnectionConfig")
      .def(nb::init<>())
      .def_rw("serial", &ConnectionConfig::serial)
      .def_rw("modbus_slave_address", &ConnectionConfig::modbusSlaveAddress)
      .def_rw("connection_frequency", &ConnectionConfig::connectionFrequency);
}
