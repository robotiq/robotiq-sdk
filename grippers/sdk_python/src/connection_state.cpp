#include "module.hpp"

#include <Robotiq/gripper/connection_state.hpp>

void bindConnectionState(nb::module_& m)
{
   nb::enum_<Robotiq::ConnectionState>(m, "ConnectionState")
      .value("Disconnected", Robotiq::ConnectionState::Disconnected)
      .value("Connecting", Robotiq::ConnectionState::Connecting)
      .value("Operational", Robotiq::ConnectionState::Operational)
      .value("Faulted", Robotiq::ConnectionState::Faulted);
}
