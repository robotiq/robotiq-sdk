// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#pragma once

#include <nanobind/nanobind.h>

namespace nb = nanobind;

void bindExceptions(nb::module_& m);
void bindActivationResult(nb::module_& m);
void bindConnectionState(nb::module_& m);
void bindConnectionConfig(nb::module_& m);
void bindDeviceProfile(nb::module_& m);
void bindGripper(nb::module_& m);
void bindGripperFactory(nb::module_& m);
void bindMotionOutcome(nb::module_& m);
void bindFaultStatus(nb::module_& m);
void bindStatus(nb::module_& m);
void bindControl(nb::module_& m);
