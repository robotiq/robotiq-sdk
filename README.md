# Robotiq SDK

> [!IMPORTANT]
> **Came from `tactile_sensors`? The TSF-85 tactile sensor's install and quickstart instructions are in [tsf/](tsf/README.md).**
>
> This repository was `github.com/robotiq/tactile_sensors`, and the old URL redirects here. Existing clones keep working; update their remote with `git remote set-url origin https://github.com/robotiq/robotiq-sdk.git`.

Public SDKs, quickstart tools and firmware utilities for Robotiq products, one folder per product.

> **Moved from `Robotiq/grippers`:** the grippers C++ SDK now lives in [grippers/](grippers/), with its full history. [Robotiq/grippers](https://github.com/Robotiq/grippers) no longer changes; its tags and pinned commits keep working.

| Folder | Product | Status |
|--------|---------|--------|
| [tsf/](tsf/) | TSF-85 tactile sensor: C++ SDK, Python quick-connect and web viewer, firmware flashing tool, device setup utilities | available |
| [grippers/](grippers/) | 2F-85, 2F-140, Hand-E, Hand-E 100 and Hand-E C10 grippers: C++ SDK, for Linux, Windows, macOS and freestanding/RTOS targets; an [MCP server](grippers/mcp/) for Claude Code and Codex, for the 2F-85 and 2F-140, with its own compiled [bindings](grippers/mcp/bindings/) of the SDK | available |

Each product folder has its own README with requirements, build steps and quickstart commands.

Code the C++ SDKs share, such as the serial transport, lives in [common/](common/). It is internal: each SDK compiles it into its own library, and it is neither installed nor part of any SDK's API.

To work on every C++ SDK at once, open [dev/CMakeLists.txt](dev/CMakeLists.txt) in your IDE with its `ide` preset. It is a developer convenience only: each SDK still builds on its own.

## C++ toolchain

The C++ SDKs share one floor: CMake 3.16 and a C++17 compiler, which on Linux means GCC 9 or Clang 9 or newer; Apple Clang on macOS; MSVC 2017 (Visual Studio 2017) or newer on Windows.

## Realtime paths

Communication with a device is a realtime path: an exchange loop, the reception of a stream. Nothing on such a path allocates memory: no `new`, no container or `std::string` built or grown, no `std::function` built, no exception thrown in normal operation. Memory is reserved at start-up or given by the caller, so an interface used on such a path takes the caller's buffer instead of returning or taking a container.

## Versioning

The whole repository shares one version, kept in the [VERSION](VERSION) file. Every SDK's CMake project reads it, and each release tags the repository as `vX.Y.Z`. The first robotiq-sdk release is 3.0.0, above every earlier tag of the TSF-85 and grippers repositories.

Versions follow [semantic versioning](https://semver.org): a patch release fixes bugs, and a minor release adds API to any SDK. A breaking change to a documented API is deprecated first, and lands only in a planned major release of the whole repository, so users move up a major version rarely. What counts as the documented API is defined in each product's README.

The grippers CMake package keeps `SameMajorVersion` compatibility: `find_package(grippers 3)` accepts every 3.x release.

## License

This repository is licensed under the BSD 3-Clause License. See [LICENSE](LICENSE) for details. The grippers SDK's [license](grippers/LICENSE) is the same, with an additional copyright notice.

**Exception:** `tsf/firmware/bootloader_host.py` is a derivative of
[cyrozap/Cypress-HID-Bootloader-Host](https://github.com/cyrozap/Cypress-HID-Bootloader-Host)
and is licensed under the GNU General Public License v3.0, not BSD-3-Clause. See
[tsf/firmware/LICENSE](tsf/firmware/LICENSE). It is a standalone firmware-flashing tool;
the SDKs and other components neither import nor link it.
