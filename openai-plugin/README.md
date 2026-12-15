# Maintaining the OpenAI plugin

This README is for the maintainers of the plugin. The README for someone who uses the gripper is [robotiq-connector/README.md](robotiq-connector/README.md).

## What is here

- `robotiq-connector`: the plugin. Codex fetches the whole repository as the marketplace, and installs only this folder.
- `.agents/plugins/marketplace.json`, at the root of this repository where Codex looks for it: the marketplace that lists the plugin.
- `PRIVACY.md`: what the plugin does with data. How to report a vulnerability is in [.github/SECURITY.md](../.github/SECURITY.md), where GitHub looks for it.
- `scripts` and `tests`: the checks below. They are not part of the plugin.

## The program the plugin starts

The plugin starts the same program, the same way, as the plugin in [claude-plugin](../claude-plugin/README.md): `robotiq-connector/pyproject.toml`, `uv.lock`, `server.py`, `LICENSE` and `assets/robotiq-logo.png` are copies of the files of `claude-plugin/robotiq-connector`, and `scripts/check.sh` fails when a copy differs. A release of the program therefore changes both plugins in one change: follow "Releasing the plugin" in the README of `claude-plugin`, which says to copy the two files, and raise `version` in `robotiq-connector/plugin.json` and the pin in `robotiq-connector/README.md` too. Check the Ready-made packages paragraph of `robotiq-connector/README.md` as well, as step 2 says for the other one. Skip step 3: this plugin has no tag, so merging step 2 is its release.

`robotiq-connector/mcp.json` is the launcher: `uv run --frozen` with the options that `plugins/common/plugin_checks.py` fixes, and nothing else. It holds no key for the working directory, the environment or a timeout.

## Check a change

`scripts/check.sh` runs ruff, mypy in strict mode, the tests and the repository checks of the plugin's files, manifest and listing text. It needs ruff and mypy in the Python it runs: use the environment of `plugins/common`, whose `dev` group pins both. From `plugins/common`, with `uv`:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --group dev
PYTHON="$PWD/.venv/bin/python" ../../openai-plugin/scripts/check.sh
```

The `plugin` workflow runs the same checks on every pull request.

## License

BSD 3-Clause, see [robotiq-connector/LICENSE](robotiq-connector/LICENSE).
