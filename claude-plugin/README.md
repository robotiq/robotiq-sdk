# Robotiq gripper connector for Claude Code

This folder holds the Robotiq plugin for Claude Code and the checks that guard it. The plugin lets Claude Code open, close, move and read a Robotiq 2F gripper connected to your computer by USB. Claude Code is the only supported client: Claude chat, Cowork and the browser are not supported. The marketplace file that carries it is `.claude-plugin/marketplace.json`, at the root of this repository, where Claude looks for it.

The plugin itself is in [robotiq-connector](robotiq-connector). Its README says what the plugin runs, sends and fetches, the safety notes, and how to fix common problems.

## Install

The plugin needs `uv` on your computer: see its README.

In Claude Code:

```
/plugin marketplace add robotiq/robotiq-sdk
/plugin install robotiq-connector@robotiq-plugins
```

## What is here

- `robotiq-connector`: the plugin. Only this folder is installed on a user's computer and submitted to Anthropic's directory.
- `PRIVACY.md`: what the plugin does with data. How to report a vulnerability is in [.github/SECURITY.md](../.github/SECURITY.md), where GitHub looks for it.
- `scripts` and `tests`: the checks below. They are not part of the plugin.

## The program the plugin starts

The plugin starts `uvx robotiq-mcp==3.4.0`:

- A release tag of this repository uploads `robotiq-mcp` to PyPI through trusted publishing. The trusted publisher on pypi.org must name this repository, the workflow `publish.yml` and the environment `pypi`: otherwise anyone could register the name and the pin would run their code. `robotiq-grippers` is not published and the plugin does not need it: the compiled bindings ship inside the `robotiq-mcp` wheel (ADR 2 of `grippers/docs/adr`).
- The version of `robotiq-mcp` is the version of the whole repository, the one in the root `VERSION` file.
- The wheels cover Linux x86_64, Windows x86_64 and macOS arm64 and x86_64 (Python 3.12 or later); any other platform builds the program from the sdist and needs a C++ compiler and CMake. A real gripper has been driven through Claude Code on all three.

## Releasing the plugin

1. Release the SDK with the release skill of this repository (`.claude/skills/release`). The release tag starts `publish.yml`, which uploads `robotiq-mcp` to PyPI once a reviewer of the `pypi` environment approves. Go on only when `tag-check.sh <pr> X.Y.Z --verify` exits 0: the version is on PyPI and the jobs that start the program from PyPI are green. A pin on a version that PyPI does not hold breaks every user of the plugin. The release must also hold the server change that marks `gripper_activate` and `gripper_recover` with `anthropic/requiresUserInteraction` and makes the program refuse `gripper_open`, `gripper_close` and `gripper_move_to` until one of the two has been called in the session: the Safety section of the plugin README says that Claude Code asks before every call to one of the two, and that whether it asks before a motion depends on the user's own permission settings.
2. In one change, set the pin in `robotiq-connector/.mcp.json` to that version, raise `version` in `robotiq-connector/.claude-plugin/plugin.json`, and update the pin in the plugin README. Check that the plugin README's Ready-made packages paragraph lists the wheels the release published. `scripts/check.sh` fails when the README and `.mcp.json` disagree.
3. Tag the plugin with `claude plugin tag`, which makes `robotiq-connector--v<version>`.

The release pull request of the SDK changes only `VERSION`, so it never moves the plugin's pin: the plugin is released after the program, in its own change.

## Check a change

`scripts/check.sh` runs ruff, mypy in strict mode, the tests, the repository checks that mirror Anthropic's directory rules, and `claude plugin validate` on the plugin and on the marketplace. It needs the `claude` command and `uv`, and ruff and mypy in the Python it runs. From this folder:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --group dev
PYTHON=.venv/bin/python scripts/check.sh
```

## License

BSD 3-Clause, see [robotiq-connector/LICENSE](robotiq-connector/LICENSE).
