# mcp/tools

Two checks keep the compiled bindings of the server in step with the SDK, and
the wheel that carries them fit to ship. Both use only the standard library, so
CI runs them with the runner's `python3`, each after its own tests (job
`python-bindings` in `.github/workflows/grippers.yml`, which runs from
`grippers/`). From the repository root, as in `../bindings/README.md`:

```sh
python3 grippers/mcp/tools/test_check_parity.py
python3 grippers/mcp/tools/check_parity.py
python3 grippers/mcp/tools/test_check_wheel.py
python3 grippers/mcp/tools/check_wheel.py dist/*.whl
```

`dist/` comes from `python -m build --outdir dist ./grippers/mcp`.
Building the wheel, running pytest and regenerating the stubs are in
`../bindings/README.md`.

## check_parity.py

Fails when a public C++ function has neither a binding in `bindings/src/*.cpp` nor an
entry in `not_exposed.txt`.

**What is read.** Every header under `sdk_cpp/include/Robotiq/` except
`detail/`, plus the `detail/` headers listed in `BOUND_DETAIL_HEADERS`: they
hold the control functions the bindings bind until a public control API
replaces them. A header added anywhere outside `detail/` is read without
touching the tool.

**What a function is.** `Class::name` for a member, `Class::Class` for a
constructor, the bare name for a free function. It is bound when a `.def`,
`.def_rw`, `.def_ro`, `.def_prop_rw`, `.def_prop_ro` or `.def_static` of its
snake_case name sits in the `nb::class_<Class>` statement, or in an `m.def` for
a free function; a constructor is bound by `nb::init`, a `"__init__"` def or
`nb::exception<Class>`. Comments and argument names do not count. A call
`helper(m, "name", ...)` of a helper listed in `BINDING_HELPERS` counts like
`m.def("name", ...)`: that is how the motion options are written once. A `raw` bound on another class does not bind
`FaultStatus::raw`. A class or an enum is found where its statement starts,
either `nb::class_<T>(...)` or `auto name = nb::class_<T>(...)` (and likewise
`nb::enum_<T>`, `nb::exception<T>`, or the `nanobind::` spelling). A `.def` the
check cannot place (bound through a variable, or a helper it was not taught) is
reported, never skipped.

**Enums.** The members of a bound enum must be the header's enumerators
(`None` is `None_`; `ReservedN` members stand for codes the header does not
name), and each `.value("N", E::N)` must pair a member with the enumerator of
its own name. A bound enum that no header declares fails.

**Unreadable input fails.** A header whose braces or parentheses do not balance
is refused by path, because the functions after the mismatch would not be read.
A preprocessor conditional (`#if`, `#ifdef`, `#ifndef`, `#elif`, `#else`,
`#endif`) in a `bindings/src/*.cpp` file is refused by file name, because the check
cannot tell which branch is compiled; the other preprocessor lines are skipped.

**What it does not check.** Signatures: an overload that is not bound is not
seen. Which function a binding calls: a function is matched by the Python name
of the binding, not by the C++ function it binds, so
`.def("activated", &GripperStatusFlags::goToEnabled)` and
`defMotion(m, "open", &detail::close, ...)` pass; only an enum member is paired
with its enumerator. Data members: only functions are required. The other
direction: nothing says a binding has a C++ counterpart. Which files CMake
compiles: every `bindings/src/*.cpp` is read as text.

### not_exposed.txt

One function per line, written as the check names it (`Class::name`,
`Class::Class`, or a bare free function); `#` starts a comment, and the group
comments say why. An entry must name a public function that is not bound: the
check fails on an entry whose function is bound (remove it when you bind the
function) and on one that names no function (renamed or removed).

## check_wheel.py

Fails when a wheel lacks something a published one needs: the `abi3` tag of the
Python that `wheel.py-api` names in `pyproject.toml` (the check follows a change
of that setting), a stable-ABI module (`_core.abi3.so` or `_core.pyd`), the server and the stubs of
the module, the licence texts of the SDK and of what is linked into the module, and the
metadata the package index and the plugin directory show. A `win_amd64` wheel
must also hold `robotiq_mcp.libs/msvcp140*.dll`: the module is built
against the dynamic C++ runtime, and `delvewheel` (the repair step of
cibuildwheel on Windows) copies the DLL into the wheel so that a PC without the
Visual C++ Redistributable can import it. Alone it does not check the platform
tag: a plain Linux build is tagged `linux_x86_64`, which a package index
rejects, and `--platforms` below is what names the tags to expect.

`--platforms "TAG TAG"` checks the set of wheels that a build of
`.github/workflows/publish.yml` must have made: one wheel for each platform tag
(shell patterns, such as `manylinux_*_x86_64`) and no other, each carrying the
`abi3` tag. When the set is wrong the check says so and stops, without opening
the wheels. `--python-tag` prints the Python that `wheel.py-api` names (for
example `cp312`), which the workflow gives cibuildwheel to build for, so that
Python is written in `pyproject.toml` only.

`--release X.Y.Z` checks the files that are about to be published, the sdist
and the wheels together (`dist/*`): exactly one `robotiq_mcp-X.Y.Z.tar.gz`, at
least one wheel of that version, no other file, and `Version: X.Y.Z` in the
metadata of every wheel. A stale file left in the folder, or a build of
another version, stops the run before anything is uploaded. It combines with
`--platforms`, which then counts the wheels only.

## Tests

`test_check_parity.py` runs the tool on temporary copies of the real binding
sources with one binding broken, so a regression of the tool shows against the
real tree. `test_check_wheel.py` builds small wheels in a temporary directory.
`test_editable_wheel.py` tests, on a small wheel and without compiling, the
rewrite that `_backend/editable_wheel.py` does for an editable install, and that
the `.gitignore` names each of the module patterns it keeps.
