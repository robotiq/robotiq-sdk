// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <gtest/gtest.h>

#include <chrono>
#include <cmath>
#include <cstdint>
#include <limits>
#include <memory>
#include <optional>
#include <string>
#include <utility>

#include <Robotiq/gripper.hpp>
#include <Robotiq/gripper/command.hpp>
#include <Robotiq/detail/control.hpp>
#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/device_profile.hpp>
#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/gripper/logger.hpp>
#include <Robotiq/gripper/platform.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/status.hpp>
#include <Robotiq/gripper/wait.hpp>

#include "fake/status_writer.hpp"
#include "fake_gripper_fixture.hpp"
#include "gripper_test_helpers.hpp"
#include "test_utils.hpp"

namespace Robotiq::test {
using namespace std::chrono_literals;
using namespace Robotiq::detail;
using profiles::k2F85;

namespace {
uint8_t rounded(double value)
{
   return static_cast<uint8_t>(std::lround(value));
}

constexpr double kOpenFraction = 0.4;
constexpr double kSpeedFraction = 0.2;
constexpr double kEffort = 0.6;
constexpr int kRegisterSpan = k2F85.closedPosition - k2F85.openPosition;
constexpr int kMaxRegister = 255;

constexpr double kOpening = k2F85.minOpening + kOpenFraction * (k2F85.maxOpening - k2F85.minOpening);
const uint8_t kOpeningRegister = rounded(k2F85.closedPosition - kOpenFraction * kRegisterSpan);
constexpr double kSpeed = k2F85.minSpeed + kSpeedFraction * (k2F85.maxSpeed - k2F85.minSpeed);
const uint8_t kSpeedRegister = rounded(kSpeedFraction * kMaxRegister);
const uint8_t kEffortRegister = rounded(kEffort * kMaxRegister);

constexpr unsigned kControllerFaultShift = 4;

constexpr FaultStatus faultStatusOf(GripperFault gripperFault, ControllerFault controllerFault = ControllerFault::None)
{
   return FaultStatus::fromRaw(static_cast<uint8_t>((static_cast<unsigned>(controllerFault) << kControllerFaultShift)
                                                    | static_cast<unsigned>(gripperFault)));
}

constexpr uint8_t kObjectRegister = 100;
constexpr double kObjectWidth =
   (k2F85.closedPosition - kObjectRegister) * (k2F85.maxOpening - k2F85.minOpening) / kRegisterSpan;

constexpr double kOpeningTolerance = (k2F85.maxOpening - k2F85.minOpening) / kRegisterSpan;
constexpr double kFullEffort = 1.0;
constexpr std::chrono::milliseconds kShortTimeout{300};
constexpr std::chrono::seconds kLongestOverrun{2};
constexpr std::chrono::seconds kNeverStopsTimeout{5};
constexpr std::chrono::milliseconds kTimeoutBelowTheStartWindow{50};

template <typename Motion>
std::chrono::steady_clock::duration durationOf(Motion motion)
{
   const auto start = std::chrono::steady_clock::now();
   motion();
   return std::chrono::steady_clock::now() - start;
}
} // namespace

class TestControl : public ::testing::Test
{
protected:
   TestControl()
      : gripper(makeGripper(fakeServer, kFastPeriod))
   {
      activate(gripper);
   }

   void latchFault(GripperFault fault)
   {
      fakeServer.model.setFault(fault);
      ASSERT_TRUE(waitFor(
         gripper,
         [fault](const StampedExchange& exchange) { return exchange.status.faultStatus.gripperFault() == fault; },
         kWait));
   }

   void pinFaults(FaultStatus faults)
   {
      GripperStatus pinned = gripper.getStatus();
      pinned.faultStatus = faults;
      fakeServer.model.pinStatus(pinned);
      ASSERT_TRUE(waitFor(
         gripper,
         [faults](const StampedExchange& exchange) { return exchange.status.faultStatus == faults; },
         kWait));
   }

   InstrumentedFakeGripperServer fakeServer;
   Gripper gripper;
};

TEST_F(TestControl, move_to_reaches_the_requested_opening)
{
   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::Reached);
   EXPECT_EQ(result.finalStatus.position, kOpeningRegister);
   EXPECT_EQ(result.finalStatus.gripperStatus.objectDetection(), ObjectDetection::AtRequestedPosition);

   const GripperCommand sent = gripper.getCommand();
   EXPECT_TRUE(sent.action.get(ActionRequestBit::Activate));
   EXPECT_TRUE(sent.action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(sent.positionRequest, kOpeningRegister);
   EXPECT_EQ(sent.speed, kSpeedRegister);
   EXPECT_EQ(sent.force, kEffortRegister);
}

TEST_F(TestControl, move_to_stops_on_an_object_before_the_requested_opening)
{
   fakeServer.model.setObjectAt(kObjectRegister);

   const MotionResult result = moveTo(gripper, k2F85.minOpening, k2F85, kSpeed, kEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::StoppedOnObject);
   EXPECT_EQ(result.finalStatus.position, kObjectRegister);
   EXPECT_EQ(result.finalStatus.gripperStatus.objectDetection(), ObjectDetection::DetectedWhileClosing);
}

TEST_F(TestControl, move_to_stops_on_an_obstacle_while_opening)
{
   ASSERT_EQ(close(gripper, k2F85, kSpeed, kEffort).outcome, MotionOutcome::Reached);
   fakeServer.model.setOpeningBlockedAt(kObjectRegister);

   const MotionResult result = moveTo(gripper, k2F85.maxOpening, k2F85, kSpeed, kEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::StoppedOnObject);
   EXPECT_EQ(result.finalStatus.position, kObjectRegister);
   EXPECT_EQ(result.finalStatus.gripperStatus.objectDetection(), ObjectDetection::DetectedWhileOpening);
}

TEST_F(TestControl, move_to_again_on_a_held_object_reports_the_same_stop)
{
   fakeServer.model.setObjectAt(kObjectRegister);
   ASSERT_EQ(close(gripper, k2F85, kSpeed, kEffort).outcome, MotionOutcome::StoppedOnObject);

   const MotionResult result = close(gripper, k2F85, kSpeed, kFullEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::StoppedOnObject);
   EXPECT_EQ(result.finalStatus.position, kObjectRegister);
   const GripperCommand sent = gripper.getCommand();
   EXPECT_TRUE(sent.action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(sent.force, kMaxRegister);
}

TEST_F(TestControl, move_to_times_out_when_the_fingers_never_stop)
{
   fakeServer.model.setNeverArrives();
   MotionResult result{};

   const auto elapsed =
      durationOf([&] { result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kNeverStopsTimeout); });

   EXPECT_EQ(result.outcome, MotionOutcome::TimedOut);
   EXPECT_EQ(result.finalStatus.gripperStatus.objectDetection(), ObjectDetection::Moving);
   EXPECT_TRUE(result.finalStatus.gripperStatus.activated());
   EXPECT_EQ(result.finalStatus.positionRequestEcho, kOpeningRegister);
   EXPECT_GE(elapsed, kNeverStopsTimeout);
   EXPECT_LT(elapsed, kNeverStopsTimeout + kLongestOverrun);

   const GripperCommand stillRequested = gripper.getCommand();
   EXPECT_TRUE(stillRequested.action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(stillRequested.positionRequest, kOpeningRegister);
}

TEST_F(TestControl, move_to_times_out_when_the_gripper_never_echoes_the_request)
{
   GripperStatus stuck = gripper.getStatus();
   fake::setObjectDetection(stuck, ObjectDetection::AtRequestedPosition);
   ASSERT_NE(stuck.positionRequestEcho, kOpeningRegister);
   fakeServer.model.pinStatus(stuck);
   ASSERT_TRUE(waitFor(gripper, [&stuck](const StampedExchange& exchange) { return exchange.status == stuck; }, kWait));

   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kShortTimeout);

   EXPECT_EQ(result.outcome, MotionOutcome::TimedOut);
   EXPECT_EQ(result.finalStatus, stuck);

   const GripperCommand stillRequested = gripper.getCommand();
   EXPECT_TRUE(stillRequested.action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(stillRequested.positionRequest, kOpeningRegister);
}

TEST_F(TestControl, move_to_sends_the_command_when_its_timeout_is_below_the_start_window)
{
   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kTimeoutBelowTheStartWindow);

   EXPECT_NE(result.outcome, MotionOutcome::NotSent);
   EXPECT_EQ(gripper.getCommand().positionRequest, kOpeningRegister);
}

TEST_F(TestControl, open_and_close_stop_waiting_at_their_timeout)
{
   fakeServer.model.setNeverArrives();
   MotionResult opened{};
   MotionResult closed{};

   const auto elapsed = durationOf([&] {
      opened = open(gripper, k2F85, kSpeed, kEffort, kShortTimeout);
      closed = close(gripper, k2F85, kSpeed, kEffort, kShortTimeout);
   });

   EXPECT_EQ(opened.outcome, MotionOutcome::TimedOut);
   EXPECT_EQ(closed.outcome, MotionOutcome::TimedOut);
   EXPECT_LT(elapsed, 2 * (kShortTimeout + kLongestOverrun));
}

TEST_F(TestControl, a_timeout_that_leaves_no_time_still_sends_the_command)
{
   fakeServer.model.setNeverArrives();

   const MotionResult withNoTime = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, 0ms);

   EXPECT_EQ(withNoTime.outcome, MotionOutcome::TimedOut);
   EXPECT_TRUE(gripper.getCommand().action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(gripper.getCommand().positionRequest, kOpeningRegister);

   const MotionResult withNegativeTime = close(gripper, k2F85, kSpeed, kEffort, -1ms);

   EXPECT_EQ(withNegativeTime.outcome, MotionOutcome::TimedOut);
   EXPECT_EQ(gripper.getCommand().positionRequest, k2F85.closedPosition);
}

TEST_F(TestControl, move_to_sends_nothing_for_a_quantity_with_no_register_value)
{
   constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
   const GripperCommand before = gripper.getCommand();

   const MotionResult result = moveTo(gripper, kOpening, k2F85, -kSpeed, kEffort);
   EXPECT_EQ(result.outcome, MotionOutcome::NotSent);
   EXPECT_EQ(result.finalStatus.gripperStatus.activationState(), ActivationState::Complete);

   EXPECT_EQ(moveTo(gripper, kOpening, k2F85, kNaN, kEffort).outcome, MotionOutcome::NotSent);
   EXPECT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, -kEffort).outcome, MotionOutcome::NotSent);
   EXPECT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, kNaN).outcome, MotionOutcome::NotSent);
   EXPECT_EQ(moveTo(gripper, kNaN, k2F85, kSpeed, kEffort).outcome, MotionOutcome::NotSent);

   EXPECT_EQ(gripper.getCommand(), before);
}

TEST_F(TestControl, move_to_sends_nothing_for_a_profile_with_no_travel)
{
   DeviceProfile noTravel = k2F85;
   noTravel.closedPosition = noTravel.openPosition;
   const GripperCommand before = gripper.getCommand();

   EXPECT_EQ(moveTo(gripper, kOpening, noTravel, kSpeed, kEffort).outcome, MotionOutcome::NotSent);

   EXPECT_EQ(gripper.getCommand(), before);
}

TEST_F(TestControl, move_to_brings_out_of_range_quantities_to_the_nearest_end)
{
   constexpr double kPastFullyOpen = 1.0;
   constexpr double kAboveMaxSpeed = 10.0;
   constexpr double kAboveFullEffort = 2.0;

   const MotionResult result = moveTo(gripper, kPastFullyOpen, k2F85, kAboveMaxSpeed, kAboveFullEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::Reached);
   const GripperCommand sent = gripper.getCommand();
   EXPECT_EQ(sent.positionRequest, k2F85.openPosition);
   EXPECT_EQ(sent.speed, kMaxRegister);
   EXPECT_EQ(sent.force, kMaxRegister);
}

TEST_F(TestControl, open_requests_the_fully_open_position)
{
   const MotionResult result = open(gripper, k2F85, kSpeed, kEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::Reached);
   const GripperCommand sent = gripper.getCommand();
   EXPECT_EQ(sent.positionRequest, k2F85.openPosition);
   EXPECT_EQ(sent.speed, kSpeedRegister);
   EXPECT_EQ(sent.force, kEffortRegister);
}

TEST_F(TestControl, close_requests_the_fully_closed_position)
{
   const MotionResult result = close(gripper, k2F85, kSpeed, kEffort);

   EXPECT_EQ(result.outcome, MotionOutcome::Reached);
   const GripperCommand sent = gripper.getCommand();
   EXPECT_EQ(sent.positionRequest, k2F85.closedPosition);
   EXPECT_EQ(sent.speed, kSpeedRegister);
   EXPECT_EQ(sent.force, kEffortRegister);
}

TEST_F(TestControl, get_state_reports_the_opening_in_metres)
{
   ASSERT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, kEffort).outcome, MotionOutcome::Reached);

   const State state = getState(gripper, k2F85);

   ASSERT_TRUE(state.openingMetres.has_value());
   EXPECT_NEAR(*state.openingMetres, kOpening, kOpeningTolerance);
   EXPECT_EQ(state.objectDetection, ObjectDetection::AtRequestedPosition);
}

TEST_F(TestControl, get_state_reports_a_held_object)
{
   fakeServer.model.setObjectAt(kObjectRegister);
   ASSERT_EQ(close(gripper, k2F85, kSpeed, kEffort).outcome, MotionOutcome::StoppedOnObject);

   const State state = getState(gripper, k2F85);

   ASSERT_TRUE(state.openingMetres.has_value());
   EXPECT_NEAR(*state.openingMetres, kObjectWidth, kOpeningTolerance);
   EXPECT_EQ(state.objectDetection, ObjectDetection::DetectedWhileClosing);
}

TEST_F(TestControl, get_state_has_no_opening_for_a_profile_with_no_travel)
{
   DeviceProfile noTravel = k2F85;
   noTravel.closedPosition = noTravel.openPosition;
   ASSERT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, kEffort).outcome, MotionOutcome::Reached);

   const State state = getState(gripper, noTravel);

   EXPECT_FALSE(state.openingMetres.has_value());
   EXPECT_EQ(state.objectDetection, ObjectDetection::AtRequestedPosition);
}

TEST_F(TestControl, get_health_of_an_activated_fault_free_gripper)
{
   const Health health = getHealth(gripper);

   EXPECT_TRUE(health.reachable);
   EXPECT_TRUE(health.active);
   EXPECT_EQ(health.fault.gripperFault(), GripperFault::None);
   EXPECT_FALSE(health.needsRecover);
   EXPECT_FALSE(health.hasMajorFault);
}

TEST_F(TestControl, get_health_asks_for_recovery_on_a_major_fault)
{
   latchFault(GripperFault::Overcurrent);

   const Health health = getHealth(gripper);

   EXPECT_TRUE(health.reachable);
   EXPECT_EQ(health.fault.gripperFault(), GripperFault::Overcurrent);
   EXPECT_TRUE(health.needsRecover);
   EXPECT_TRUE(health.hasMajorFault);
}

TEST_F(TestControl, get_health_does_not_ask_for_recovery_after_a_communication_gap)
{
   latchFault(GripperFault::NoCommunication);

   const Health health = getHealth(gripper);

   EXPECT_EQ(health.fault.gripperFault(), GripperFault::NoCommunication);
   EXPECT_FALSE(health.needsRecover);
   EXPECT_FALSE(health.hasMajorFault);
}

TEST_F(TestControl, get_health_reports_a_major_controller_fault_that_needs_recover_does_not_cover)
{
   pinFaults(faultStatusOf(GripperFault::None, ControllerFault::EmergencyStop));

   const Health health = getHealth(gripper);

   EXPECT_EQ(health.fault.controllerFault(), ControllerFault::EmergencyStop);
   EXPECT_FALSE(health.needsRecover);
   EXPECT_TRUE(health.hasMajorFault);
}

TEST_F(TestControl, get_health_does_not_report_a_minor_controller_fault_as_major)
{
   pinFaults(faultStatusOf(GripperFault::None, ControllerFault::CommunicationNotReady));

   const Health health = getHealth(gripper);

   EXPECT_EQ(health.fault.controllerFault(), ControllerFault::CommunicationNotReady);
   EXPECT_FALSE(health.hasMajorFault);
}

TEST_F(TestControl, get_health_is_not_active_while_the_activation_is_in_progress)
{
   GripperStatus activating = gripper.getStatus();
   fake::setActivationState(activating, ActivationState::InProgress);
   ASSERT_TRUE(activating.gripperStatus.activated());
   fakeServer.model.pinStatus(activating);
   ASSERT_TRUE(waitFor(
      gripper,
      [](const StampedExchange& exchange) {
         return exchange.status.gripperStatus.activationState() == ActivationState::InProgress;
      },
      kWait));

   EXPECT_FALSE(getHealth(gripper).active);
}

TEST(TestControlHealth, a_gripper_never_activated_is_not_active)
{
   InstrumentedFakeGripperServer fakeServer;
   const Gripper gripper = makeGripper(fakeServer, kFastPeriod);

   const Health health = getHealth(gripper);

   EXPECT_TRUE(health.reachable);
   EXPECT_FALSE(health.active);
   EXPECT_FALSE(health.needsRecover);
}

TEST(TestControlMotion, move_to_does_not_activate_a_gripper_that_is_not)
{
   InstrumentedFakeGripperServer fakeServer;
   Gripper gripper = makeGripper(fakeServer, kFastPeriod);

   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kShortTimeout);

   EXPECT_EQ(result.outcome, MotionOutcome::TimedOut);
   EXPECT_FALSE(gripper.getCommand().action.get(ActionRequestBit::Activate));
   EXPECT_FALSE(getHealth(gripper).active);
}

TEST(TestControlHealth, a_dead_link_is_not_reachable)
{
   InstrumentedFakeGripperServer fakeServer;
   const auto gripper = makeStalledGripper(fakeServer);

   EXPECT_FALSE(getHealth(*gripper).reachable);
}

TEST_F(TestControl, recover_from_fault_clears_the_fault_get_health_reported)
{
   latchFault(GripperFault::Overcurrent);
   ASSERT_TRUE(getHealth(gripper).needsRecover);

   EXPECT_EQ(recoverFromFault(gripper, kWait), ActivationResult::Activated);

   EXPECT_EQ(fakeServer.model.resets.load(), 1);
   const Health health = getHealth(gripper);
   EXPECT_TRUE(health.active);
   EXPECT_EQ(health.fault.gripperFault(), GripperFault::None);
   EXPECT_FALSE(health.needsRecover);
}

TEST(TestControlFaultText, a_gripper_without_a_fault_has_nothing_to_report)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::None)), std::nullopt);
}

TEST(TestControlFaultText, a_communication_gap_is_not_reported_as_a_fault)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::NoCommunication)), std::nullopt);
}

TEST(TestControlFaultText, a_gripper_fault_is_named)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::ActionDelayed)), "gripper fault ActionDelayed (0x05)");
}

TEST(TestControlFaultText, a_controller_fault_is_named)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::None, ControllerFault::EmergencyStop)),
             "controller fault EmergencyStop (0x0C)");
}

TEST(TestControlFaultText, both_faults_are_named_gripper_first)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::Overcurrent, ControllerFault::EmergencyStop)),
             "gripper fault Overcurrent (0x0E); controller fault EmergencyStop (0x0C)");
}

TEST(TestControlFaultText, a_communication_gap_beside_a_controller_fault_leaves_only_the_controller_fault)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::NoCommunication, ControllerFault::EmergencyStop)),
             "controller fault EmergencyStop (0x0C)");
}

TEST(TestControlFaultText, the_controllers_own_communication_fault_is_reported)
{
   EXPECT_EQ(describeFaults(faultStatusOf(GripperFault::None, ControllerFault::CommunicationNotReady)),
             "controller fault CommunicationNotReady (0x09)");
}

TEST(TestControlFaultText, a_code_the_manual_leaves_undefined_is_reported_with_its_code)
{
   EXPECT_EQ(describeFaults(faultStatusOf(static_cast<GripperFault>(0x01), static_cast<ControllerFault>(0x03))),
             "gripper fault Unrecognized (0x01); controller fault Unrecognized (0x03)");
}

TEST(TestControlNames, motion_outcome_names_are_usable_at_compile_time)
{
   static_assert(toString(MotionOutcome::Reached) == "Reached");
   static_assert(toString(MotionOutcome::StoppedOnObject) == "StoppedOnObject");
   static_assert(toString(MotionOutcome::TimedOut) == "TimedOut");
   static_assert(toString(MotionOutcome::NotSent) == "NotSent");
   static_assert(toString(static_cast<MotionOutcome>(0x7F)) == "Unrecognized");
}

} // namespace Robotiq::test
