// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <gtest/gtest.h>

#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <limits>
#include <memory>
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
#include <Robotiq/gripper/units.hpp>
#include <Robotiq/gripper/wait.hpp>

#include "fake/gripper_serial.hpp"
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

class LeftoverStopRegisterModel : public InstrumentedRegisterModel
{
public:
   std::atomic<int> motionsStarted{0};
   std::atomic<int> lastMotionForce{-1};

protected:
   GripperStatus processCommand(const GripperCommand& command, const GripperStatus& currentStatus) override
   {
      const GripperStatus modelled = InstrumentedRegisterModel::processCommand(command, currentStatus);
      const bool isStartingMotion = isNewMotion(command);
      _previousGoTo = command.action.get(ActionRequestBit::GoTo);
      _previousRequest = command.positionRequest;
      if(!modelled.gripperStatus.goToEnabled())
      {
         return modelled;
      }

      const GripperStatus moving = movingStatus(modelled, currentStatus);
      if(isStartingMotion)
      {
         beginMotion(command, modelled);
         return moving;
      }
      return nextStatusOfMotion(moving);
   }

private:
   static constexpr int kMovingStatusesPerMotion = 2;
   static constexpr int kForceUnitsPerRegisterOfSqueeze = 64;

   [[nodiscard]] bool isNewMotion(const GripperCommand& command) const
   {
      return command.action.get(ActionRequestBit::GoTo)
          && (!_previousGoTo || command.positionRequest != _previousRequest);
   }

   static GripperStatus movingStatus(const GripperStatus& modelled, const GripperStatus& currentStatus)
   {
      GripperStatus moving = modelled;
      fake::setObjectDetection(moving, ObjectDetection::Moving);
      moving.position = currentStatus.position;
      return moving;
   }

   void beginMotion(const GripperCommand& command, const GripperStatus& modelled)
   {
      motionsStarted.fetch_add(1);
      lastMotionForce.store(command.force);
      _stopped = modelled;
      if(_stopped.gripperStatus.objectDetection() == ObjectDetection::DetectedWhileClosing)
      {
         _stopped.position = static_cast<uint8_t>(_stopped.position + command.force / kForceUnitsPerRegisterOfSqueeze);
      }
      _movingStatusesLeft = kMovingStatusesPerMotion;
   }

   GripperStatus nextStatusOfMotion(const GripperStatus& moving)
   {
      if(_movingStatusesLeft > 0)
      {
         --_movingStatusesLeft;
         return moving;
      }
      return _stopped;
   }

   bool _previousGoTo = false;
   uint8_t _previousRequest = 0;
   int _movingStatusesLeft = 0;
   GripperStatus _stopped{};
};

struct LeftoverStopFakeGripperServer
{
   LeftoverStopFakeGripperServer()
      : server(model, kSlaveAddress)
   {
   }

   LeftoverStopRegisterModel model;
   GripperServer server;
};
} // namespace

class TestControl : public ::testing::Test
{
protected:
   TestControl()
      : gripper(makeGripper(fakeServer, kFastPeriod))
   {
      activate(gripper);
   }

   void latchFault(GripperFault fault) { Robotiq::test::latchFaultAndWait(fakeServer, gripper, fault); }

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

class TestControlLeftoverStop : public ::testing::Test
{
protected:
   TestControlLeftoverStop()
      : gripper(std::make_unique<fake::GripperSerial>(fakeServer.server),
                kSlaveAddress,
                kFastPeriod,
                makeDefaultPlatform(),
                std::make_shared<NullLogger>())
   {
      activate(gripper);
      fakeServer.model.setObjectAt(kObjectRegister);
   }

   LeftoverStopFakeGripperServer fakeServer;
   Gripper gripper;
};

TEST_F(TestControlLeftoverStop, move_to_again_on_a_held_object_restarts_the_motion_with_the_new_effort)
{
   const MotionResult first = close(gripper, k2F85, kSpeed, kEffort);
   ASSERT_EQ(first.outcome, MotionOutcome::StoppedOnObject);
   ASSERT_EQ(fakeServer.model.motionsStarted.load(), 1);
   ASSERT_EQ(fakeServer.model.lastMotionForce.load(), kEffortRegister);

   const MotionResult second = close(gripper, k2F85, kSpeed, kFullEffort);

   EXPECT_EQ(second.outcome, MotionOutcome::StoppedOnObject);
   EXPECT_EQ(fakeServer.model.motionsStarted.load(), 2);
   EXPECT_EQ(fakeServer.model.lastMotionForce.load(), kMaxRegister);
   EXPECT_GT(second.finalStatus.position, first.finalStatus.position);
   const GripperCommand sent = gripper.getCommand();
   EXPECT_TRUE(sent.action.get(ActionRequestBit::GoTo));
   EXPECT_EQ(sent.force, kMaxRegister);
}

TEST_F(TestControlLeftoverStop, a_restart_that_times_out_during_the_release_puts_the_new_command_back_in_force)
{
   ASSERT_EQ(close(gripper, k2F85, kSpeed, kEffort).outcome, MotionOutcome::StoppedOnObject);

   const MotionResult second = close(gripper, k2F85, kSpeed, kFullEffort, 0ms);

   EXPECT_EQ(second.outcome, MotionOutcome::TimedOut);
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
}

TEST_F(TestControl, get_health_asks_for_recovery_on_a_major_fault)
{
   latchFault(GripperFault::Overcurrent);

   const Health health = getHealth(gripper);

   EXPECT_TRUE(health.reachable);
   EXPECT_EQ(health.fault.gripperFault(), GripperFault::Overcurrent);
   EXPECT_TRUE(health.needsRecover);
}

TEST_F(TestControl, a_major_controller_fault_blocks_move_to_but_does_not_ask_for_recovery)
{
   GripperStatus stopped = gripper.getStatus();
   fake::setControllerFault(stopped, ControllerFault::EmergencyStop);
   fakeServer.model.pinStatus(stopped);
   ASSERT_TRUE(waitFor(
      gripper,
      [](const StampedExchange& exchange) {
         return exchange.status.faultStatus.controllerFault() == ControllerFault::EmergencyStop;
      },
      kWait));
   const GripperCommand before = gripper.getCommand();

   const Health health = getHealth(gripper);

   EXPECT_TRUE(health.active);
   EXPECT_EQ(health.fault.controllerFault(), ControllerFault::EmergencyStop);
   EXPECT_FALSE(health.needsRecover);
   EXPECT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kDefaultMotionTimeout).outcome, MotionOutcome::NotReady);
   EXPECT_EQ(gripper.getCommand(), before);
}

TEST_F(TestControl, get_health_does_not_ask_for_recovery_after_a_communication_gap)
{
   latchFault(GripperFault::NoCommunication);

   const Health health = getHealth(gripper);

   EXPECT_EQ(health.fault.gripperFault(), GripperFault::NoCommunication);
   EXPECT_FALSE(health.needsRecover);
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

TEST(TestControlMotion, move_to_on_an_inactive_gripper_is_not_ready_and_sends_nothing)
{
   InstrumentedFakeGripperServer fakeServer;
   Gripper gripper = makeGripper(fakeServer, kFastPeriod);
   const GripperCommand before = gripper.getCommand();

   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kDefaultMotionTimeout);

   EXPECT_EQ(result.outcome, MotionOutcome::NotReady);
   EXPECT_EQ(gripper.getCommand(), before);
   EXPECT_FALSE(gripper.getCommand().action.get(ActionRequestBit::Activate));
   EXPECT_FALSE(getHealth(gripper).active);
}

TEST_F(TestControl, move_to_does_not_move_a_gripper_with_a_major_fault)
{
   latchFault(GripperFault::Overcurrent);
   const GripperCommand before = gripper.getCommand();

   const MotionResult result = moveTo(gripper, kOpening, k2F85, kSpeed, kEffort, kDefaultMotionTimeout);

   EXPECT_EQ(result.outcome, MotionOutcome::NotReady);
   EXPECT_EQ(result.finalStatus.faultStatus.gripperFault(), GripperFault::Overcurrent);
   EXPECT_EQ(gripper.getCommand(), before);
}

TEST(TestControlHealth, a_dead_link_is_not_reachable)
{
   InstrumentedFakeGripperServer fakeServer;
   const auto gripper = makeStalledGripper(fakeServer);

   EXPECT_FALSE(getHealth(*gripper).reachable);
}

namespace {
State stateAfterMoveAndOvercurrentLatch(InstrumentedFakeGripperServer& fakeServer, Gripper& gripper)
{
   EXPECT_EQ(moveTo(gripper, kOpening, k2F85, kSpeed, kEffort).outcome, MotionOutcome::Reached);
   latchFaultAndWait(fakeServer, gripper, GripperFault::Overcurrent);
   return getState(gripper, k2F85);
}
} // namespace

TEST(TestControlHealth, get_state_and_get_health_report_the_last_status_on_a_dead_link)
{
   InstrumentedFakeGripperServer fakeServer;
   State stateBeforeLinkFails{};
   const auto gripper = makeStalledGripper(fakeServer, [&](Gripper& live) {
      activate(live);
      stateBeforeLinkFails = stateAfterMoveAndOvercurrentLatch(fakeServer, live);
   });

   const Health health = getHealth(*gripper);
   const State stateOnDeadLink = getState(*gripper, k2F85);

   EXPECT_FALSE(health.reachable);
   EXPECT_TRUE(health.active);
   EXPECT_EQ(health.fault.gripperFault(), GripperFault::Overcurrent);
   EXPECT_TRUE(health.needsRecover);
   EXPECT_EQ(stateOnDeadLink.openingMetres, stateBeforeLinkFails.openingMetres);
   EXPECT_EQ(stateOnDeadLink.objectDetection, stateBeforeLinkFails.objectDetection);
}

TEST(TestControlMotion, move_to_does_not_move_a_gripper_whose_link_is_dead)
{
   InstrumentedFakeGripperServer fakeServer;
   const auto gripper = makeStalledGripper(fakeServer, [](Gripper& live) { activate(live); });
   const GripperCommand before = gripper->getCommand();

   const MotionResult result = moveTo(*gripper, kOpening, k2F85, kSpeed, kEffort, kDefaultMotionTimeout);

   EXPECT_EQ(result.outcome, MotionOutcome::NotReady);
   EXPECT_EQ(gripper->getCommand(), before);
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

TEST(TestControlNames, motion_outcome_names_are_usable_at_compile_time)
{
   static_assert(toString(MotionOutcome::Reached) == "Reached");
   static_assert(toString(MotionOutcome::StoppedOnObject) == "StoppedOnObject");
   static_assert(toString(MotionOutcome::TimedOut) == "TimedOut");
   static_assert(toString(MotionOutcome::NotSent) == "NotSent");
   static_assert(toString(MotionOutcome::NotReady) == "NotReady");
   static_assert(toString(static_cast<MotionOutcome>(0x7F)) == "Unrecognized");
}

} // namespace Robotiq::test
