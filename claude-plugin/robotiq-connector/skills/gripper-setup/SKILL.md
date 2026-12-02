---
name: gripper-setup
description: Use when the user asks to operate a connected Robotiq gripper (open, close, move or read it) or to set up the Robotiq plugin, and the plugin's gripper tools are not available. Tells the user at once when Claude is not running in Claude Code on their own computer, the only place the plugin is supported. Otherwise checks that uv is installed and has a Python 3.12 to use and, only with the user's clear permission, installs what is missing.
---

# Set up the Robotiq gripper tools

This plugin is supported in Claude Code only, running on the computer the gripper is plugged into: in a terminal, in an IDE or in the Code tab of the Claude desktop app. It is not supported in Claude chat (in a browser, in the desktop app or in a mobile app), in Cowork, or in Claude Code on the web or any other cloud session. Chat does not run a plugin's local program, and a cloud session runs on Anthropic's servers, which cannot reach a USB port.

The gripper tools come from a small local program that this plugin starts with `uvx`, a command of the free tool uv. When uv is missing, the program cannot start and the gripper tools do not exist.

Where you run decides what you can do. Work this out first, before you run anything:

- If you are not running in Claude Code on the user's own computer, that is, you are in Claude chat (in a browser, in the desktop app or in a mobile app), in Cowork, or in a cloud session (a Claude Code session at claude.ai/code, or one that the desktop app runs in the cloud; in a shell, `echo "$CLAUDE_CODE_REMOTE"` prints `true` there): your first reply says so, in plain words: the Robotiq gripper plugin is supported in Claude Code only, running on the computer the gripper is plugged into, and not in Claude chat, in Cowork or in a browser; they should open Claude Code there and ask again. Run nothing and look for no tools. Then stop.
- In Claude Code on the user's own computer (a terminal, an IDE or the desktop app's Code tab): follow the steps below.

1. Look for the gripper tools: `gripper_open`, `gripper_close`, `gripper_move_to`, `gripper_get_state`, `gripper_get_health`, `gripper_list_grippers`, `gripper_configure`, `gripper_activate` and `gripper_recover`. Their names may carry a prefix such as `mcp__plugin_robotiq-connector_gripper__`. Right after the plugin is installed they may still be starting, so search for them first, with ToolSearch if you have it. If they are available, this skill is not needed: use them.
2. Otherwise run `uvx --version`.
   - If it prints a version, uv is installed. Say that the gripper program did not start for another reason. Then run `uv python find --no-project --show-version`, which prints the version of the Python that `uvx` takes first.
     - If it prints a path, a Python 3.12 or later is there. The first start downloads packages and can take a minute: if `/mcp` shows the server as failed, the user can select Reconnect. If it fails again, the real error shows only in a terminal: tell them to run `uvx robotiq-mcp==3.4.0` there and to tell you what it prints (Ctrl+C stops it if it prints nothing). Install nothing.
     - If it prints no path, the first start has to fetch a Python build first, and may then build the program from source, which takes longer than Claude waits. Say so, say that the Python build is about 25 MB from `releases.astral.sh`, and ask "May I run `uv python install 3.12` now?" Only after a clear yes, run it, then tell them to select Reconnect in `/mcp`. On a no, tell them to select Reconnect and to wait.
   - If the command is not found, go on.
3. Tell the user in plain words that the plugin needs uv, a free open-source tool from Astral. Say what installing it does: it downloads uv from `astral.sh`, `releases.astral.sh` or GitHub, puts the `uv` and `uvx` programs in a folder in their home directory, and adds that folder to their shell startup files or their PATH. Say too that, when the Python that uv takes first is older than 3.12 or missing, you will then also fetch a Python build of 20 to 35 MB, depending on the system, from `releases.astral.sh` with `uv python install --no-bin --no-registry 3.12`, into uv's own folder only (nothing is added to their PATH or to the Windows registry), so that the first start is quick. Then ask "May I install uv now?" and wait for a clear yes, which covers both.
   - If the answer is no, or unclear, stop. Tell them they can install uv themselves from https://docs.astral.sh/uv/getting-started/installation/ and then ask again.
4. After a clear yes, run Astral's official installer for their system, and nothing else:
   - macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
5. Check that it worked without relying on the PATH, which a session that is already running does not see updated: run the installed `uvx --version` by its full path (on macOS and Linux `$XDG_BIN_HOME/uvx` when that variable is set, else `$XDG_DATA_HOME/../bin/uvx` when that one is set, else `$HOME/.local/bin/uvx`; `$env:USERPROFILE\.local\bin\uvx.exe` in PowerShell on Windows). The pipe in step 4 hides a failed download, so a good exit code proves nothing.
   - If it prints a version, report that uv is installed. Tell them to close Claude and open it again, from a new terminal window or by quitting and reopening the desktop app, because the new PATH is seen only after that, and the gripper tools appear only after that.
   - Then, with the same folder, run `uv python find --no-project --show-version` by its full path. If it prints an older version, or fails, run `uv python install --no-bin --no-registry 3.12` the same way: the yes of step 3 covers it. If that fails, show them its output and go on: the first start fetches the Python build itself.
   - On any error, show them the installer's output, install nothing else, point them to https://docs.astral.sh/uv/getting-started/installation/ and stop.

Never move the gripper or call a gripper tool as part of this setup. Never install anything other than uv and the Python build that uv fetches, and never without the user's yes.
