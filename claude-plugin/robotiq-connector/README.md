# Robotiq Gripper Connector

Let Claude Code open, close, move and read a Robotiq 2F gripper connected to your computer by USB.

## Where it runs

Claude Code is the only supported client. Use the plugin in Claude Code, running on the computer the gripper is plugged into: in a terminal, in an IDE, or in the Code tab of the Claude desktop app. It is not supported in Claude chat, in Cowork or in a browser.

## Install

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), once, on your computer. Paste the command for your system into a terminal, or into Claude Code and ask it to run it for you.

   macOS and Linux:

   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows:

   ```
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Add the plugin.

   In Claude Code, run:

   ```
   /plugin marketplace add robotiq/robotiq-sdk
   /plugin install robotiq-connector@robotiq-plugins
   ```

The first time you ask Claude to use the gripper, it asks which gripper you have (2F-85 or 2F-140) and, if it cannot find the gripper's USB port by itself, which port. The program does not remember your answers, so Claude asks again in each new session: say them in your first message, for example "I have a 2F-140", to skip the questions.

If you skip step 1, the plugin's setup skill notices that `uv` is missing the first time you ask Claude to use the gripper. It explains what `uv` is, asks your permission, and only with your yes installs it.

## What it runs

The plugin starts one local program with `uvx robotiq-mcp==3.4.0`. The first start downloads that package, its dependencies and, if no Python 3.12 or later is installed, a Python build, from `pypi.org`, `files.pythonhosted.org` and `releases.astral.sh`. If `releases.astral.sh` cannot be reached, `uv` may download the Python build from `github.com` instead. A later start that comes more than about ten minutes after the previous one may check `pypi.org` again for the pinned packages, so it can need an internet connection. Apart from that, the program talks only to the gripper on your USB serial port. It collects and sends no data.

The setup skill installs nothing unless you say yes. Before asking, it only runs `uvx --version` to see whether `uv` is there. With your yes, Claude runs Astral's official installer, shown in step 1, which downloads `uv` from `astral.sh` and GitHub, puts `uv` and `uvx` in a folder in your home directory and adds that folder to your shell startup files or your PATH.

## Safety

The gripper's fingers can pinch and crush. Keep hands clear of them while Claude is connected, and stay within reach of the gripper's power supply.
