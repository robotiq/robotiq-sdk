# bindings

The compiled module of the Robotiq MCP server: nanobind bindings of the
grippers SDK (`grippers/sdk_cpp`), built into the server's wheel and imported as
`robotiq_mcp._core`. They are private to the server: not the Python API of the
SDK, and not published on their own
([ADR 2](../../docs/adr/0002-ship-the-bindings-inside-the-mcp-wheel.md)).

- Their control functions (`move_to`, `open`, `close`, `get_state`, `get_health`,
  `describe_faults` and their four result types) bind the SDK's internal
  `Robotiq::detail` functions, which the public control API will replace. When
  it does, the bindings will be redone on it, and the names, arguments and
  result types of these functions will change.
- The public register-level API (`setCommand`, `getCommand`, `getStatus`,
  `getMostRecentStampedExchange`, the exchange waits and the unit conversions)
  is not bound yet.

Run from the repository root:

```
pip install ./grippers/mcp
pytest grippers/mcp/bindings/tests
python3 grippers/mcp/tools/check_parity.py
python -m build --outdir dist ./grippers/mcp
python3 grippers/mcp/tools/check_wheel.py dist/*.whl
python -m nanobind.stubgen -m robotiq_mcp._core -P -q -o grippers/mcp/robotiq_mcp/_core.pyi
```

The last command regenerates the committed stubs, which CI compares with a
fresh generation; run it after changing a binding or a docstring, with the
nanobind version pinned in `pyproject.toml`.

The sources outside the `grippers/mcp` folder are staged into the build by
`_backend/stage_backend.py`, so an sdist is self-contained. Inside a git
checkout, only the files git tracks are staged: `git add` a new source file
before building a wheel.

For development, `uv run --directory grippers/mcp robotiq-mcp`,
`uv sync --directory grippers/mcp` and `pip install -e ./grippers/mcp` install
the server editable: the backend builds the module, leaves it next to
`robotiq_mcp/` (git ignores it) and installs a `.pth` file, so a change to a
Python file shows at once. After a change to a C++ source, to the SDK or to
`VERSION`, `uv` rebuilds on the next run (about a minute); with `pip`, run the
install again.
The `.pth` file puts the whole `grippers/mcp` folder on the path, so `tests`, `tools`,
`bindings` and `_backend` also import as top-level names in that environment.
`uv` keeps the build it made, so when the module file is gone (`git clean -x`
deletes it) it does not rebuild, and the server fails to import
`robotiq_mcp._core`: run `uv run --directory grippers/mcp --reinstall-package
robotiq-mcp robotiq-mcp` once.

The bindings carry no logic of their own. `grippers/mcp/tools/check_parity.py`
fails when a public C++ function has neither a binding in
`grippers/mcp/bindings/src/` nor an entry in `grippers/mcp/tools/not_exposed.txt`.

The design decisions are in
[ADR 1](../../docs/adr/0001-nanobind-for-python-bindings.md) and
[ADR 2](../../docs/adr/0002-ship-the-bindings-inside-the-mcp-wheel.md).
