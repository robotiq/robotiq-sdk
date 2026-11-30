#include "module.hpp"

NB_MODULE(_core, m)
{
   bindExceptions(m);
   bindActivationResult(m);
   bindConnectionState(m);
   bindConnectionConfig(m);
   bindDeviceProfile(m);
   bindGripper(m);
   bindGripperFactory(m);
}
