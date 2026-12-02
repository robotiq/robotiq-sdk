// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <gtest/gtest.h>

#include <chrono>
#include <cstdint>

#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/command.hpp>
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

class TestMotionTracker : public ::testing::Test
{
protected:
   MotionTracker::Step begin(MotionTracker& tracker) { return tracker.start(); }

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
} // namespace
} // namespace Robotiq::detail
