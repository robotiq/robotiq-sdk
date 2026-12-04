# robotiq-grippers

Python bindings of the Robotiq grippers SDK (`grippers/sdk_cpp`), built with
nanobind. Import name: `robotiq_grippers`.

**Provisional.** The package is not the Python API of the grippers SDK: it
covers what one consumer, the Robotiq MCP server, needs. Any name may change in
any release.

- Its control functions (`move_to`, `open`, `close`, `get_state`, `get_health`,
  `describe_faults` and their four result types) bind the SDK's internal
  `Robotiq::detail` functions, which the public control API will replace. When
  it does, the bindings will be redone on it, and the names, arguments and
  result types of these functions will change.
- The public register-level API (`setCommand`, `getCommand`, `getStatus`,
  `getMostRecentStampedExchange`, the exchange waits and the unit conversions)
  is not bound yet.
- From the first release that contains the MCP server, releases publish it to
  PyPI, so that the server installs without a C++ toolchain
  ([ADR 2](../docs/adr/0002-publish-the-provisional-bindings.md)). If you use it
  directly, pin the exact version.

Run from the repository root:

```
pip install ./grippers/sdk_python
pytest grippers/sdk_python/tests
python3 grippers/sdk_python/tools/check_parity.py
python -m build --outdir dist ./grippers/sdk_python
python3 grippers/sdk_python/tools/check_wheel.py dist/*.whl
python -m nanobind.stubgen -m robotiq_grippers._core -P -q -o grippers/sdk_python/robotiq_grippers/_core.pyi
```

The last command regenerates the committed stubs, which CI compares with a
fresh generation; run it after changing a binding or a docstring, with the
nanobind version pinned in `pyproject.toml`.

The sources outside this folder are staged into the build by
`_backend/stage_backend.py`, so an sdist is self-contained; editable installs are
not supported. Inside a git checkout, only the files git tracks are staged: `git add`
a new source file before building.

The bindings carry no logic of their own. `tools/check_parity.py` fails when a
public C++ function has neither a binding in `src/` nor an entry in
`tools/not_exposed.txt`.

The design decisions are in
[ADR 1](../docs/adr/0001-nanobind-for-python-bindings.md) and
[ADR 2](../docs/adr/0002-publish-the-provisional-bindings.md).
