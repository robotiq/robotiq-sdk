# Maintaining the Robotiq plugin

This README is for the maintainers of the plugin. The README for someone who uses the gripper is [robotiq-connector/README.md](robotiq-connector/README.md).

## What is here

- `robotiq-connector`: the plugin. Only this folder is installed on a user's computer and submitted to Anthropic's directory.
- `.claude-plugin/marketplace.json`, at the root of this repository where Claude Code looks for it: the marketplace that lists the plugin.
- `PRIVACY.md`: what the plugin does with data. How to report a vulnerability is in [.github/SECURITY.md](../.github/SECURITY.md), where GitHub looks for it.
- `scripts` and `tests`: the checks below. They are not part of the plugin.

## The program the plugin starts

The plugin starts the version of `robotiq-mcp` that `robotiq-connector/pyproject.toml` pins and `robotiq-connector/uv.lock` locks, with `uv run --frozen` (see `robotiq-connector/.mcp.json` and `robotiq-connector/server.py`):

- A release tag of this repository uploads `robotiq-mcp` to PyPI through trusted publishing. The trusted publisher on pypi.org must name this repository, the workflow `publish.yml` and the environment `pypi`: otherwise anyone could register the name and the pin would run their code. `robotiq-grippers` is not published and the plugin does not need it: the compiled bindings ship inside the `robotiq-mcp` wheel (ADR 2 of `grippers/docs/adr`).
- The version of `robotiq-mcp` is the version of the whole repository, the one in the root `VERSION` file.
- The wheels cover Linux x86_64, Windows x86_64 and macOS arm64 and x86_64 (Python 3.12 or later); any other platform has no ready-made package, and the plugin, which builds nothing, does not start there. A real gripper has been driven through Claude Code on all three.

## Releasing the plugin

1. Release the SDK with the release skill of this repository (`.claude/skills/release`). The release tag starts `publish.yml`, which uploads `robotiq-mcp` to PyPI once a reviewer of the `pypi` environment approves. Go on only when `tag-check.sh <pr> X.Y.Z --verify` exits 0: the version is on PyPI and the jobs that start the program from PyPI are green. A pin on a version that PyPI does not hold breaks every user of the plugin, because Claude Code reads the marketplace from `main`: merging the pin change of step 2 is the release for everyone who installs from the marketplace. The release must also hold the server change that marks `gripper_activate` and `gripper_recover` with `anthropic/requiresUserInteraction`, makes the program ask the user to confirm each of the two calls itself, and makes the program refuse `gripper_open`, `gripper_close` and `gripper_move_to` until one of the two has been called and confirmed in the session: the Safety section of the plugin README says that Claude Code and the program both ask before every call to one of the two, and that whether Claude Code asks before a motion depends on the user's own permission settings.
2. In one change, set the pin in `robotiq-connector/pyproject.toml` to that version, run `uv lock --no-build` in `robotiq-connector` to renew `uv.lock`, raise `version` in `robotiq-connector/.claude-plugin/plugin.json`, and update the pin in the plugin README. Copy `pyproject.toml` and `uv.lock` to `openai-plugin/robotiq-connector` in the same change, raise `version` in its `plugin.json`, and update the pin in its README: `openai-plugin/scripts/check.sh` fails when the copies differ, but it cannot tell that the version was not raised. `uv lock --no-build` keeps every library at the version the lock already holds: add `--upgrade-package <library>`, or `--upgrade` for all of them, to move libraries, and read `git diff` of `uv.lock` before you commit it. Between plugin releases the libraries stay as `uv.lock` fixes them, so a fix to one of them reaches users only with a new plugin version, made by these steps with `--upgrade-package` for that library. Check that the plugin README's Ready-made packages paragraph lists the wheels the release published. Before you merge the change, run the `plugin` workflow by hand on its branch (`gh workflow run plugin.yml --ref <branch>`) and wait for the macOS legs: pull requests skip them, and merging is the release for everyone who installs from the marketplace. The lock is about 230 KB and must stay under 256 KiB: `scripts/check.sh` fails when it grows past that. `pyproject.toml` holds only the `[project]` table, so the lock cannot be narrowed to fewer platforms with a `[tool.uv]` setting; a `robotiq-mcp` release that needs fewer libraries is the way back under the limit. `scripts/check.sh` also fails when the README, `pyproject.toml` and the lock disagree about the pin, or when the skill names another pin. It also fails when the README or the skill names a `uv` version other than `UV_FLOOR` in `plugins/common/plugin_checks.py`, the oldest `uv` that runs the plugin and its setup commands. It also fails when `.github/uv-floor/requirements.txt`, which the floor leg of the launcher job installs, pins another version: the header of that file gives the command that renews it. It also fails when the README does not give the command that `.mcp.json` runs, in the troubleshooting row "You need the real error".
3. Tag the plugin with `claude plugin tag`, which makes `robotiq-connector--v<version>`. Anthropic's directory follows this tag. Tag only a commit whose `plugin` workflow run on `main` is green: that run includes the macOS legs, which pull requests skip.

The release pull request of the SDK changes only `VERSION`, so it never moves the plugin's pin: the plugin is released after the program, in its own change.

## Check a change

`scripts/check.sh` runs ruff, mypy in strict mode, the tests, the repository checks of the plugin's files, manifest and listing text, and `claude plugin validate` on the plugin and on the marketplace. It needs the `claude` command and `uv`, and ruff and mypy in the Python it runs: use the environment of `plugins/common`, whose `dev` group pins both and which also holds the rules that this plugin's checks share with those of the plugin in `openai-plugin`. From `plugins/common`, with `uv`:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --group dev
PYTHON="$PWD/.venv/bin/python" ../../claude-plugin/scripts/check.sh
```

The `plugin` workflow runs the same checks on every pull request, except `claude plugin validate`, which needs the `claude` command: run `scripts/check.sh` before you tag a release. `scripts/check.sh --skip-validate` is the workflow's command. It also starts the launcher of the plugin with a simulated gripper on Linux, Windows and, outside pull requests, macOS, and once more with the oldest `uv` the plugin supports. To run that here, from this folder: `python -m scripts.smoke_plugin`, with `--floor` to fail unless the installed `uv` is that oldest one.

## License

BSD 3-Clause, see [robotiq-connector/LICENSE](robotiq-connector/LICENSE).
