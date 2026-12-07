cmake_minimum_required(VERSION 3.26)
project(robotiq_mcp_core LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# The SDK links in statically: the module is one file per OS and architecture.
set(BUILD_SHARED_LIBS OFF)
set(GRIPPERS_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(GRIPPERS_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/grippers/sdk_cpp)
  add_subdirectory(grippers/sdk_cpp grippers_sdk EXCLUDE_FROM_ALL)
else()
  add_subdirectory(../sdk_cpp grippers_sdk EXCLUDE_FROM_ALL)
endif()

find_package(Python 3.12 COMPONENTS Interpreter Development.Module Development.SABIModule REQUIRED)
find_package(nanobind CONFIG REQUIRED)

nanobind_add_module(_core STABLE_ABI NB_STATIC
  bindings/src/module.cpp
  bindings/src/connection_config.cpp
  bindings/src/gripper.cpp
  bindings/src/activation_result.cpp
  bindings/src/connection_state.cpp
  bindings/src/device_profile.cpp
  bindings/src/exceptions.cpp
  bindings/src/motion_outcome.cpp
  bindings/src/fault_status.cpp
  bindings/src/status.cpp
  bindings/src/control.cpp
  bindings/src/gripper_factory.cpp
)
target_link_libraries(_core PRIVATE Robotiq::grippers)
install(TARGETS _core LIBRARY DESTINATION robotiq_mcp)
