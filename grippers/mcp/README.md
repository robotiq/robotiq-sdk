# robotiq-mcp

MCP server that lets Claude Code or Codex open, close, move, read and recover a Robotiq 2F
gripper over a serial port (RS-485), usually through a USB adapter. It speaks MCP over
stdio and drives it through
compiled Python bindings of the SDK, which the package carries as a private module
(`grippers/mcp/bindings`).

**Claude Code and Codex are the supported clients**, running on the computer the gripper is
plugged into. Claude chat in a browser or a mobile app and Claude Code on the web run on
Anthropic's servers, which cannot reach a USB port; ChatGPT in a browser or a mobile app and
Codex cloud tasks run on OpenAI's servers, which cannot either. Cowork and chat in the Claude
desktop app are not supported. Cowork runs commands in a virtual machine, not on the computer,
so it cannot install `uv`, which the server needs. Each client has its own plugin in this
repository: [for Claude Code](https://github.com/robotiq/robotiq-sdk/tree/main/claude-plugin/robotiq-connector)
and [for Codex](https://github.com/robotiq/robotiq-sdk/tree/main/openai-plugin/robotiq-connector).
The sections below are written for Claude Code; with Codex, follow the README of its plugin, which
says how Codex's own approval questions apply.

Another client can still start the server. The server asks the user to confirm an activation or a
recovery itself, so that does not depend on the client (see [Safety](#safety)).

No gripper at hand? See [Try it without a gripper](#try-it-without-a-gripper).

## Requirements

- Linux, macOS or Windows. CI builds the package and starts the server with a simulated gripper on all
  three (macOS on release tags and once a week, not on pull requests). A real gripper has been driven
  through Claude Code on all three. The busy-port message is untried on macOS and Windows.
- Python 3.12 or later.
- `uv`, which downloads and starts the package. Ready-made packages exist for Linux with glibc on
  x86_64, macOS (Apple silicon and Intel) and Windows on x86_64. On any other platform `uv` builds the
  package from its source, which needs a C++ toolchain and CMake 3.26 or later.

## Try it in Claude Code

```
claude mcp add robotiq -e ROBOTIQ_GRIPPER_MODEL=2f_85 -- uvx robotiq-mcp
```

The first start downloads the package and its dependencies, which can take a minute. If the client
stops waiting, start it again: what was already downloaded is kept.

## Run it from a checkout of the repository

For work on the server itself. It needs `uv`, a C++ toolchain and CMake 3.26 or later. From the
root of the repository:

```
claude mcp add robotiq -e ROBOTIQ_GRIPPER_MODEL=2f_85 -- uv run --directory grippers/mcp robotiq-mcp
```

The first start builds the bindings, which are part of this package, with a C++
toolchain. It takes about a minute: run `uv sync --directory grippers/mcp` once
beforehand so that the client does not wait for it. Later starts reuse the build, and
`uv run` rebuilds it after a change to the C++ sources, to the SDK or to `VERSION`.
If the module file was deleted (`git clean -x` does it), `uv run` does not notice:
run it once with `--reinstall-package robotiq-mcp`.

## Try it without a gripper

The simulation is for trying the server, and for reviewing it, when no gripper is at hand: it
shows that the server starts, that the tools answer and how the AI agent behaves with them. It
says nothing about how a real gripper moves, grips or releases, and it is not a substitute for
a test on one.

```
claude mcp add robotiq-simulated -e ROBOTIQ_GRIPPER_MODEL=2f_85 -e ROBOTIQ_GRIPPER_SIMULATED=1 -- uvx robotiq-mcp
```

Then try:

- "Which grippers are connected, and which backend answers?"
- "Close the gripper, then tell me its opening and whether it is healthy."
- "Move the gripper to 40 mm and tell me what it reached."

To stop, run `claude mcp remove robotiq-simulated`.

The SDK's own simulated gripper stands in for the device, so no port is needed and nothing
moves. The listing reports the backend `simulated` under the name `gripper_simulated`, and every
result carries the backend. Check that before relying on it: a mistyped value of the variable, and
a mistyped name that starts with `ROBOTIQ_GRIPPER_SIM`, are refused, but any other mistyped
variable name is not caught, and a real gripper is used if one is connected.

The simulated gripper starts like one that was just powered: it is not active, so its first
motion is refused until `gripper_activate` has run. The instructions of the simulated server tell
the model to call it without asking the user, since no finger moves for real. The simulated server
gives no safety notice and its tools carry no mark that makes Claude Code ask (see
[Safety](#safety)): Claude Code's usual permission settings apply.

Keep the simulated server under its own name and do not allow-list its tools: a permission rule
belongs to the server's name, so it would still apply if that name were later pointed at a real
gripper. To use hardware, add the server again under another name.

What the simulation does not show: it has no travel time, so every motion ends after about a
quarter of a second whatever the speed and the effort; nothing in it stands between the fingers
or raises a fault, so `stopped_on_object` does not occur and `gripper_recover` is refused; and
openings come back rounded the way the gripper's registers round them (asking for 40 mm
reports about 40.07 mm). It runs on Linux, macOS and Windows: the launch test that drives it
through the installed command runs on Linux in CI, and the wheel workflow starts the simulated
server from the wheel on all three systems.

## Configuration

The model and the port can be given in two ways: by whoever runs the server, with the
variables below, or in the conversation, where the agent asks the user and calls
`gripper_configure`. Values given with `gripper_configure` replace the variables.

| Variable | Meaning |
|---|---|
| `ROBOTIQ_GRIPPER_MODEL` | `2f_85` or `2f_140`. The Hand-E names `hand_e`, `hand_e_100` and `hand_e_c10` are accepted and not tested. Without it, the agent asks which gripper the user has. |
| `ROBOTIQ_GRIPPER_PORT` | Optional. The serial port of the gripper. Without it, the one FTDI USB serial port found is used; zero or several is an error that lists the ports and tells the agent to ask. Ignored when `ROBOTIQ_GRIPPER_SIMULATED` is `1`. |
| `ROBOTIQ_GRIPPER_SIMULATED` | Optional. `1` for a simulated gripper, which uses no port (a port given to `gripper_configure` is neither checked nor stored) and still needs a model, from `ROBOTIQ_GRIPPER_MODEL` or `gripper_configure`; `0`, empty or unset for a real one. Any other value, and any other name that starts with `ROBOTIQ_GRIPPER_SIM`, is refused, so that a mistyped value or name never selects a real gripper by accident. |

A change to one of these variables applies once the server is reconnected (in Claude Code, run
`/mcp`) or the client is restarted. `gripper_configure` accepts a serial port that the
computer lists (also by its stable name, such as one in `/dev/serial/by-id`) or a device file such
as a pseudo-terminal, and it says what it replaced. What it sets applies at the next call that
needs the gripper, and lasts until the server stops: it is not saved, so after a restart
the agent asks again unless the variables are set.

## Tools

| Tool | What it does |
|---|---|
| `gripper_list_grippers` | Name, model, backend (`sdk` or `simulated`), fully-open width and finger speed range. Does not contact the gripper. |
| `gripper_configure` | Name the gripper model and, when needed, the serial port. Sends nothing to the gripper and moves nothing. Refused once the gripper has been used: restart the server first. |
| `gripper_get_state` | Opening in millimetres and the gripper's own object detection. |
| `gripper_get_health` | Reachable, active, fault, and whether a recovery is needed. |
| `gripper_open`, `gripper_close`, `gripper_move_to` | Move the fingers. Return an `outcome`: `reached`, `stopped_on_object`, `incomplete` or `refused`. |
| `gripper_activate` | Activate a gripper that is not active, and the way the user confirms the safety notice. The model gives the user the notice and then calls it, and the user is asked to confirm the call (see [Safety](#safety)). The motion tools are refused until the user has confirmed it once in a session, even on a gripper that is already active, where it moves nothing. On a gripper that is not active it calibrates by moving the fingers through their full range, so the jaws must be empty and clear. Refused while a major fault is latched and when the user does not confirm. The simulated server needs neither the notice nor the confirmation. |
| `gripper_recover` | Reset a gripper that reports a latched major fault: it releases anything the gripper holds and sweeps the fingers, so clear the jaws first if you can. If an object stays between the fingers, the sweep calibrates on it: power-cycle the gripper and activate it again with the jaws clear. The model calls it only when the user's own message asks for it, and the user is asked to confirm the call (see [Safety](#safety)). Refused when no fault is latched and when the user does not confirm. |

## Example prompts

- "What is the opening of the gripper right now, and is it healthy?"
- "Open the gripper fully, then close it on the part and tell me if it stopped on something."
- "Close the gripper at half effort and slowly, then tell me how it ended."

## Behaviour to know

- The connection opens at the first tool that needs it. Neither reads nor motions
  activate the gripper: a motion on a gripper that is not active (after power-up, or
  after a 24 V cut) is refused, and `gripper_get_state` reports no opening, until
  `gripper_activate` has run its calibration, which moves the fingers through their
  full range. On a real gripper the motion tools are also refused until the user has
  confirmed the safety notice once in the session, even if the gripper is already active.
  The server's instructions tell the model to give the user the notice (it is quoted in
  [Safety](#safety)) and to call `gripper_activate`: the user is asked to confirm the
  call, and on a gripper that is already active nothing moves. A call to `gripper_recover`
  that the user confirms counts as the confirmation too. After that the model carries out
  what the user asks without asking for each motion. When the gripper is not active, the model also tells the
  user that the fingers will sweep and the jaws must be empty and clear. The model calls
  `gripper_recover`, for a latched major fault, only when the user's own message asks for
  it; otherwise it reports the fault, and the user can ask for it or power-cycle the
  gripper, which then comes back not activated. A server run with
  `ROBOTIQ_GRIPPER_SIMULATED=1` tells the model to call the activation without asking,
  drops the warnings about the fingers and requires no confirmation, since nothing real
  moves.
- Opening, speed and effort are limited by the server whatever the model asks for:
  the opening to the model's range, the speed to the model's speed range (full
  speed when omitted), the effort to 0.0 to 1.0 (0.2 when omitted). Every clamp is
  said in the result's `detail`.
- `incomplete` means the call stopped waiting (after 10 s) or that a major fault
  latched during the motion. Nothing is cancelled: a timed-out motion stays in force
  and the fingers may still move later. An activation that timed out may still be
  calibrating. This server has no stop command; another motion replaces a motion.
- `reached` with `object_detected: false` does not prove that nothing is held: a thin
  or flat part near the closed end may not be detected, and the opening cannot reveal
  it either. `object_detected` is null when the motion did not finish or was refused.
- Openings assume the parallel-finger mode of a 2F: around a round object they are not
  an object width.
- One motion at a time per gripper; parallel tool calls wait for each other. A call
  that the client cancels while it waits never starts; a call already running is not
  stopped.
- Closing the client during a call does not stop the fingers. The server exits once the
  call returns, which can take up to about 15 s (an activation) or 10 s (a motion).
- Logs go to stderr.

## Troubleshooting

A connection that failed is tried again at the next tool call, so fixing the cause is
enough. A change to the environment variables needs a reconnect; a model or a port given with
`gripper_configure` applies at the next call that needs the gripper, until the gripper has been
used.

| Message or symptom | What to do |
|---|---|
| The gripper model is not set | The agent asks which gripper the user has and calls `gripper_configure`. To set it once for every session, set `ROBOTIQ_GRIPPER_MODEL` in the server's configuration, then reconnect. |
| `ROBOTIQ_GRIPPER_SIMULATED` is '…', which is neither 1 nor 0 | Set it to `1` for the simulation, or remove it for a real gripper, then reconnect. |
| … looks like a mistyped `ROBOTIQ_GRIPPER_SIMULATED` | Correct the variable name, or remove it for a real gripper, then reconnect. |
| No Robotiq gripper port was found | Plug in the gripper's USB cable, or give the agent the port: it calls `gripper_configure`. To set it for every session, set `ROBOTIQ_GRIPPER_PORT`. No gripper at hand? See [Try it without a gripper](#try-it-without-a-gripper). |
| Several FTDI USB serial ports were found | Tell the agent which port is the gripper's: it calls `gripper_configure`. To set it for every session, set `ROBOTIQ_GRIPPER_PORT`. |
| The port is in use by another program | Close the other MCP server, Robotiq tool or serial terminal. |
| Permission denied | On Linux, add the user to the group that owns the port, usually `dialout` (`uucp` on some distributions), then log out and back in. |
| The port opened but no gripper answered | Check that the gripper is powered and plugged in, and that no other program is using the port. |
| `reachable` is false | The link is down. It comes back by itself when the gripper answers; if the cable was unplugged and plugged back in, reconnect the server (`/mcp`) or restart the client. |

## Safety

The fingers can pinch and crush: keep hands, and anything that must not be pinched,
clear of them while the agent is connected. Interrupting the agent does not stop a motion
in progress and this server has no stop command. To stop the gripper, cut its 24 V
supply; unplugging the USB cable sends no stop, and a request already sent may keep
running. When the agent disconnects or the server exits, nothing is sent to the gripper: it
is not opened, stopped or deactivated, the SDK only stops talking to it. After about a
second without messages the gripper reports a minor communication fault that clears by
itself; what the fingers do is not documented here. This is
not a safety-rated function: the user stays present and able to cut the power. The
limits the server applies are the gripper's own range, not a safe bound for a given
part. On a real gripper the user confirms a safety notice once per session. The notice:

> This is an industrial gripper, not a toy: its fingers can pinch and crush. Someone must stay at the gripper the whole time, with hands clear of the fingers and able to reach its 24 V supply at once. Interrupting the model does not stop a motion in progress, and this server has no stop command: to stop the gripper, cut its 24 V supply. Activating or recovering sweeps the fingers through their full range, so the jaws must be empty and clear. The Safety section of the README has the rest.

The model gives it before it calls `gripper_activate`. The server asks the user to confirm every call
to `gripper_activate` and to `gripper_recover` itself, in every client and whatever the client's own
approval settings say: the call returns a form with the safety rules, the name of the gripper and a
box that starts unticked, and the command runs only when the user ticks the box. A no, a cancelled
question, a form the client fails to answer and a client that cannot show a form all get the
`refused` outcome, and its detail says that nothing was sent to the gripper. A call that would be
refused anyway (a recovery when no fault is latched, an activation while one is, a gripper that
cannot be reached) gets that refusal without a question, and does not confirm the notice.
The server also marks both tools (`_meta["anthropic/requiresUserInteraction"]`), so a client which
honours the mark asks for its own approval before the call. Claude Code 2.1.246 or later does: in
every permission mode, auto and bypass included, with no "always allow", and it denies the call
where nobody can answer (`-p`, `dontAsk`). The user is then asked twice, and remembering or
allow-listing the client's approval does not skip the server's question. The motion tools are
refused until `gripper_activate` or `gripper_recover` has been confirmed once in the session, so the
confirmation cannot be skipped by calling a motion first. After it the server asks nothing more:
whether the client asks before each motion depends on the user's own permission settings, and in
Claude Code's auto mode it does not.
After a 24 V cut the gripper comes back not activated and does nothing by itself (seen on
a 2F-85 after a short cut, with the server left running and no reconnect needed): motions
are refused until the activation (`gripper_activate`), which the user confirms and which sweeps the
fingers through their full range, so clear the jaws first. When the link is lost while the
gripper stays powered and active (the USB or RS-485 side), a request already sent may still
be carried out when the link comes back; that case has not been tried on a bench.

## Privacy Policy

The server collects and stores no data, shares nothing with a third party and keeps
nothing after it exits. It makes no network connection of its own: no name lookup and no
outgoing connection (the update check of its framework is switched off). Usage: what a
tool returns, including the USB serial ports found when none can be chosen, goes to the agent
as the result of the call, and the server's logs go to stderr, which the client may keep.
Contact: support@robotiq.com.

## Versioning

The version is the repository's `VERSION`. What counts as the documented API: the tool
names and their arguments, the `outcome` values, the result field names, the `backend`
values `sdk` and `simulated`, and the environment variables. The wording of the
descriptions and of `detail` is for the model, not for parsers. The compiled bindings
the package carries (`robotiq_mcp._core`) are private to it and not part of this API.

## License

BSD 3-Clause, the license of the repository (`LICENSE` at its root).

## Tests

```
uv run --directory grippers/mcp pytest
```

They run without hardware, on the simulated gripper of the SDK and on a test double.

To start the server from any command and check that it answers with a simulated gripper, run
`python3 grippers/mcp/tools/smoke_launch.py -- COMMAND [ARGUMENT...]`, for example a `uvx` command line.
