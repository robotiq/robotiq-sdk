# Robotiq Gripper Connector

Let the AI agent open, close, move and read a Robotiq 2F gripper connected to your computer by USB.

**This plugin is for local Codex sessions only.** It works only in a Codex session that runs on the computer the gripper is plugged into, and it needs three things there: the plugin itself, which Codex makes available only to sessions that run locally; `uv`, which starts the plugin's program; and the computer's USB port, which that program uses to talk to the gripper. A chat in a browser or in a mobile app, a cloud task, and any other conversation that is not a Codex session on your computer cannot start the program or reach your USB port, so the plugin does not work there.

You talk to the gripper in plain words, such as "open it", "close it slowly on the part" or "how wide is it open?". The agent moves the gripper and tells you how the move ended.

## What you need

- A Robotiq 2F-85 or 2F-140 gripper, with its USB-RS485 adapter and its 24 V power supply. The gripper plugs into the adapter, and the adapter into a USB port of your computer. The program also accepts the names of the Hand-E gripper (`hand_e`, `hand_e_100` and `hand_e_c10`), but they have not been tested and this plugin does not cover them.
- Codex 0.177.4 or later, running on that same computer. The Codex extension for IDEs does not support plugins.
- `git`, which Codex runs to fetch the plugin from GitHub.
- `uv` 0.7.22 or later, a free tool that starts the plugin's program, and a Python 3.12 or later on your computer. You install `uv` once, in step 1 below, and step 3 checks the Python. If `uv` is already installed, `uv --version` must show 0.7.22 or later: update it with `uv self update`, or with the tool you installed it with (Homebrew or pip, for example).

**Ready-made packages.** The program is published ready to run for Linux on x86_64, macOS (Apple silicon and Intel) and Windows on x86_64, with Python 3.12 or later. A Raspberry Pi, a Linux system without the usual C library (Alpine, for example) or Windows on ARM is not covered: the plugin installs ready-made packages only and builds nothing, so there the program does not start.

## Install

A terminal is the window where you type commands: Terminal on macOS and Linux, PowerShell on Windows.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), once. Paste the command for your system into a terminal.

   Linux and macOS:

   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Windows:

   ```
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

2. Add the plugin. In a terminal, run these two lines, one at a time:

   ```
   codex plugin marketplace add robotiq/robotiq-sdk
   codex plugin add robotiq-connector@robotiq-plugins-openai
   ```

3. Run `uv python find --no-project --show-version ">=3.12"` in the terminal. If it prints a version, go on. If it says that no interpreter was found, run `uv python install --no-bin --no-registry 3.12` once. It downloads a Python build of 20 to 35 MB (depending on your system) from `releases.astral.sh` into the folder where `uv` keeps its own Pythons, and adds nothing to your PATH or to the Windows registry. The plugin downloads no Python of its own: without a Python 3.12 or later, the program does not start.
4. Start a new session. If you have just installed `uv`, quit Codex completely first and open it again from a new terminal window, so that it can find `uv`.

If you skip step 1, the plugin's setup skill (a page of instructions that the agent can read) explains what `uv` is when the agent finds that `uv` is missing, and offers two choices: the agent installs it with your permission, or you run the command of step 1 yourself. The commands the agent runs may have no network access, and may be blocked from writing even `uv`'s own cache folder, so a command may have to be pasted into your own terminal.

## First use

The first time, Codex starts the program when a session begins, and `uv` downloads the program and its libraries. That can take a minute, more than the ten seconds that Codex waits by default for a program to start, so the gripper tools may be missing from that first session. If they do not appear, start a new session a minute later: what was already downloaded is kept, so the second try is shorter. Once Codex knows the tools, it may start the program only when you first ask for the gripper.

Then ask the agent about the gripper, for example "What is the gripper's opening right now?". The first time:

1. The agent asks which gripper you have, 2F-85 or 2F-140 (check the gripper's label or manual for the model name). The gripper cannot report its own model, and a wrong answer gives wrong openings. If the agent finds no USB port, or several, it also asks which port is the gripper's: for example `/dev/ttyUSB0` on Linux or `COM3` on Windows. When the computer lists exactly one FTDI USB serial port, the program uses it without asking, so unplug any other FTDI device that is not the gripper's adapter, or name the port.
2. Before the first motion of each session, the agent gives you a safety notice (quoted in Safety below) and calls the gripper's activation, and with Codex's usual settings Codex asks you to confirm that call, and then the program asks you itself. On a gripper that is already active the activation moves nothing. On one that is not active (after power-up, or after a 24 V cut) it moves the fingers through their full range, so clear the jaws first.

The program does not remember your answers, so the agent asks again in each new session. To skip the questions, say the gripper model, and the port if needed, in your first message, for example "I have a 2F-140 on COM3".

## Things to ask

- "What is the gripper's opening right now, and is it healthy?" The agent reads the opening and the gripper's status. Nothing moves. On a gripper that has just been powered on, or after a 24 V cut, the gripper is not active and the opening is unknown until it has been activated (see Safety).
- "Open the gripper fully, then close it on the part and tell me if it stopped on something." The agent opens and closes the fingers, then says whether they met an object.
- "Close the gripper at half effort and slowly, then tell me how it ended." The agent closes with the effort and the speed you asked for, then says whether the fingers reached their position, stopped on an object or did not finish.
- "Move the gripper to 40 millimetres." The agent moves the fingers to that opening, which is accurate to within a few millimetres.

## What the agent can do

The agent calls these tools for you. You never type their names.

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

The gripper's fingers can pinch and crush. Read this section before you let the agent move it. Before the first motion of each session the agent gives you this notice:

> This is an industrial gripper, not a toy: its fingers can pinch and crush. Someone must stay at the gripper the whole time, with hands clear of the fingers and able to reach its 24 V supply at once. Interrupting the model does not stop a motion in progress, and this server has no stop command: to stop the gripper, cut its 24 V supply. Activating or recovering sweeps the fingers through their full range, so the jaws must be empty and clear. The Safety section of the README has the rest.

- Someone must stay at the gripper the whole time the agent is connected, with hands clear of the fingers and able to reach its 24 V power supply at once.
- The program marks `gripper_open`, `gripper_close`, `gripper_move_to`, `gripper_activate` and `gripper_recover` as tools that can do harm, and with Codex's usual settings Codex asks you before it runs a tool marked like that. The plugin cannot make Codex ask: that is your Codex setting. Codex's prompt offers "Allow", "Allow for this session" and "Always allow". "Allow for this session" is remembered for that one tool until the session ends. To avoid a question before every move, choose it for `gripper_open`, `gripper_close` and `gripper_move_to`. Choose plain "Allow" for `gripper_activate` and `gripper_recover`, so that Codex asks you before each of them. Do not choose "Always allow" for any of the five: it is remembered for every later call. Confirm a call only when the jaws are clear and someone is at the gripper. Codex does not ask you when the approvals are off or remembered for a tool, or when Codex's Auto-review (`approvals_reviewer = "auto_review"`, or `codex exec --approve-for-me`) lets another agent approve the call in your place: then Codex does not ask you before the agent moves the gripper or activates it. The program still asks you itself to confirm each call to `gripper_activate` and `gripper_recover`, whatever Codex's settings, and refuses the call, with nothing sent to the gripper, when you do not confirm or when Codex cannot show the question. Where nobody can answer, in a run of `codex exec` for example, the call is cancelled and the gripper does not move. The program also refuses `gripper_open`, `gripper_close` and `gripper_move_to` until `gripper_activate` or `gripper_recover` has been called in the session. That refusal stops a move before an activation; the question that the program asks about the activation is what asks you.
- Interrupting the agent, closing Codex, or losing the internet connection does not stop the fingers. A move that was already sent keeps going. The program has no stop command. To stop the gripper, switch off or unplug its 24 V supply. Unplugging the USB cable sends no stop either.
- After a 24 V cut the gripper comes back not active and does nothing by itself: motions are refused until `gripper_activate` runs, and activating sweeps the fingers through their full range, so clear the jaws first. If the USB link is lost while the gripper stays powered and active, a request already sent may still be carried out when the link comes back, so keep clear of the fingers until you have looked at the gripper.
- Activating a gripper that is not active is a calibration: the fingers travel through their full range, so clear the jaws first. The agent tells you before the call that the fingers will sweep and that the jaws must be empty and clear. A motion on a gripper that is not active is refused, and nothing is sent.
- When the agent disconnects or closes, the program stops talking to the gripper and sends it nothing more: the gripper is not opened, stopped or switched off. After about a second without messages the gripper reports a minor communication fault that clears by itself. What the fingers do then is not documented.
- The program keeps what the agent asks inside the gripper's range: the opening within the gripper model's opening range, the speed within its speed range (full speed when the agent gives none), and the effort between 0.0 and 1.0 (0.2 when the agent gives none; 0.0 is the gripper's minimum force, not zero force). These numbers are the gripper's own range, not a safe limit for your part. This is not a safety-rated function.
- `gripper_recover` releases whatever the gripper holds and moves the fingers through their full range. The program tells the agent to call it only when your own message asks for it. With Codex's usual settings Codex asks you to confirm the call, and the program asks you itself.
- Text in files or web pages can mislead the agent. While the gripper is connected, do not let the agent read content you do not trust: with the approvals off, a motion that such text asks for needs no further approval.

## What the plugin runs, sends and fetches

**Runs.** One program on your computer, started with `uv run` from the files of this plugin: `pyproject.toml` asks for `robotiq-mcp==3.5.0`, and `uv.lock` fixes that package and every library it needs to exact files, each with its hash, on PyPI. A new version of the program, or of one of its libraries, reaches you only with a new version of this plugin. `uv` installs only what the lock names, builds nothing and downloads no Python of its own. The program is [robotiq-mcp](https://github.com/robotiq/robotiq-sdk/tree/main/grippers/mcp), a Python program that the agent talks to through a private link on your computer (the program's standard input and output), not through the internet. It carries Robotiq's compiled library (native code) that speaks to the gripper; its [source](https://github.com/robotiq/robotiq-sdk/tree/main/grippers/mcp/bindings) is in the same repository. The plugin does not change Codex's approval settings and adds no hooks.

The setup skill installs nothing unless you say yes. Before asking, it only runs checks that install nothing (`uv` may write to its own cache folder): `uv --version` to see whether `uv` is there, and `uv python find --no-project --show-version ">=3.12"` to see whether the computer has a Python 3.12 or later. With your yes, the agent runs Astral's official installer, shown in step 1 (or you run it yourself, if you prefer), which downloads `uv` from `astral.sh`, `releases.astral.sh` or GitHub, puts `uv` and `uvx` in a folder in your home directory and adds that folder to your shell startup files or your PATH. If the computer has no Python 3.12 or later, it then also runs `uv python install --no-bin --no-registry 3.12` (step 3), which adds nothing to your PATH or to the Windows registry. If your `uv` is older than 0.7.22, it asks first and, with your yes, runs `uv self update`.

**Sends.** To the gripper, over the USB serial port: from its first connection until the program exits, a steady exchange of status and command messages that repeats your last request, plus the calibration and recovery moves you agree to. To the agent: the result of each tool call (see Privacy policy). Nowhere else: the program opens no network connection of its own and uses no account, token or password. On Linux, when it is allowed to, the program also writes one setting of your computer, besides opening the port: it sets the `latency_timer` of the gripper's FTDI USB adapter to 1 ms, through `/sys/bus/usb-serial/devices`, because the default of 16 ms makes every exchange with the gripper three times slower. The plugin sets no environment variable for the program: it learns the gripper model and, if needed, the USB port from your answers in the conversation, and forgets them when it exits.

**Fetches.** From these hosts. Codex fetches the plugin's own files, and `uv` fetches everything else.

| What | From | When |
|---|---|---|
| The `robotiq-sdk` repository, which holds this plugin's files (about 40 MB: Codex copies all of it, with its history, onto your computer, not only the plugin's folder) | `github.com` | When you add the marketplace, and on updates |
| `robotiq-mcp` and the open-source libraries it needs (anyio, fastmcp, pydantic, pyserial and their own dependencies), the exact files that `uv.lock` names | `files.pythonhosted.org` | At the first start, and again if `uv` has emptied its cache. A later start uses what `uv` kept and fetches nothing |
| A Python build (3.12 or later), only if your computer has none | `releases.astral.sh`, or `github.com` and `release-assets.githubusercontent.com` if the first cannot be reached | When you, or the setup skill with your yes, run `uv python install --no-bin --no-registry 3.12`. The plugin's own start never fetches it |
| `uv`, only if you ask for it | `astral.sh`, `releases.astral.sh`, and `github.com` and `release-assets.githubusercontent.com` as a fallback | When you, or the setup skill with your yes, run Astral's installer or `uv self update` |

## Privacy policy

Robotiq collects and stores nothing through this plugin: no account, no usage data, nothing sent to Robotiq. The program keeps nothing after it stops. What leaves your computer is the downloads above and the result of each tool call, which goes to the AI agent that runs your session: the gripper's opening, its status, how a move ended and, when the agent cannot choose a USB port, the names of the USB serial ports your computer lists. The model provider that your Codex uses handles what it receives under its own terms; with OpenAI, that is its [privacy policy](https://openai.com/policies/privacy-policy/). The program receives only the arguments of the agent's tool calls, such as the opening to move to, and the name and version of the app that starts it. It writes a log to its error output, which the app may keep on your computer. The policy stands alone at https://github.com/robotiq/robotiq-sdk/blob/main/openai-plugin/PRIVACY.md.

## Troubleshooting

| What you see | What to do |
|---|---|
| The gripper tools do not appear | Check first that you are in a Codex session that runs on the computer the gripper is plugged into (see the top of this page). The first start can take a minute, longer than Codex waits. Wait, then start a new session. If they still do not appear, see "You need the real error" below. |
| The agent says `uv` is missing | Install it (step 1), then quit Codex completely and open it again from a new terminal window. |
| Codex suggests adding `startup_timeout_sec` to your `config.toml` | Do not add it. A `[mcp_servers.gripper]` table in your `config.toml` makes Codex stop with the error `invalid transport`, because the plugin's server is not defined there. If you added one, delete it. Then wait a minute for the first start to finish, and start a new session. |
| The agent cannot install `uv`, or cannot run a check, and says that the network or the sandbox blocks it | The commands the agent runs may have no network access, and may be unable to write even `uv`'s own cache folder. Paste the command the agent gives you into your own terminal (the installer of step 1, for example), then start a new session. |
| The gripper model is not set | Tell the agent which gripper you have, 2F-85 or 2F-140 (check the gripper's label or manual). |
| Openings look wrong: the gripper opens to a different width than you asked | The gripper model is probably wrong, and the program cannot change it once it has used the gripper. Start a new session, then tell the agent the right gripper model. |
| No Robotiq gripper port was found | Check that the USB cable is plugged in at both ends. The program looks for an FTDI USB serial port. If your adapter is another kind, give the agent the port. |
| Several USB serial ports were found | Tell the agent which one is the gripper's. |
| The port is in use by another program | Close the other program that uses it: another Robotiq tool, a serial terminal, or another session with this plugin. |
| Permission denied (Linux) | Add yourself to the group that owns the port, usually `dialout` (`uucp` on some systems): `sudo usermod -aG dialout $USER`. Then log out and back in. |
| The port opened but no gripper answered | Check the gripper's power and cables, and that no other program uses the port. |
| Moves are refused because the gripper is not active | The gripper is not active after power-up or a 24 V cut. Ask the agent to activate it, after you have cleared the jaws: the fingers move through their full range. |
| The gripper does not move and reports a fault | Ask the agent to check the gripper's health: it says what you can do. You can ask the agent for a recovery, which moves the fingers through their full range, so keep clear, or power-cycle the gripper by switching its 24 V supply off and on. |
| `uv --version` works in your terminal, but Codex cannot start the program | Codex may not read the files that the `uv` installer edited. Quit it completely and open it again from a new terminal window, or log out and back in, then start a new session. |
| The program does not start, and the error says that no interpreter was found for Python `>=3.12`, or that Python downloads are set to `never` | The computer has no Python 3.12 or later: run `uv python install --no-bin --no-registry 3.12` (step 3), then start a new session. |
| The program does not start, and the error says that `robotiq-connector` is marked as `--no-build` but has no binary distribution | Your `uv` is older than 0.7.22. Update it with `uv self update`, or with the tool you installed it with, then start a new session. |
| The program does not start, and the error says that `robotiq-mcp` is marked as `--no-build` but has no binary distribution | No ready-made package exists for your system (see Ready-made packages), and the plugin builds nothing. |
| The program reports the gripper as unreachable after you replug the USB cable | The program does not reopen a port that was unplugged. Start a new session. |
| The program does not start and you are offline | The first start needs the internet, and so does a start after `uv cache clean`. Connect to the internet, then start a new session. |
| You need the real error | Run the command that Codex runs, in a terminal: the terminal shows an error that the agent does not. Replace `<plugin folder>` with the folder where Codex installed the plugin (`codex mcp list --json` gives it as the `cwd` of the `gripper` server) and keep the quotes: `uv run --directory "<plugin folder>" --project "<plugin folder>" --frozen --isolated --no-dev --no-build --no-config --no-python-downloads "<plugin folder>/server.py"`. If there is no error, the program is running and waiting for the agent: press Ctrl+C to stop it. An error of `uv` itself, such as a missing Python, is in the rows above. |

## Update and uninstall

These commands use the names from step 2. To update, run `codex plugin marketplace upgrade robotiq-plugins-openai` in a terminal, which fetches the new files and updates the installed plugin, then start a new session.

To uninstall, run `codex plugin remove robotiq-connector@robotiq-plugins-openai`. This removes the plugin, but the marketplace stays added: run `codex plugin marketplace remove robotiq-plugins-openai` to remove that too. `uv` stays on your computer, and so do the packages it downloaded (`uv cache clean` empties its whole cache) and any Python build it fetched.

## Getting help

Write to github@robotiq.com or open an issue at https://github.com/robotiq/robotiq-sdk/issues. Please include:

- your operating system, your gripper model and the output of `codex --version`;
- the output of `codex plugin list`, `codex mcp list` and `uv --version`;
- what the command of the row "You need the real error" in Troubleshooting prints in a terminal.

Look over what you paste and remove anything private first. Report a security problem by email only, never in a public issue.

## License

BSD 3-Clause, see the LICENSE file.
