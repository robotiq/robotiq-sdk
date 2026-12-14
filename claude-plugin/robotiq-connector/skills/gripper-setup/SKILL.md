---
name: gripper-setup
description: Use when the user asks to operate a connected Robotiq gripper (open, close, move or read it) or to set up the Robotiq plugin, and the plugin's gripper tools are not available. Tells the user at once when Claude is not running in Claude Code on their own computer, the only place the plugin is supported. Otherwise checks that uv is installed and that the computer has a Python 3.12 or later and, only with the user's clear permission, installs what is missing.
---

# Set up the Robotiq gripper tools

The gripper tools come from a small local program that this plugin starts with `uv run`, a command of the free tool uv, and that needs a Python 3.12 or later on the computer. The plugin downloads no Python itself. When uv or that Python is missing, the program cannot start and the gripper tools do not exist.

Where you run decides what you can do. Work this out first, before you run anything:

- If you are not running in Claude Code on the user's own computer, that is, you are in Claude chat (in a browser, in the desktop app or in a mobile app), in Cowork, or in a cloud session (a Claude Code session at claude.ai/code, or one that the desktop app runs in the cloud; in a shell, `echo "$CLAUDE_CODE_REMOTE"` prints `true` there): your first reply says so, in plain words: the Robotiq gripper plugin is supported in Claude Code only, running on the computer the gripper is plugged into, and not in Claude chat, in Cowork or in a browser; they should open Claude Code there and ask again. Run nothing and look for no tools. Then stop.
- In Claude Code on the user's own computer (a terminal, an IDE or the desktop app's Code tab): follow the steps below.

1. Look for the gripper tools: `gripper_open`, `gripper_close`, `gripper_move_to`, `gripper_get_state`, `gripper_get_health`, `gripper_list_grippers`, `gripper_configure`, `gripper_activate` and `gripper_recover`. Their names may carry a prefix such as `mcp__plugin_robotiq-connector_gripper__`. Right after the plugin is installed they may still be starting, so search for them first, with ToolSearch if you have it. If they are available, this skill is not needed: use them.
2. Otherwise run `uv --version`.
   - If it prints a version older than 0.7.22, uv is installed but too old for the setup commands. Say so, and ask "May I run `uv self update` now?" Only after a clear yes, run it, then run `uv --version` again. If it fails, because uv was installed with a package manager such as Homebrew, show them its output and tell them to update uv the way they installed it. Then follow "Reconnecting the program" below.
   - If it prints 0.7.22 or a later version, uv is installed. Say that the gripper program did not start for another reason. Then run `uv python find --no-project --show-version ">=3.12"`, which prints the version of a Python 3.12 or later that uv finds, or fails when there is none.
     - If it prints a version, the program can start from its ready-made package. The first start downloads packages and can take a minute, so it may only need another try: follow "Reconnecting the program" below. If it fails again, the real error shows only in a terminal: tell them to run, in a terminal, the command of the row "You need the real error" in the Troubleshooting table of the plugin's README (the file README.md two folders above the folder of this skill; it is also at https://github.com/robotiq/robotiq-sdk/blob/main/claude-plugin/robotiq-connector/README.md) and to tell you what it prints (Ctrl+C stops it if it prints nothing). Install nothing.
     - If it fails because no Python 3.12 or later is found, the program cannot start, because the plugin downloads no Python itself. Say so, say that the Python build is 20 to 35 MB, depending on the system, from `releases.astral.sh`, that it goes into uv's own folder and adds nothing to their PATH or to the Windows registry, and ask "May I run `uv python install --no-bin --no-registry 3.12` now?" Only after a clear yes, run it, then follow "Reconnecting the program" below. On a no, follow it too and tell them to wait.
   - If the command is not found, go on.
3. Tell the user in plain words that the plugin needs uv, a free open-source tool from Astral. Say what installing it does: it downloads uv from `astral.sh`, `releases.astral.sh` or GitHub, puts the `uv` and `uvx` programs in a folder in their home directory, and adds that folder to their shell startup files or their PATH. Say too that, when the computer has no Python 3.12 or later, you will then also fetch a Python build of 20 to 35 MB, depending on the system, from `releases.astral.sh` with `uv python install --no-bin --no-registry 3.12`, into uv's own folder only (nothing is added to their PATH or to the Windows registry), so that the program can start. Then ask "May I install uv now?" and wait for a clear yes, which covers both.
   - If the answer is no, or unclear, stop. Tell them they can install uv themselves from https://docs.astral.sh/uv/getting-started/installation/ and then ask again.
4. After a clear yes, run Astral's official installer for their system, and nothing else:
   - macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
5. Check that it worked without relying on the PATH, which a session that is already running does not see updated: run the installed `uv --version` by its full path (on macOS and Linux `$XDG_BIN_HOME/uv` when that variable is set, else `$XDG_DATA_HOME/../bin/uv` when that one is set, else `$HOME/.local/bin/uv`; `$env:USERPROFILE\.local\bin\uv.exe` in PowerShell on Windows). The pipe in step 4 hides a failed download, so a good exit code proves nothing.
   - If it prints a version, report that uv is installed. Then, if you have the tool `reconnect_session_connector` (see below), follow "Reconnecting the program": the desktop app looks for commands in the usual folders itself, so it can usually start the program now. Without that tool (a terminal or an IDE), tell them to close Claude Code and open it again from a new terminal window, because a session that is already running does not see the new PATH, and the gripper tools appear only after that.
   - Then, with the same folder, run `uv python find --no-project --show-version ">=3.12"` by its full path. If it fails, run `uv python install --no-bin --no-registry 3.12` the same way: the yes of step 3 covers it. If that fails, show them its output: the program cannot start without a Python 3.12 or later.
   - On any error, show them the installer's output, install nothing else, point them to https://docs.astral.sh/uv/getting-started/installation/ and stop.

## Reconnecting the program

In the Code tab of the desktop app you have two tools, `session_connectors_status` and `reconnect_session_connector`; their names may carry the prefix `mcp__ccd_connectors__`, and you may have to load them with ToolSearch first. Reconnect is the same as the Reconnect button of `/mcp`.

1. Call `session_connectors_status` and find the gripper server: its name ends in `:gripper`.
2. If its status is `failed`, call `reconnect_session_connector` with that name. It runs only when your turn ends, and the gripper tools appear only from your next turn. So end your turn with one short line: you asked the app to start the gripper program, and they should send any message once they have read this, so that you can check. Do not call a gripper tool in this turn.
3. On your next turn, call `session_connectors_status` again. If the status is `connected`, the tools are there: tell the user so, and stop. If it is `failed` again, show them the error that the status reports, wait a minute and try once more (a package that was uploaded a moment ago can be missing from uv's list for a few minutes). Still failing: tell them to quit the desktop app completely and open it again, then ask again.
4. If the status is `pending`, the program is still starting: wait and check again on your next turn. If it is `needs_auth`, this tool cannot fix it: say so.

Without these tools (a terminal or an IDE), tell the user to type `/mcp`, select the gripper server and choose Reconnect.

Never move the gripper or call a gripper tool as part of this setup. Never install anything other than uv and the Python build that uv fetches, and never without the user's yes.
