# 2. Ship the compiled bindings inside the MCP server's wheel

Status: accepted

## Context

The MCP server (`grippers/mcp`) calls the SDK through the nanobind bindings of
[ADR 1](0001-nanobind-for-python-bindings.md). They bind the SDK's internal
`Robotiq::detail` control functions, which the public control API will replace,
and today the server is their only user.

A user of the server should not need a C++ toolchain, so the compiled module has
to reach them in a wheel. Until now it was a package of its own,
`robotiq-grippers`, that the server pinned to its exact version. Publishing that
package would put on a public index something nobody is meant to use, whose names
follow `detail/`, under the name the SDK's real Python API will want, and a
published version cannot be replaced. Waiting for the public control API would
hold back the first release of the server.

## Decision

- **The first release publishes `robotiq-mcp` only.** Its wheel carries the
  compiled module as a private module of the server, `robotiq_mcp._core`. The
  server imports it from there; nothing else is meant to.
- **`robotiq-mcp` is the per-platform wheel.** One `abi3` wheel (`cp312`) per
  operating system and architecture: Linux x86_64, Windows x86_64, macOS arm64 and
  x86_64. Its sdist carries the SDK sources, so a platform without a wheel builds
  the module there, with a C++ toolchain.
- **The sources of the module live in `grippers/mcp/bindings/`** and are built by
  the server's own `pyproject.toml`, with the staging backend of ADR 1. The version
  is the repository's `VERSION`, as for every package of the repository.
- **`robotiq-grippers` is not published.** The name is kept for the Python API of
  the SDK, published when it is built on the public control API. The server can
  then depend on it and drop its private module.

## Consequences

- Nothing has to be labelled provisional, pinned exactly or explained in the
  release notes: the module is not an API, it changes with the server, and the
  server's tools stay the contract. The exact pin of the bindings, the release
  scripts' handling of it and the Dependabot exception for it go away.
- The server is no longer a pure-Python wheel. `uvx robotiq-mcp` takes a wheel on
  the four platforms above; anywhere else it builds from the sdist and needs a
  compiler, as the bindings did before.
- The server and the module share one build, so a change to `Robotiq::detail`
  that breaks the module breaks the server's build, in the same repository.
- A Windows wheel carries the C++ runtime (`robotiq_mcp.libs/msvcp140*.dll`), which
  a PC without the Visual C++ Redistributable does not have.
- The decisions of ADR 1 about how the module is written and checked stand. What
  changes is where it lives and how it ships.

## Alternatives considered

- **Publish the bindings as `robotiq-grippers`, labelled provisional, with the
  server pinning the exact version.** The package index would offer a package that
  no one is meant to use, under a name the real API needs, and a version cannot be
  replaced. A pre-release version number would not help: the version would stop
  following `VERSION` and installers hide pre-releases.
- **Wait for the public control API.** Until it exists, the server could be
  installed only by users who can build C++.
- **Keep the sources in `grippers/sdk_python` and build them into the server's
  wheel.** Two folders for one build, and `sdk_python` would keep naming a Python
  SDK that does not exist.
