# Plugin checks

The rules that the checks of both plugins share: the pin of the program, the uv version, the command of the launcher, the safety notice, the files of a plugin folder and the icon. `claude-plugin/scripts/check.py` and `openai-plugin/scripts/check.py` import them from `plugin_checks.py`. What only one plugin needs stays in its own script. The one exception is the rule on git attributes: it is here with the other rules on files, but only the check of the Claude plugin calls it.

`check.sh` runs ruff, mypy in strict mode and the tests of the module. A change to a shared rule can fail the checks of either plugin, so run the three `check.sh`: this one, `../../claude-plugin/scripts/check.sh` and `../../openai-plugin/scripts/check.sh`. The `plugin` workflow runs all three on every pull request.

The `dev` group of `pyproject.toml` pins ruff and mypy for the three. From this folder, with `uv`:

```
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --group dev
PYTHON="$PWD/.venv/bin/python" ./check.sh
```
