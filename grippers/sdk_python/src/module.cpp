#include "module.hpp"

NB_MODULE(_core, m)
{
   bindExceptions(m);
   bindActivationResult(m);
   bindConnectionState(m);
   bindConnectionConfig(m);
   bindDeviceProfile(m);
   bindMotionOutcome(m);
   bindFaultStatus(m);
   bindStatus(m);
   bindGripper(m);
   bindGripperFactory(m);
   bindControl(m);
}
