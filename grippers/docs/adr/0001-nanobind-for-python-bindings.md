# 1. nanobind for the Python bindings of the grippers SDK

Status: accepted

## Context

A Python MCP server for the grippers needs to call the SDK, which is C++,
without a second implementation of what it does, and the result has to install
with one `pip install` on Linux, Windows and macOS.

## Decision

- **nanobind** generates the module. It is small, handles `std::unique_ptr`,
  `std::chrono` and `std::optional` directly, and builds against the stable
  ABI, so one `abi3` wheel per operating system and architecture serves every
  Python from 3.12.
- **scikit-build-core** builds the wheel. `grippers/sdk_python/CMakeLists.txt`
  adds the SDK with `add_subdirectory`, from `../sdk_cpp` in the repository and
  from the staged copy in an sdist, and links it statically, so a wheel is one
  compiled file. The version is read from the repository's `VERSION` file.
- **A small build backend stages the sources.** The project needs files outside
  its folder (the SDK, `cmake/`, `common/`, `VERSION`, the licences), and
  scikit-build-core cannot reach outside the project. `_backend/stage_backend.py`
  copies those next to the project (the files git tracks) and
  builds from the copy, so an sdist carries everything and a wheel built from it
  matches one built from the repository. The licence texts come from their
  sources at build time (the SDK's `LICENSE`, nanomodbus's, and nanobind's and
  robin-map's from the installed nanobind), so nothing is copied into the
  repository to drift. Editable installs are not supported.
- **No code generator.** One binding file per group of closely related SDK
  headers (the exceptions, and the connection settings, each share one), written
  by hand. A binding holds no logic and invents no default: the only defaults are
  the timeouts, which are the SDK's own constants (`kDefaultMotionTimeout`,
  `kDefaultActivationTimeout`), and the default `ConnectionConfig` of
  `make_fake_gripper`, which is the C++ type's own. The `logger` argument of the
  constructors is not exposed: the SDK's default logger is used.
- **The control functions are internal to the SDK.** The bindings bind
  `Robotiq::detail::moveTo`, `open`, `close`, `getState` and `getHealth`
  (`Robotiq/detail/control.hpp`), which the SDK may change in any release until
  its public control API is designed. The parity check scans those headers along
  with the public ones, so a change is a compile or parity failure in the same
  repository, whose version the wheel follows.
- **The package is provisional as a whole.** It is the surface one consumer, the
  MCP server, needs, not the Python API of the SDK, and its control functions
  are the ones the public control API will replace. The MCP server's tools are
  the stable contract: the server is the one place that adapts when this package
  changes, and it pins the exact wheel version, since the release preflight
  ignores `Robotiq/detail/`. The wheel is not published to a public index while
  its control functions are the `Robotiq::detail` ones, because a wheel published
  under the repository's `VERSION` would commit the project to them. A change to
  the signature of one of them is mirrored in the bindings by hand. `speed` and
  `effort` are both `double`, the Python names come from `nb::arg`, and the fake
  gripper ignores both, so a test reads the declared order of `speed`, `effort`
  and `timeout` from `Robotiq/detail/control.hpp` and fails when it moves.
- **The GIL is released** around every call that blocks (constructor,
  `activate`, `make_fake_gripper`, and the motion and recovery functions), so a
  ten-second move does not freeze the other threads of the MCP server.
  Destruction is the exception: nanobind destroys a `Gripper` with the GIL held,
  and the exchange thread's shutdown waits up to one exchange period (1.7 s
  measured at 0.5 Hz, up to 10 s at the 0.1 Hz floor) plus an exchange in flight,
  which on a dead link takes up to the serial timeout. The SDK has no way to
  disconnect a `Gripper`, so there is nothing to bind instead.
- **One commander per `Gripper`.** The SDK allows a single thread to command a
  gripper. Releasing the GIL makes two Python threads able to call into the same
  `Gripper` at once; serialising them is the caller's job, not the bindings'. A
  model can issue parallel tool calls, so the MCP server must serialise the calls
  it makes to one gripper. A `Gripper` must not be used in a process forked after
  it was created.
- **Python names mirror the C++ ones in snake_case** (`moveTo` is `move_to`,
  `recoverFromFault` is `recover_from_fault`), and `std::chrono` durations are
  `datetime.timedelta`. A C++ enum value called `None` is `None_` in Python, since
  `None` is a keyword there.
- **`open` and `close` are public but not in `__all__`.** They are imported with
  `as` so that type checkers treat them as exported, and left out of `__all__` so
  that `from robotiq_grippers import *` does not shadow the builtin `open`.
- **The motion functions take their options as keywords.** After the profile,
  `speed`, `effort` and `timeout` are keyword-only, so the plain numbers
  cannot be swapped by position. `speed` and `effort` are required, as in C++: a
  caller that leaves them out gets a `TypeError`, not a motion, and the MCP server
  owns any convenience default next to its caps. Limits on speed and force are
  the server's to enforce, because a library default cannot be independent of the
  AI model's output.
- **`TimedOut` means the call stopped waiting, not that the motion was cancelled.**
  The request stays in force: the fingers may still move afterwards, for example
  when a lost link comes back, and another command replaces it. A timeout of
  zero or less still sends the request and returns `TimedOut` at once, so the
  fingers move although the call reports a timeout, and the SDK has no stop
  call.
- **`NotReady` means nothing was sent.** The link is not operational, the
  activation is not complete, or a major gripper or controller fault is latched;
  `get_health` tells which.
- **The SDK exceptions become Python exceptions**: `DriverException` and
  `SerialIOException`, both under a common `GripperError`.
- **Every fault code has a member.** nanobind raises `ValueError` for an enum
  value it has no member for, and the SDK reports a code it does not recognise as
  a major fault, so reading a fault must never raise. The codes the manual leaves
  undefined are `Reserved1`, `Reserved2`, ... members, provisional until C++ names
  them.
- **The stub is generated and checked.** `robotiq_grippers/_core.pyi` comes from
  `python -m nanobind.stubgen -m robotiq_grippers._core -P` (the `-P` keeps the
  `None_` members, which the generator treats as private), and CI regenerates it
  and compares it with the committed file.
- **A parity check keeps the bindings complete.** `tools/check_parity.py` lists
  the public functions of the SDK headers and fails in CI when one has neither
  a binding nor an entry in `tools/not_exposed.txt`. It identifies a function
  by its class and its name and compares no signatures.

## Consequences

- A new public C++ function forces a decision in the same change: bind it, or
  say in `not_exposed.txt` that it stays out.
- Every wheel holds the licence texts of the SDK and of what is linked into the
  module, as the licences of nanobind, robin-map and nanomodbus require for a
  binary, and declares them as `BSD-3-Clause AND MIT`. `tools/check_wheel.py`
  checks this, the stable-ABI module and the metadata in CI.
- Windows and macOS wheels and their publication are a separate, later step.
  The release preflight decides the version bump from the public headers only, so
  it must also watch `grippers/sdk_python/` (or the diff of `_core.pyi`) before a
  wheel is published: a change to `Robotiq/detail/` or to the Python API is
  invisible to it today.
- The process image (`getStatus`, `setCommand`, `waitForExchange`) is not
  exposed: Python gets the high-level control functions of the SDK instead.

## Alternatives considered

- **pybind11**: same model, larger binaries, and no stable-ABI wheels.
- **ctypes or cffi over a C layer**: needs a hand-written C API with its own
  error handling, which would be a third copy of the SDK's surface.
- **Rewriting the driver in Python**: a second implementation of the timing-
  sensitive exchange cycle.
