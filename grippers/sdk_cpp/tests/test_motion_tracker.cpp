// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <gtest/gtest.h>

#include <chrono>
#include <cstdint>

#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/command.hpp>
#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/status.hpp>

#include "fake/status_writer.hpp"
#include "motion_tracker.hpp"

namespace Robotiq::detail {
namespace {
using namespace std::chrono_literals;
using Kind = MotionTracker::Step::Kind;

constexpr uint8_t kRequest = 120;
constexpr uint8_t kOtherRequest = 30;
const auto kOrigin = std::chrono::steady_clock::time_point{} + 1000s;

GripperCommand moveCommand()
{
   GripperCommand command = GripperCommand::defaults();
   command.action.set(ActionRequestBit::GoTo, true);
   command.positionRequest = kRequest;
   return command;
}

enum class GoTo
{
   Set,
   Cleared
};

StampedExchange exchangeAt(std::chrono::milliseconds offset,
                           ObjectDetection detection,
                           uint8_t echo = kRequest,
                           GoTo echoedGoTo = GoTo::Set)
{
   StampedExchange exchange;
   exchange.command = moveCommand();
   exchange.metadata.timestamp = kOrigin + offset;
   exchange.status.positionRequestEcho = echo;
   fake::setObjectDetection(exchange.status, detection);
   fake::setGoToEnabled(exchange.status, echoedGoTo == GoTo::Set);
   return exchange;
}

GripperCommand withoutGoTo(GripperCommand command)
{
   command.action.set(ActionRequestBit::GoTo, false);
   return command;
}

StampedExchange carryingTheGoToClearedCommandAt(std::chrono::milliseconds offset, ObjectDetection detection)
{
   StampedExchange exchange = exchangeAt(offset, detection);
   exchange.command = withoutGoTo(moveCommand());
   return exchange;
}

StampedExchange restartAcknowledgedAt(std::chrono::milliseconds offset, ObjectDetection detection)
{
   StampedExchange exchange = exchangeAt(offset, detection, kRequest, GoTo::Cleared);
   exchange.command = withoutGoTo(moveCommand());
   return exchange;
}

StampedExchange idleExchange()
{
   StampedExchange exchange = exchangeAt(0ms, ObjectDetection::AtRequestedPosition, kOtherRequest);
   fake::setActivationState(exchange.status, ActivationState::Complete);
   return exchange;
}

StampedExchange echoingTheRequest(ObjectDetection detection = ObjectDetection::DetectedWhileClosing,
                                  GoTo echoedGoTo = GoTo::Set)
{
   StampedExchange exchange = exchangeAt(0ms, detection, kRequest, echoedGoTo);
   fake::setActivationState(exchange.status, ActivationState::Complete);
   return exchange;
}

class TestMotionTracker : public ::testing::Test
{
protected:
   MotionTracker::Step begin(MotionTracker& tracker)
   {
      return tracker.start(idleExchange(), ConnectionState::Operational);
   }

   static void expectWait(const MotionTracker::Step& step) { EXPECT_EQ(step.kind, Kind::Wait); }

   static void expectDone(const MotionTracker::Step& step, MotionOutcome outcome)
   {
      ASSERT_EQ(step.kind, Kind::Done);
      ASSERT_TRUE(step.outcome.has_value());
      EXPECT_EQ(*step.outcome, outcome);
   }

   MotionTracker makeTracker(std::chrono::milliseconds deadline = 10s)
   {
      return MotionTracker(moveCommand(), kOrigin + deadline);
   }
};

TEST_F(TestMotionTracker, start_sends_the_command)
{
   MotionTracker tracker = makeTracker();

   const MotionTracker::Step step = begin(tracker);

   EXPECT_EQ(step.kind, Kind::Send);
   EXPECT_EQ(step.command, moveCommand());
}

TEST_F(TestMotionTracker, a_link_that_is_not_operational_is_not_ready)
{
   for(const ConnectionState state :
       {ConnectionState::Disconnected, ConnectionState::Connecting, ConnectionState::Faulted})
   {
      MotionTracker tracker = makeTracker();

      expectDone(tracker.start(idleExchange(), state), MotionOutcome::NotReady);
   }
}

TEST_F(TestMotionTracker, an_activation_that_is_not_complete_is_not_ready)
{
   for(const ActivationState state : {ActivationState::Reset, ActivationState::InProgress, ActivationState::Reserved})
   {
      MotionTracker tracker = makeTracker();
      StampedExchange latest = idleExchange();
      fake::setActivationState(latest.status, state);

      expectDone(tracker.start(latest, ConnectionState::Operational), MotionOutcome::NotReady);
   }
}

TEST_F(TestMotionTracker, a_major_gripper_fault_is_not_ready)
{
   MotionTracker tracker = makeTracker();
   StampedExchange latest = idleExchange();
   fake::setGripperFault(latest.status, GripperFault::Overcurrent);

   expectDone(tracker.start(latest, ConnectionState::Operational), MotionOutcome::NotReady);
}

TEST_F(TestMotionTracker, a_major_controller_fault_is_not_ready)
{
   MotionTracker tracker = makeTracker();
   StampedExchange latest = idleExchange();
   fake::setControllerFault(latest.status, ControllerFault::EmergencyStop);

   expectDone(tracker.start(latest, ConnectionState::Operational), MotionOutcome::NotReady);
}

TEST_F(TestMotionTracker, a_minor_fault_does_not_block_the_motion)
{
   MotionTracker tracker = makeTracker();
   StampedExchange latest = idleExchange();
   fake::setGripperFault(latest.status, GripperFault::NoCommunication);

   EXPECT_EQ(tracker.start(latest, ConnectionState::Operational).kind, Kind::Send);
}

TEST_F(TestMotionTracker, a_controller_fault_that_is_not_major_does_not_block_the_motion)
{
   for(const ControllerFault fault : {ControllerFault::CommunicationNotReady, ControllerFault::Supply24VNotDetected})
   {
      SCOPED_TRACE(static_cast<int>(fault));
      MotionTracker tracker = makeTracker();
      StampedExchange latest = idleExchange();
      fake::setControllerFault(latest.status, fault);

      EXPECT_EQ(tracker.start(latest, ConnectionState::Operational).kind, Kind::Send);
   }
}

TEST_F(TestMotionTracker, a_ready_gripper_is_sent_the_command)
{
   MotionTracker tracker = makeTracker();

   EXPECT_EQ(tracker.start(idleExchange(), ConnectionState::Operational).kind, Kind::Send);
}

TEST_F(TestMotionTracker, a_motion_that_stops_at_the_request_is_reached)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));
   expectWait(tracker.observe(exchangeAt(50ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(90ms, ObjectDetection::AtRequestedPosition)), MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, a_closing_that_stops_early_reports_stopped_on_an_object)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(90ms, ObjectDetection::DetectedWhileClosing)), MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, an_opening_that_stops_early_reports_stopped_on_an_object)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(90ms, ObjectDetection::DetectedWhileOpening)), MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, it_keeps_waiting_until_the_gripper_echoes_the_request)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::AtRequestedPosition, kOtherRequest)));
   expectWait(tracker.observe(exchangeAt(500ms, ObjectDetection::AtRequestedPosition, kOtherRequest)));
   expectWait(tracker.observe(exchangeAt(900ms, ObjectDetection::Moving, kOtherRequest)));
}

TEST_F(TestMotionTracker, it_times_out_when_the_echo_never_arrives)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(9s, ObjectDetection::AtRequestedPosition, kOtherRequest)));
   expectDone(tracker.observe(exchangeAt(10s, ObjectDetection::AtRequestedPosition, kOtherRequest)),
              MotionOutcome::TimedOut);
}

TEST_F(TestMotionTracker, it_times_out_when_the_fingers_never_stop)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));
   expectWait(tracker.observe(exchangeAt(9s, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(10s, ObjectDetection::Moving)), MotionOutcome::TimedOut);
}

TEST_F(TestMotionTracker, the_time_spent_waiting_for_the_echo_counts_in_the_timeout)
{
   MotionTracker tracker = makeTracker(10s);
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::AtRequestedPosition, kOtherRequest)));
   expectWait(tracker.observe(exchangeAt(8s, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(11s, ObjectDetection::AtRequestedPosition)), MotionOutcome::TimedOut);
}

TEST_F(TestMotionTracker, the_timeout_cuts_the_start_window)
{
   MotionTracker tracker = makeTracker(8s + 100ms);
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(8s, ObjectDetection::AtRequestedPosition)));
   expectDone(tracker.observe(exchangeAt(8s + 150ms, ObjectDetection::AtRequestedPosition)), MotionOutcome::TimedOut);
}

TEST_F(TestMotionTracker, a_stale_stop_inside_the_start_window_is_not_trusted)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::AtRequestedPosition)));
   expectWait(tracker.observe(exchangeAt(1s + 50ms, ObjectDetection::AtRequestedPosition)));
   expectWait(tracker.observe(exchangeAt(1s + 80ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(1s + 300ms, ObjectDetection::DetectedWhileClosing)),
              MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, a_not_moving_status_one_start_window_after_the_echo_is_the_stop)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::AtRequestedPosition)));
   expectWait(tracker.observe(exchangeAt(1s + kMotionStartWindow - 1ms, ObjectDetection::AtRequestedPosition)));
   expectDone(tracker.observe(exchangeAt(1s + kMotionStartWindow, ObjectDetection::AtRequestedPosition)),
              MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, a_motion_slow_to_start_is_followed_to_its_stop)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::AtRequestedPosition)));
   expectWait(tracker.observe(exchangeAt(1s + 150ms, ObjectDetection::Moving)));
   expectWait(tracker.observe(exchangeAt(1s + 400ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(1s + 500ms, ObjectDetection::AtRequestedPosition)), MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, a_status_that_is_still_not_moving_after_the_start_window_is_the_stop)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::AtRequestedPosition)));
   expectWait(tracker.observe(exchangeAt(1s + 150ms, ObjectDetection::AtRequestedPosition)));
   expectDone(tracker.observe(exchangeAt(1s + 250ms, ObjectDetection::AtRequestedPosition)), MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, a_stop_on_an_object_after_the_start_window_is_trusted_as_it_is)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   expectWait(tracker.observe(exchangeAt(1s, ObjectDetection::DetectedWhileClosing)));
   expectDone(tracker.observe(exchangeAt(1s + 250ms, ObjectDetection::DetectedWhileClosing)),
              MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, a_stopped_gripper_at_the_request_is_first_sent_the_command_with_go_to_cleared)
{
   for(const ObjectDetection detection : {ObjectDetection::DetectedWhileOpening,
                                          ObjectDetection::DetectedWhileClosing,
                                          ObjectDetection::AtRequestedPosition})
   {
      SCOPED_TRACE(static_cast<int>(detection));
      MotionTracker tracker = makeTracker();

      const MotionTracker::Step step = tracker.start(echoingTheRequest(detection), ConnectionState::Operational);

      ASSERT_EQ(step.kind, Kind::Send);
      EXPECT_EQ(step.command, withoutGoTo(moveCommand()));
   }
}

TEST_F(TestMotionTracker, the_restart_sends_the_whole_command_once_the_gripper_shows_go_to_cleared)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);

   expectWait(tracker.observe(carryingTheGoToClearedCommandAt(10ms, ObjectDetection::DetectedWhileClosing)));
   expectWait(tracker.observe(carryingTheGoToClearedCommandAt(20ms, ObjectDetection::DetectedWhileClosing)));
   const MotionTracker::Step step = tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   ASSERT_EQ(step.kind, Kind::Send);
   EXPECT_EQ(step.command, moveCommand());
}

TEST_F(TestMotionTracker, the_restarted_motion_is_followed_to_its_stop)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   expectWait(tracker.observe(exchangeAt(40ms, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)));
   expectWait(tracker.observe(exchangeAt(50ms, ObjectDetection::Moving)));
   expectWait(tracker.observe(exchangeAt(80ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(120ms, ObjectDetection::DetectedWhileClosing)),
              MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, the_restart_waits_for_go_to_to_be_echoed_as_set)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   expectWait(tracker.observe(exchangeAt(70ms, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)));
   expectWait(tracker.observe(exchangeAt(470ms, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)));
}

TEST_F(TestMotionTracker, the_restart_waits_for_the_position_echo_as_well_as_go_to)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   expectWait(tracker.observe(exchangeAt(50ms, ObjectDetection::DetectedWhileClosing, kOtherRequest, GoTo::Set)));
   expectWait(tracker.observe(
      exchangeAt(50ms + kMotionStartWindow, ObjectDetection::DetectedWhileClosing, kOtherRequest, GoTo::Set)));
   expectWait(tracker.observe(exchangeAt(400ms, ObjectDetection::DetectedWhileClosing)));
   expectDone(tracker.observe(exchangeAt(400ms + kMotionStartWindow, ObjectDetection::DetectedWhileClosing)),
              MotionOutcome::StoppedOnObject);
}

TEST_F(TestMotionTracker, the_stale_stop_after_the_restart_is_not_trusted_inside_the_start_window)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   expectWait(tracker.observe(exchangeAt(50ms, ObjectDetection::DetectedWhileClosing)));
   expectWait(tracker.observe(exchangeAt(100ms, ObjectDetection::DetectedWhileClosing)));
   expectWait(tracker.observe(exchangeAt(120ms, ObjectDetection::Moving)));
   expectDone(tracker.observe(exchangeAt(400ms, ObjectDetection::AtRequestedPosition)), MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, a_request_different_from_the_echo_is_sent_once)
{
   MotionTracker tracker = makeTracker();
   StampedExchange latest = echoingTheRequest();
   latest.status.positionRequestEcho = kOtherRequest;

   const MotionTracker::Step step = tracker.start(latest, ConnectionState::Operational);

   ASSERT_EQ(step.kind, Kind::Send);
   EXPECT_EQ(step.command, moveCommand());
   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving, kOtherRequest)));
   expectWait(tracker.observe(exchangeAt(20ms, ObjectDetection::Moving)));
}

TEST_F(TestMotionTracker, a_request_equal_to_the_echo_while_moving_is_sent_once)
{
   MotionTracker tracker = makeTracker();

   const MotionTracker::Step step =
      tracker.start(echoingTheRequest(ObjectDetection::Moving), ConnectionState::Operational);

   ASSERT_EQ(step.kind, Kind::Send);
   EXPECT_EQ(step.command, moveCommand());
   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));
}

TEST_F(TestMotionTracker, a_request_equal_to_the_echo_with_go_to_already_cleared_is_sent_once)
{
   MotionTracker tracker = makeTracker();

   const MotionTracker::Step step =
      tracker.start(echoingTheRequest(ObjectDetection::DetectedWhileClosing, GoTo::Cleared),
                    ConnectionState::Operational);

   ASSERT_EQ(step.kind, Kind::Send);
   EXPECT_EQ(step.command, moveCommand());
   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)));
}

TEST_F(TestMotionTracker, the_deadline_cuts_a_restart_whose_go_to_never_clears)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);

   expectWait(tracker.observe(carryingTheGoToClearedCommandAt(9s, ObjectDetection::DetectedWhileClosing)));
   expectDone(tracker.observe(carryingTheGoToClearedCommandAt(10s, ObjectDetection::DetectedWhileClosing)),
              MotionOutcome::TimedOut);
}

TEST_F(TestMotionTracker, an_exchange_at_the_deadline_during_the_restart_puts_the_full_command_back_in_force)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);

   const MotionTracker::Step step =
      tracker.observe(carryingTheGoToClearedCommandAt(10s, ObjectDetection::DetectedWhileClosing));

   expectDone(step, MotionOutcome::TimedOut);
   EXPECT_EQ(step.command, moveCommand());
}

TEST_F(TestMotionTracker,
       an_exchange_carrying_an_older_command_at_the_deadline_during_the_restart_puts_the_full_command_back_in_force)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   StampedExchange stale = exchangeAt(10s, ObjectDetection::DetectedWhileClosing);
   stale.command = GripperCommand::defaults();

   const MotionTracker::Step step = tracker.observe(stale);

   expectDone(step, MotionOutcome::TimedOut);
   EXPECT_EQ(step.command, moveCommand());
}

TEST_F(TestMotionTracker, no_exchange_before_the_deadline_during_the_restart_puts_the_full_command_back_in_force)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);

   const MotionTracker::Step step = tracker.timedOut();

   expectDone(step, MotionOutcome::TimedOut);
   EXPECT_EQ(step.command, moveCommand());
}

TEST_F(TestMotionTracker, an_exchange_at_the_deadline_while_awaiting_the_stop_restores_nothing)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);
   expectWait(tracker.observe(exchangeAt(10ms, ObjectDetection::Moving)));

   const MotionTracker::Step step = tracker.observe(exchangeAt(10s, ObjectDetection::Moving));

   expectDone(step, MotionOutcome::TimedOut);
   EXPECT_FALSE(step.command.has_value());
}

TEST_F(TestMotionTracker, no_exchange_before_the_deadline_outside_the_restart_restores_nothing)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);

   const MotionTracker::Step step = tracker.timedOut();

   expectDone(step, MotionOutcome::TimedOut);
   EXPECT_FALSE(step.command.has_value());
}

TEST_F(TestMotionTracker, an_exchange_carrying_an_older_command_is_ignored_even_when_it_shows_a_motion)
{
   MotionTracker tracker = makeTracker();
   (void)begin(tracker);
   StampedExchange stale = exchangeAt(1s, ObjectDetection::Moving);
   stale.command = GripperCommand::defaults();

   expectWait(tracker.observe(stale));
   expectWait(tracker.observe(exchangeAt(1s + 10ms, ObjectDetection::AtRequestedPosition)));
   expectDone(tracker.observe(exchangeAt(1s + 10ms + kMotionStartWindow, ObjectDetection::AtRequestedPosition)),
              MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, an_exchange_carrying_an_older_command_is_ignored_during_the_restart)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));
   StampedExchange stale = carryingTheGoToClearedCommandAt(50ms, ObjectDetection::Moving);

   expectWait(tracker.observe(stale));
   expectWait(tracker.observe(exchangeAt(60ms, ObjectDetection::AtRequestedPosition)));
   expectDone(tracker.observe(exchangeAt(60ms + kMotionStartWindow, ObjectDetection::AtRequestedPosition)),
              MotionOutcome::Reached);
}

TEST_F(TestMotionTracker, the_deadline_cuts_a_restart_whose_go_to_echo_never_comes)
{
   MotionTracker tracker = makeTracker();
   (void)tracker.start(echoingTheRequest(), ConnectionState::Operational);
   (void)tracker.observe(restartAcknowledgedAt(30ms, ObjectDetection::DetectedWhileClosing));

   expectWait(tracker.observe(exchangeAt(9s, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)));
   expectDone(tracker.observe(exchangeAt(10s, ObjectDetection::DetectedWhileClosing, kRequest, GoTo::Cleared)),
              MotionOutcome::TimedOut);
}
} // namespace
} // namespace Robotiq::detail
