// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include "motion_tracker.hpp"

#include <chrono>

#include <Robotiq/detail/motion_outcome.hpp>
#include <Robotiq/gripper/command.hpp>
#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/status.hpp>

namespace Robotiq::detail {
namespace {
MotionTracker::Step stoppedStep(const GripperStatus& status)
{
   const bool hasStoppedAtRequest = status.gripperStatus.objectDetection() == ObjectDetection::AtRequestedPosition;
   return MotionTracker::Step::done(hasStoppedAtRequest ? MotionOutcome::Reached : MotionOutcome::StoppedOnObject);
}
} // namespace

bool Readiness::canMove() const
{
   return reachable && active && !majorGripperFault && !majorControllerFault;
}

Readiness readinessOf(const GripperStatus& status, ConnectionState connectionState)
{
   return {connectionState == ConnectionState::Operational,
           status.gripperStatus.activationState() == ActivationState::Complete,
           severity(status.faultStatus.gripperFault()) == FaultSeverity::Major,
           severity(status.faultStatus.controllerFault()) == FaultSeverity::Major};
}

MotionTracker::Step MotionTracker::Step::send(const GripperCommand& command)
{
   return {Kind::Send, command, std::nullopt};
}

MotionTracker::Step MotionTracker::Step::wait()
{
   return {Kind::Wait, std::nullopt, std::nullopt};
}

MotionTracker::Step MotionTracker::Step::done(MotionOutcome outcome)
{
   return {Kind::Done, std::nullopt, outcome};
}

MotionTracker::Step MotionTracker::Step::done(MotionOutcome outcome, const GripperCommand& restore)
{
   return {Kind::Done, restore, outcome};
}

MotionTracker::MotionTracker(const GripperCommand& command, std::chrono::steady_clock::time_point deadline)
   : _requested(command)
   , _lastSent(command)
   , _deadline(deadline)
{
}

MotionTracker::Step MotionTracker::start(const StampedExchange& latest, ConnectionState connectionState)
{
   const GripperStatus& status = latest.status;
   const bool isReady = readinessOf(status, connectionState).canMove();
   if(!isReady)
   {
      return Step::done(MotionOutcome::NotReady);
   }

   const bool isRequestAlreadyEchoed = status.positionRequestEcho == _requested.positionRequest;
   const bool isStopped = status.gripperStatus.objectDetection() != ObjectDetection::Moving;
   const bool isLeftoverStop = isRequestAlreadyEchoed && isStopped && status.gripperStatus.goToEnabled();
   _lastSent = _requested;
   if(isLeftoverStop)
   {
      _lastSent.action.set(ActionRequestBit::GoTo, false);
      _phase = Phase::AwaitingGoToCleared;
   }
   return Step::send(_lastSent);
}

MotionTracker::Step MotionTracker::observe(const StampedExchange& exchange)
{
   if(exchange.metadata.timestamp >= _deadline)
   {
      return timedOut();
   }

   if(exchange.command != _lastSent)
   {
      return Step::wait();
   }

   switch(_phase)
   {
   case Phase::AwaitingGoToCleared:
      return observeGoToCleared(exchange);
   case Phase::AwaitingGoToSet:
      return observeGoToSet(exchange);
   case Phase::AwaitingEcho:
      return observeEcho(exchange);
   case Phase::AwaitingMotion:
      return observeMotion(exchange);
   case Phase::AwaitingStop:
      return observeStop(exchange);
   }
   return Step::wait();
}

MotionTracker::Step MotionTracker::timedOut()
{
   if(_phase == Phase::AwaitingGoToCleared)
   {
      return Step::done(MotionOutcome::TimedOut, _requested);
   }
   return Step::done(MotionOutcome::TimedOut);
}

MotionTracker::Step MotionTracker::observeGoToCleared(const StampedExchange& exchange)
{
   if(exchange.status.gripperStatus.goToEnabled())
   {
      return Step::wait();
   }
   _lastSent = _requested;
   _phase = Phase::AwaitingGoToSet;
   return Step::send(_lastSent);
}

MotionTracker::Step MotionTracker::observeGoToSet(const StampedExchange& exchange)
{
   const GripperStatus& status = exchange.status;
   if(status.positionRequestEcho != _requested.positionRequest || !status.gripperStatus.goToEnabled())
   {
      return Step::wait();
   }
   return beginMotionWatch(exchange);
}

MotionTracker::Step MotionTracker::observeEcho(const StampedExchange& exchange)
{
   if(exchange.status.positionRequestEcho != _requested.positionRequest)
   {
      return Step::wait();
   }
   return beginMotionWatch(exchange);
}

MotionTracker::Step MotionTracker::beginMotionWatch(const StampedExchange& exchange)
{
   _echoTime = exchange.metadata.timestamp;
   _phase = Phase::AwaitingMotion;
   return observeMotion(exchange);
}

MotionTracker::Step MotionTracker::observeMotion(const StampedExchange& exchange)
{
   const GripperStatus& status = exchange.status;
   if(status.gripperStatus.objectDetection() == ObjectDetection::Moving)
   {
      _phase = Phase::AwaitingStop;
      return Step::wait();
   }
   return exchange.metadata.timestamp - _echoTime >= kMotionStartWindow ? stoppedStep(status) : Step::wait();
}

MotionTracker::Step MotionTracker::observeStop(const StampedExchange& exchange)
{
   const GripperStatus& status = exchange.status;
   return status.gripperStatus.objectDetection() == ObjectDetection::Moving ? Step::wait() : stoppedStep(status);
}

} // namespace Robotiq::detail
