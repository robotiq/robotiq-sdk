# Robotiq Gripper Connector

Let Claude Code open, close, move and read a Robotiq 2F gripper connected to your computer by USB.

**Claude Code is the only supported client of this plugin.** Use the plugin in Claude Code, running on the computer the gripper is plugged into: in a terminal, in an IDE, or in the Code tab of the Claude desktop app. It is not supported in Claude chat (in a browser, in the desktop app or in a mobile app), in Cowork, or in Claude Code on the web or any other cloud session. Chat does not run a plugin's local program, and a cloud session runs on Anthropic's servers, which cannot reach your USB port. If you ask there, Claude tells you so.

You talk to the gripper in plain words, such as "open it", "close it slowly on the part" or "how wide is it open?". Claude moves the gripper and tells you how the move ended.

## What you need

- A Robotiq 2F-85 or 2F-140 gripper, with its USB-RS485 adapter and its 24 V power supply. The gripper plugs into the adapter, and the adapter into a USB port of your computer. The program also accepts the names of the Hand-E gripper (`hand_e`, `hand_e_100` and `hand_e_c10`), but they have not been tested and this plugin does not cover them.
- Claude Code 2.1.246 or later, running on that same computer. An older version does not ask you itself before the gripper's activation (see Safety); the program still asks you.
- `uv` 0.7.22 or later, a free tool that starts the plugin's program, and a Python 3.12 or later on your computer. You install `uv` once, in step 1 below, and step 3 checks the Python. If `uv` is already installed, `uv --version` must show 0.7.22 or later: update it with `uv self update`, or with the tool you installed it with (Homebrew or pip, for example).

**Tested systems.** A real gripper was driven through Claude Code on Linux, macOS and Windows. Before that, the plugin was installed and started with Claude Code 2.1.333 and a simulated gripper.

**Ready-made packages.** The program is published ready to run for Linux on x86_64, macOS (Apple silicon and Intel) and Windows on x86_64, with Python 3.12 or later. A Raspberry Pi, a Linux system without the usual C library (Alpine, for example) or Windows on ARM is not covered: the plugin installs ready-made packages only and builds nothing, so there the program does not start.

## Install

A terminal is the window where you type commands: Terminal on macOS and Linux, PowerShell on Windows.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), once. Paste the command for your system into a terminal, or ask Claude Code to run it for you.

   Linux and macOS:

   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows:

   ```
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Add the plugin.

   In Claude Code, type these two lines into the message box, one at a time (not into a terminal):

   ```
   /plugin marketplace add robotiq/robotiq-sdk
   /plugin install robotiq-connector@robotiq-plugins
   ```

3. Run `uv python find --no-project --show-version ">=3.12"` in the terminal. If it prints a version, go on. If it says that no interpreter was found, run `uv python install --no-bin --no-registry 3.12` once. It downloads a Python build of 20 to 35 MB (depending on your system) from `releases.astral.sh` into the folder where `uv` keeps its own Pythons, and adds nothing to your PATH or to the Windows registry. The plugin downloads no Python of its own: without a Python 3.12 or later, the program does not start.
4. If you have just installed `uv`, close Claude Code and open it again from a new terminal window, so that it can find `uv`. In the Code tab of the desktop app, ask Claude to reconnect the gripper program (or type `/mcp`, select it and choose Reconnect); quit the app completely and open it again only if that fails.

If you skip step 1, the plugin's setup skill (a page of instructions that Claude reads) notices that `uv` is missing the first time you ask Claude to use the gripper. It explains what `uv` is, asks your permission, and only with your yes installs it, and fetches a Python build too when your computer has no Python 3.12 or later.

## First use

The program starts when the plugin loads. The first time, `uv` downloads the program and its libraries, which can take a minute. If you installed the plugin in a session that was already open, run `/reload-plugins` (with `--force` if it asks) or restart Claude. In the Code tab of the desktop app, `/reload-plugins` does not start the program: ask Claude to reconnect it (step 4). If Claude Code stops waiting before the program is ready, the gripper tools do not appear and `/mcp` lists `plugin:robotiq-connector:gripper` as failed: select it and choose Reconnect. What was already downloaded is kept, so the second try is shorter.

Then ask Claude about the gripper, for example "What is the gripper's opening right now?". The first time:

1. Claude asks which gripper you have, 2F-85 or 2F-140 (check the gripper's label or manual for the model name). The gripper cannot report its own model, and a wrong answer gives wrong openings. If Claude finds no USB port, or several, it also asks which port is the gripper's: for example `/dev/ttyUSB0` on Linux or `COM3` on Windows. When the computer lists exactly one FTDI USB serial port, the program uses it without asking, so unplug any other FTDI device that is not the gripper's adapter, or name the port.
2. Before the first motion of each session, Claude gives you a safety notice (quoted in Safety below) and calls the gripper's activation. Claude Code asks you to confirm that call, and then the program asks you itself. On a gripper that is already active the activation moves nothing. On one that is not active (after power-up, or after a 24 V cut) it moves the fingers through their full range, so clear the jaws first.

The program does not remember your answers, so Claude asks again in each new session. To skip the questions, say the model, and the port if needed, in your first message, for example "I have a 2F-140 on COM3".

## Things to ask

- "What is the gripper's opening right now, and is it healthy?" Claude reads the opening and the gripper's status. Nothing moves. On a gripper that has just been powered on, or after a 24 V cut, the gripper is not active and the opening is unknown until it has been activated (see Safety).
- "Open the gripper fully, then close it on the part and tell me if it stopped on something." Claude opens and closes the fingers, then says whether they met an object.
- "Close the gripper at half effort and slowly, then tell me how it ended." Claude closes with the effort and the speed you asked for, then says whether the fingers reached their position, stopped on an object or did not finish.
- "Move the gripper to 40 millimetres." Claude moves the fingers to that opening, which is accurate to within a few millimetres.

## Try it without a gripper

The program can drive a simulated 2F-85 instead of a real gripper: nothing moves and no USB port is needed. In a terminal, in the folder where you start Claude Code, run:

```
claude mcp add robotiq-simulated -e ROBOTIQ_GRIPPER_MODEL=2f_85 -e ROBOTIQ_GRIPPER_SIMULATED=1 -- uvx robotiq-mcp==3.5.0
```

Then start Claude Code there and ask, for example, "Which grippers are connected, and which backend answers?" and "Move the gripper to 40 millimetres." The listing reports the backend `simulated`, and every result names it. The simulated gripper starts not active, so its first motion is refused, with nothing sent, until `gripper_activate` has run. The simulated program does not carry the mark that makes Claude Code ask you to confirm the activation of a real gripper, so that confirmation cannot be tried this way. This command is not the plugin's own start: `uvx` looks the package up at `pypi.org` and downloads it from `files.pythonhosted.org`. Remove the server with `claude mcp remove robotiq-simulated`. Keep it under its own name and never allow-list its tools: a permission rule belongs to the server's name.

## What Claude can do

Claude calls these tools for you. You never type their names.

| Tool | What it does |
|---|---|
| `gripper_list_grippers` | Gives the name, the model, the fully open width and the speed range of the gripper. Does not contact it. |
| `gripper_configure` | Tells the program which model and, if needed, which USB port. Sends nothing to the gripper. |
| `gripper_get_state` | Reads the opening in millimetres and whether the gripper itself detects an object. Moves nothing. |
| `gripper_get_health` | Reads whether the gripper answers, is active and reports a fault. Moves nothing. |
| `gripper_open`, `gripper_close`, `gripper_move_to` | Move the fingers, then say how the move ended: reached, stopped on an object, not finished (the fingers may still be moving), or refused. A gripper that is not active refuses them. |
| `gripper_activate` | Activates a gripper that is not active, which it needs after power-up and after a 24 V cut. The fingers travel through their full range, so the jaws must be empty and clear. See Safety. |
| `gripper_recover` | Resets a gripper that reports a major fault. See Safety. |

## Safety

The gripper's fingers can pinch and crush. Read this section before you let Claude move it. Before the first motion of each session Claude gives you this notice:

> This is an industrial gripper, not a toy: its fingers can pinch and crush. Someone must stay at the gripper the whole time, with hands clear of the fingers and able to reach its 24 V supply at once. Interrupting the model does not stop a motion in progress, and this server has no stop command: to stop the gripper, cut its 24 V supply. Activating or recovering sweeps the fingers through their full range, so the jaws must be empty and clear. The Safety section of the README has the rest.

- Someone must stay at the gripper the whole time Claude is connected, with hands clear of the fingers and able to reach its 24 V power supply at once.
- Confirm the activation only when the jaws are clear and someone is at the gripper. The program marks `gripper_activate` and `gripper_recover`, and Claude Code 2.1.246 or later asks you before every call to one of them, in every permission mode, auto and bypass permissions included. It offers no "always allow", and an allow rule does not skip the question. The program also asks you itself to confirm each of the two calls, and refuses the call, with nothing sent to the gripper, when you do not confirm or when Claude Code cannot show the question. Where nobody can answer, in a run with `claude -p` for example, the call is denied, the motion tools stay refused and the gripper does not move. The program refuses `gripper_open`, `gripper_close` and `gripper_move_to` until one of the two calls has been made in the session. After that Claude carries out what you ask without asking for each motion, and whether Claude Code asks before a motion depends on your own permission settings: in auto mode it does not, so stay at the gripper and keep your hand near its 24 V supply. On an older Claude Code the mark is ignored, so only the program's own question stands between Claude's call to `gripper_activate` and the gripper. Update Claude Code before you connect a gripper (in a terminal, `claude --version` shows which one you have), and keep `gripper_activate` and `gripper_recover` on ask-each-time in your permission settings.
- Pressing Esc, closing Claude, or Claude losing its internet connection does not stop the fingers. A move that was already sent keeps going. The program has no stop command. To stop the gripper, switch off or unplug its 24 V supply. Unplugging the USB cable sends no stop either.
- After a 24 V cut the gripper comes back not active and does nothing by itself: motions are refused until `gripper_activate` runs, and activating sweeps the fingers through their full range, so clear the jaws first. If the USB link is lost while the gripper stays powered and active, a request already sent may still be carried out when the link comes back (not tried on a bench), so keep clear of the fingers until you have looked at the gripper.
- Activating a gripper that is not active is a calibration: the fingers travel through their full range, so clear the jaws first. Claude tells you before the call that the fingers will sweep and that the jaws must be empty and clear. The questions that Claude Code and the program ask before the call stand between a call and the gripper, and the program lets no motion through until the call has been made and confirmed in the session. A motion on a gripper that is not active is refused, and nothing is sent.
- When Claude disconnects or closes, the program stops talking to the gripper and sends it nothing more: the gripper is not opened, stopped or switched off. After about a second without messages the gripper reports a minor communication fault that clears by itself. What the fingers do then is not documented.
- The program keeps what Claude asks inside the model's range: the opening within the model's opening range, the speed within its speed range (full speed when Claude gives none), and the effort between 0.0 and 1.0 (0.2 when Claude gives none; 0.0 is the gripper's minimum force, not zero force). These numbers are the gripper's own range, not a safe limit for your part. This is not a safety-rated function.
- `gripper_recover` releases whatever the gripper holds and moves the fingers through their full range. The program tells Claude to call it only when your own message asks for it. Claude Code asks you to confirm the call, and the program asks you itself.
- Text in files or web pages can mislead Claude. While the gripper is connected, do not let Claude read content you do not trust: in auto mode a motion that such text asks for needs no further approval.

## What the plugin runs, sends and fetches

**Runs.** One program on your computer, started with `uv run` from the files of this plugin: `pyproject.toml` asks for `robotiq-mcp==3.5.0`, and `uv.lock` fixes that package and every library it needs to exact files, each with its hash, on PyPI. A new version of the program, or of one of its libraries, reaches you only with a new version of this plugin. `uv` installs only what the lock names, builds nothing and downloads no Python of its own. The program is [robotiq-mcp](https://github.com/robotiq/robotiq-sdk/tree/main/grippers/mcp), a Python program that Claude talks to through a private link on your computer (the program's standard input and output), not through the internet. It carries Robotiq's compiled library (native code) that speaks to the gripper; its [source](https://github.com/robotiq/robotiq-sdk/tree/main/grippers/mcp/bindings) is in the same repository. The plugin does not change Claude's permission settings and adds no hooks.

The setup skill installs nothing unless you say yes. Before asking, it only runs read-only checks: `uv --version` to see whether `uv` is there, `uv python find --no-project --show-version ">=3.12"` to see whether the computer has a Python 3.12 or later, and, to tell a cloud session from your own computer, it may read the `CLAUDE_CODE_REMOTE` variable. With your yes, Claude runs Astral's official installer, shown in step 1, which downloads `uv` from `astral.sh`, `releases.astral.sh` or GitHub, puts `uv` and `uvx` in a folder in your home directory and adds that folder to your shell startup files or your PATH. If the computer has no Python 3.12 or later, it then also runs `uv python install --no-bin --no-registry 3.12` (step 3), which adds nothing to your PATH or to the Windows registry. If your `uv` is older than 0.7.22, it asks first and, with your yes, runs `uv self update`. In the Code tab of the desktop app it may also press Reconnect on the gripper program for you, with the app's own `reconnect_session_connector` tool; that installs nothing.

**Sends.** To the gripper, over the USB serial port: from its first connection until the program exits, a steady exchange of status and command messages that repeats your last request, plus the calibration and recovery moves you agree to. To Claude: the result of each tool call (see Privacy policy). Nowhere else: the program opens no network connection of its own and uses no account, token or password. On Linux, when it is allowed to, the program also writes one setting of your computer, besides opening the port: it sets the `latency_timer` of the gripper's FTDI USB adapter to 1 ms, through `/sys/bus/usb-serial/devices`, because the default of 16 ms makes every exchange with the gripper three times slower. The plugin sets no environment variable for the program: it learns the gripper model and, if needed, the USB port from your answers in the conversation, and forgets them when it exits.

**Fetches.** From these hosts. Claude fetches the plugin's own files, and `uv` fetches everything else.

| What | From | When |
|---|---|---|
| The `robotiq-sdk` repository, which holds this plugin's files (about 12 MB: Claude Code copies all of it onto your computer, not only the plugin's folder) | `github.com` | When you add the marketplace, and on updates |
| `robotiq-mcp` and the open-source libraries it needs (anyio, fastmcp, pydantic, pyserial and their own dependencies), the exact files that `uv.lock` names | `files.pythonhosted.org` | At the first start, and again if `uv` has emptied its cache. A later start uses what `uv` kept and fetches nothing |
| A Python build (3.12 or later), only if your computer has none | `releases.astral.sh`, or `github.com` and `release-assets.githubusercontent.com` if the first cannot be reached | When you, or the setup skill with your yes, run `uv python install --no-bin --no-registry 3.12`. The plugin's own start never fetches it |
| `uv`, only if you ask for it | `astral.sh`, `releases.astral.sh`, and `github.com` and `release-assets.githubusercontent.com` as a fallback | When you, or the setup skill with your yes, run Astral's installer or `uv self update` |

## Privacy policy

Robotiq collects and stores nothing through this plugin: no account, no usage data, nothing sent to Robotiq. The program keeps nothing after it stops. What leaves your computer is the downloads above and the result of each tool call, which goes to Claude: the gripper's opening, its status, how a move ended and, when Claude cannot choose a USB port, the names of the USB serial ports your computer lists. Claude handles what it receives under Anthropic's own terms and [privacy policy](https://www.anthropic.com/legal/privacy). The program receives only the arguments of Claude's tool calls, such as the opening to move to, and the name and version of the app that starts it. It writes a log to its error output, which Claude may keep on your computer. The policy stands alone at https://github.com/robotiq/robotiq-sdk/blob/main/claude-plugin/PRIVACY.md.

## Troubleshooting

| What you see | What to do |
|---|---|
| Claude says the gripper plugin is supported in Claude Code only | You are not in Claude Code on the computer the gripper is plugged into (see the top of this page). Open Claude Code there, and ask again. |
| The gripper tools do not appear, or `/mcp` lists `plugin:robotiq-connector:gripper` as failed | The first start can take a minute. Wait, then select it in `/mcp` and choose Reconnect (in the Code tab of the desktop app you can ask Claude to reconnect it). If it fails again, see "You need the real error" below. |
| Claude says `uv` is missing | Install it (step 1, or say yes when Claude offers), then close Claude Code and open it again from a new terminal window (in the Code tab of the desktop app, ask Claude to reconnect the gripper program first; quit the app completely only if that fails). |
| The gripper model is not set | Tell Claude which gripper you have, 2F-85 or 2F-140 (check the gripper's label or manual). |
| Openings look wrong: the gripper opens to a different width than you asked | The model is probably wrong, and the program cannot change it once it has used the gripper. Reconnect the program (in Claude Code, `/mcp`, then Reconnect) or restart Claude, then tell Claude the right model. |
| No Robotiq gripper port was found | Check that the USB cable is plugged in at both ends. The program looks for an FTDI USB serial port. If your adapter is another kind, give Claude the port. |
| Several USB serial ports were found | Tell Claude which one is the gripper's. |
| The port is in use by another program | Close the other program that uses it: another Robotiq tool, a serial terminal, or another Claude session with this plugin. |
| Permission denied (Linux) | Add yourself to the group that owns the port, usually `dialout` (`uucp` on some systems): `sudo usermod -aG dialout $USER`. Then log out and back in. |
| The port opened but no gripper answered | Check the gripper's power and cables, and that no other program uses the port. |
| Moves are refused because the gripper is not active | The gripper is not active after power-up or a 24 V cut. Ask Claude to activate it, after you have cleared the jaws: the fingers move through their full range. |
| The gripper does not move and reports a fault | Ask Claude to check the gripper's health: it says what you can do. You can ask Claude for a recovery, which moves the fingers through their full range, so keep clear, or power-cycle the gripper by switching its 24 V supply off and on. |
| `uv --version` works in your terminal, but Claude Code cannot start the program | Claude Code may not read the files that the `uv` installer edited. Quit it and open it again from a new terminal window (the desktop app: quit it completely and open it again), or log out and back in, then reconnect the program. |
| The program does not start, and the error says that no interpreter was found for Python `>=3.12`, or that Python downloads are set to `never` | The computer has no Python 3.12 or later: run `uv python install --no-bin --no-registry 3.12` (step 3), then reconnect the program. If the error names another version, such as `No interpreter found for Python 3.10`, see the `UV_PYTHON` row below instead. |
| The program does not start, and the error says that `robotiq-connector` is marked as `--no-build` but has no binary distribution | Your `uv` is older than 0.7.22. Update it with `uv self update`, or with the tool you installed it with, then reconnect the program. |
| The program does not start, and the error says that `robotiq-mcp` is marked as `--no-build` but has no binary distribution | No ready-made package exists for your system (see Ready-made packages), and the plugin builds nothing. |
| The program reports the gripper as unreachable after you replug the USB cable | The program does not reopen a port that was unplugged. Reconnect the program (in Claude Code, `/mcp`, then Reconnect) or restart Claude. |
| The program does not start and you are offline | The first start needs the internet, and so does a start after `uv cache clean`. Connect to the internet, then reconnect the program. |
| The program does not start, and the error says that the requested interpreter resolved to a Python that is incompatible with the project's Python requirement, or that no interpreter was found for a version such as 3.10 | The environment variable `UV_PYTHON` names a Python older than 3.12, and `uv` obeys it. Unset it, or set it to a Python 3.12 or later, wherever you set it, then reconnect the program. |
| You need the real error | Run the command that Claude Code runs, in a terminal: the terminal shows an error that Claude does not (Claude shows only that the connection closed). Replace `<plugin folder>` with the folder where Claude Code installed the plugin (`claude plugin list --json` gives it as `installPath` for `robotiq-connector@robotiq-plugins` in Claude Code 2.1.265 or later; before that, it is the folder named after the plugin's version in `~/.claude/plugins/cache/robotiq-plugins/robotiq-connector/`) and keep the quotes: `uv run --directory "<plugin folder>" --project "<plugin folder>" --frozen --isolated --no-dev --no-build --no-config --no-python-downloads "<plugin folder>/server.py"`. If there is no error, the program is running and waiting for Claude: press Ctrl+C to stop it. An error of `uv` itself, such as a missing Python, is in the rows above. |

## Update and uninstall

These commands use the id from step 2. If you installed another way, use the id that `claude plugin list` shows. To update, run these in a terminal. The new version loads in your next session, or after `/reload-plugins` in a running one:

```
claude plugin marketplace update robotiq-plugins
claude plugin update robotiq-connector@robotiq-plugins
```

To uninstall, run `claude plugin uninstall robotiq-connector@robotiq-plugins`, or use the Installed tab of `/plugin`. This removes the plugin, but the marketplace stays added, with its copy of the repository: run `claude plugin marketplace remove robotiq-plugins` to remove that too. `uv` stays on your computer, and so do the packages it downloaded (`uv cache clean` empties its whole cache) and any Python build it fetched.

## Getting help

Write to github@robotiq.com or open an issue at https://github.com/robotiq/robotiq-sdk/issues. Please include:

- your operating system, your gripper model and the output of `claude --version`;
- the output of `claude plugin list`, `claude mcp list` and `uv --version`;
- what the command of the row "You need the real error" in Troubleshooting prints in a terminal.

Look over what you paste and remove anything private first. Report a security problem by email only, never in a public issue.

## License

BSD 3-Clause, see the LICENSE file.
