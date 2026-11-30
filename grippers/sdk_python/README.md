# robotiq-grippers

Python bindings of the Robotiq grippers SDK (`grippers/sdk_cpp`), built with
nanobind. Import name: `robotiq_grippers`.

```
pip install ./grippers/sdk_python
pytest grippers/sdk_python/tests
python3 grippers/sdk_python/tools/check_parity.py
python3 grippers/sdk_python/tools/check_wheel.py dist/*.whl
```

The sources outside this folder are staged into the build by
`_backend/stage_backend.py`, so an sdist is self-contained; editable installs are
not supported.

The bindings carry no logic of their own. `tools/check_parity.py` fails when a
public C++ function has neither a binding in `src/` nor an entry in
`tools/not_exposed.txt`.
