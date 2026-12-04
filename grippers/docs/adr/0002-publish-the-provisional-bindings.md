# 2. Publish the provisional Python bindings with the first release

Status: accepted

## Context

[ADR 1](0001-nanobind-for-python-bindings.md) first kept the wheel off public
indexes while its control functions are the `Robotiq::detail` ones, because a
wheel published under the repository's `VERSION` could look like a commitment to
them.
The MCP server needs these bindings, and until they are published it builds them
with CMake and a C++ toolchain, which a user of the server should not need.
Waiting for the SDK's public control API would hold back the first release of
the server.

## Decision

- **The first release that contains the MCP server publishes `robotiq-grippers`
  and `robotiq-mcp` to PyPI, and so does every release after it.** The bindings
  stay bound on `Robotiq::detail`: nothing in ADR 1 about what is bound changes.
- **The package stays provisional, and says so where a user reads it**: the Alpha
  development status, the description, the README and the docstrings. It promises
  nothing beyond the MCP server's tools. A name, an argument or a result type of
  the bindings may change in any release, minor or patch, and the release notes
  name the change. That is not a reason for a major version, because the bindings
  are not part of the documented API of the SDK.
- **The MCP server stays the stable contract.** It pins the exact version of
  `robotiq-grippers`, the same as its own, and is the one place that adapts when
  the bindings change. Someone who uses the bindings directly should pin the
  exact version too.
- **The bindings will be redone on the public control API when it exists**, in a
  release whose notes say that the names, arguments and result types change. No
  date is set.

## Consequences

- A version on PyPI cannot be replaced. A wrong wheel is yanked and fixed in the
  next version.
- The wheel links the SDK statically, so changing a `Robotiq::detail` function
  breaks no installed binary. What users can see and depend on is the Python
  surface, in `_core.pyi`.
- The version of the wheel is the repository's, so a minor or patch release can
  carry a changed Python API. The label tells users that, not the number.
- This decision replaced ADR 1's first rule, that the wheel is not published, and
  ADR 1 no longer states it. The rest of ADR 1 stands.
- How the wheels are built and uploaded is not part of this decision.

## Alternatives considered

- **Wait for the public control API**: the server could then be installed only by
  users who can build C++, for as long as the API takes.
- **A PEP 440 pre-release version for the wheel (for example `3.3.0a1`)**: it
  tells installers the same thing, but the version would no longer be the
  repository's `VERSION`, installers hide pre-releases unless asked, and the
  server's exact pin would have to follow it.
