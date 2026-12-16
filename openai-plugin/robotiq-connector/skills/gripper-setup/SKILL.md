---
name: gripper-setup
description: Use when the user asks to operate a connected Robotiq gripper (open, close, move or read it) or to set up the Robotiq plugin, and the plugin's gripper tools are not available. Tells the user at once when the session is not a local Codex session on their own computer, the only place the plugin works. Otherwise checks that uv is installed and that the computer has a Python 3.12 or later and, only with the user's clear permission, installs what is missing, or gives them the command to run themselves.
---

# Set up the Robotiq gripper tools

The gripper tools come from a small local program that this plugin starts with `uv run`, a command of the free tool uv, and that needs a Python 3.12 or later on the computer. The plugin downloads no Python itself. When uv or that Python is missing, the program cannot start and the gripper tools do not exist.

Where you run decides what you can do. Work this out first, before you run anything:

- If you are not in a Codex session that runs on the user's own computer, that is, you are in a chat in a browser or in a mobile app, in a cloud task, or in any other conversation that does not run locally in Codex: your first reply says so, in plain words: the Robotiq gripper plugin works only in a local Codex session, one that runs on the computer the gripper is plugged into, because it needs the plugin loaded there, uv to start its program and that computer's USB port, so they should open Codex on that computer and ask again. Run nothing and look for no tools. Then stop.
- On the user's own computer: follow the steps below.

The commands you run may have no network access, and may be blocked from writing even to uv's own cache folder, so a check such as `uv python find` can fail. When a command fails because the network or the sandbox blocks it, for example with `Could not resolve host` or `Operation not permitted`, do not try another way and do not guess the cause: give them the command and ask them to run it in their own terminal, then tell you what it prints or that it is done. Do not tell them to start a new session on the strength of a blocked command.

1. Look for the gripper tools: `gripper_open`, `gripper_close`, `gripper_move_to`, `gripper_get_state`, `gripper_get_health`, `gripper_list_grippers`, `gripper_configure`, `gripper_activate` and `gripper_recover`. Their names may carry a prefix, such as the name of the server, `gripper`. If you have a tool search, use it first. If they are available, this skill is not needed: use them.
2. Otherwise run `uv --version`.
   - If it prints a version older than 0.7.22, uv is installed but too old for the setup commands. Say so, and ask "May I run `uv self update` now?" Only after a clear yes, run it, then run `uv --version` again. If it fails, because uv was installed with a package manager such as Homebrew, show them its output and tell them to update uv the way they installed it. Then follow "Starting the program again" below.
   - If it prints 0.7.22 or a later version, uv is installed. Say that the gripper program did not start for another reason. Then run `uv python find --no-project --show-version ">=3.12"`, which prints the version of a Python 3.12 or later that uv finds, or fails when there is none.
     - If it prints a version, the program can start from its ready-made package. The first start downloads packages and can take a minute, longer than the app waits for a program to start, so it may only need another try: follow "Starting the program again" below. If it fails again, the real error shows only in a terminal: tell them to run, in a terminal, the command of the row "You need the real error" in the Troubleshooting table of the plugin's README (the file README.md next to the file plugin.json of this plugin; it is also at https://github.com/robotiq/robotiq-sdk/blob/main/openai-plugin/robotiq-connector/README.md) and to tell you what it prints (Ctrl+C stops it if it prints nothing). Install nothing.
     - If it fails because no Python 3.12 or later is found, the program cannot start, because the plugin downloads no Python itself. Say so, say that the Python build is 20 to 35 MB, depending on the system, from `releases.astral.sh`, that it goes into uv's own folder and adds nothing to their PATH or to the Windows registry, and ask "May I run `uv python install --no-bin --no-registry 3.12` now?" Only after a clear yes, run it, then follow "Starting the program again" below. On a no, follow it too and tell them to wait.
   - If the command is not found, go on.
3. Tell the user in plain words that the plugin needs uv, a free open-source tool from Astral. Say what installing it does: it downloads uv from `astral.sh`, `releases.astral.sh` or GitHub, puts the `uv` and `uvx` programs in a folder in their home directory, and adds that folder to their shell startup files or their PATH. Say too that, when the computer has no Python 3.12 or later, you will then also fetch a Python build of 20 to 35 MB, depending on the system, from `releases.astral.sh` with `uv python install --no-bin --no-registry 3.12`, into uv's own folder only (nothing is added to their PATH or to the Windows registry), so that the program can start. Then ask "Shall I install uv for you, or would you rather run the installer yourself?" and wait for a clear answer. A yes to installing covers both the installer and the Python build.
   - If they want to run it themselves, give them the command for their system from step 4 and tell them to run it in their own terminal, then to quit Codex completely and open it again from a new terminal window. Do not run it yourself. Stop.
   - If the answer is no, or unclear, stop. Tell them they can install uv themselves from https://docs.astral.sh/uv/getting-started/installation/ and then ask again.
4. After a clear yes to installing it for them, run Astral's official installer for their system, and nothing else:
   - macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - If the installer fails because the network is blocked, follow the note above the steps with the command above for their system.
5. Check that it worked without relying on the PATH, which a session that is already running does not see updated: run the installed `uv --version` by its full path (on macOS and Linux `$XDG_BIN_HOME/uv` when that variable is set, else `$XDG_DATA_HOME/../bin/uv` when that one is set, else `$HOME/.local/bin/uv`; `$env:USERPROFILE\.local\bin\uv.exe` in PowerShell on Windows). The pipe in step 4 hides a failed download, so a good exit code proves nothing.
   - If it prints a version, report that uv is installed.
   - Then, with the same folder, run `uv python find --no-project --show-version ">=3.12"` by its full path. If it fails, run `uv python install --no-bin --no-registry 3.12` the same way: the yes of step 3 covers it. If that fails, show them its output: the program cannot start without a Python 3.12 or later.
   - When both are in place, follow "Starting the program again" below.
   - On any error, show them the installer's output, install nothing else, point them to https://docs.astral.sh/uv/getting-started/installation/ and stop.

## Starting the program again

A new session starts the program again. Tell the user in one short line to start a new session, and to ask again there; if they have just installed uv, they should quit Codex completely and open it again, from a new terminal window if they use it in a terminal, because a session that is already running does not see the new PATH. Do not call a gripper tool in this session.

Never move the gripper or call a gripper tool as part of this setup. Never install anything other than uv and the Python build that uv fetches, and never without the user's yes.
