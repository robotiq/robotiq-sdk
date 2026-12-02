// Copyright (c) 2026 Robotiq, Inc.
//
// Licensed under the BSD-3-Clause license; see LICENSE for details.

#include <Robotiq/detail/control.hpp>

#include <chrono>
#include <cstdint>
#include <optional>

#include <Robotiq/gripper.hpp>
#include <Robotiq/gripper/command.hpp>
#include <Robotiq/gripper/connection_state.hpp>
#include <Robotiq/gripper/device_profile.hpp>
#include <Robotiq/gripper/fault_status.hpp>
#include <Robotiq/gripper/stamped_exchange.hpp>
#include <Robotiq/gripper/status.hpp>
#include <Robotiq/gripper/units.hpp>
#include <Robotiq/gripper/wait.hpp>

#include "motion_tracker.hpp"

namespace Robotiq::detail {
namespace {
std::optional<GripperCommand> motionCommand(const Gripper& gripper,
                                            double openingMetres,
                                            const DeviceProfile& profile,
                                            double speedMetresPerSecond,
                                            double effort)
{
   const std::optional<uint8_t> position = units::openingToRegister(openingMetres, profile);
   const std::optional<uint8_t> speed = units::speedToRegister(speedMetresPerSecond, profile);
   const std::optional<uint8_t> force = units::effortToRegister(effort);
   if(!position || !speed || !force)
   {
      return std::nullopt;
   }

   GripperCommand command = gripper.getCommand();
   command.action.set(ActionRequestBit::GoTo, true);
   command.positionRequest = *position;
   command.speed = *speed;
   command.force = *force;
   return command;
}
} // namespace

MotionResult moveTo(Gripper& gripper,
                    double openingMetres,
                    const DeviceProfile& profile,
                    double speedMetresPerSecond,
                    double effort,
                    std::chrono::milliseconds timeout)
{
   const std::optional<GripperCommand> command =
      motionCommand(gripper, openingMetres, profile, speedMetresPerSecond, effort);
   if(!command)
   {
      return {MotionOutcome::NotSent, gripper.getStatus()};
   }

   const auto deadline = deadlineAfter(timeout);
   MotionTracker tracker(*command, deadline);
   const StampedExchange latest = gripper.getMostRecentStampedExchange();
   MotionTracker::Step step = tracker.start(latest, gripper.connectionState());
   uint64_t lastExchangeCount = latest.metadata.exchangeCount;
   GripperStatus status = latest.status;
   while(step.kind != MotionTracker::Step::Kind::Done)
   {
      if(step.kind == MotionTracker::Step::Kind::Send)
      {
         gripper.setCommand(*step.command);
      }

      const std::optional<StampedExchange> exchange =
         gripper.waitForExchangeCount(lastExchangeCount + 1, remainingUntil(deadline));
      if(!exchange)
      {
         step = tracker.timedOut();
         status = gripper.getStatus();
         break;
      }

      lastExchangeCount = exchange->metadata.exchangeCount;
      status = exchange->status;
      step = tracker.observe(*exchange);
   }

   if(const std::optional<GripperCommand>& commandToRestore = step.command)
   {
      gripper.setCommand(*commandToRestore);
   }
   return {*step.outcome, status};
}

MotionResult open(Gripper& gripper,
                  const DeviceProfile& profile,
                  double speedMetresPerSecond,
                  double effort,
                  std::chrono::milliseconds timeout)
{
   return moveTo(gripper, profile.maxOpening, profile, speedMetresPerSecond, effort, timeout);
}

MotionResult close(Gripper& gripper,
                   const DeviceProfile& profile,
                   double speedMetresPerSecond,
                   double effort,
                   std::chrono::milliseconds timeout)
{
   return moveTo(gripper, profile.minOpening, profile, speedMetresPerSecond, effort, timeout);
}

State getState(const Gripper& gripper, const DeviceProfile& profile)
{
   const GripperStatus status = gripper.getStatus();
   return {units::openingFromRegister(status.position, profile), status.gripperStatus.objectDetection()};
}

Health getHealth(const Gripper& gripper)
{
   const GripperStatus status = gripper.getStatus();
   const Readiness readiness = readinessOf(status, gripper.connectionState());
   return {readiness.reachable, readiness.active, status.faultStatus, readiness.majorGripperFault};
}

} // namespace Robotiq::detail
