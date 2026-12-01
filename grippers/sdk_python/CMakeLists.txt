cmake_minimum_required(VERSION 3.26)
project(robotiq_grippers_python LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# The SDK links in statically: the wheel is one file per OS and architecture.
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
  src/module.cpp
  src/connection_config.cpp
  src/gripper.cpp
  src/activation_result.cpp
  src/connection_state.cpp
  src/device_profile.cpp
  src/exceptions.cpp
  src/motion_outcome.cpp
  src/fault_status.cpp
  src/status.cpp
  src/control.cpp
  src/gripper_factory.cpp
)
target_link_libraries(_core PRIVATE Robotiq::grippers)
install(TARGETS _core LIBRARY DESTINATION robotiq_grippers)
