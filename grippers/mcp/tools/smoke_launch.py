#!/usr/bin/env python3
"""Start the MCP server from a command and check that it answers.

The command is what a client runs: the installed `robotiq-mcp`, or the `uv run` launcher of the plugin. The server
starts with a simulated 2F-85, so no gripper and no serial port are needed. The script sends the MCP handshake,
lists the tools, asks for the grippers and for the health of the first one, then closes the server's input. It
reads nothing but the standard library, so it runs outside the server's environment, on Linux, macOS and Windows.

It speaks the protocol by hand instead of using the client of the server's own library, for two reasons. A launcher
that writes to stdout before the server speaks (`uvx` does while it installs) is named at once, with the line it
wrote, where that client ends in a timeout with an empty message. And a client from another library cannot share a
mistake with the server.

    python3 tools/smoke_launch.py -- uvx --find-links dist robotiq-mcp==X.Y.Z
"""

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time

TIMEOUT_SECONDS = 300
POLL_SECONDS = 1
EXIT_WAIT_SECONDS = 5
SHUTDOWN_WAIT_SECONDS = 10
EXPECTED_TOOLS = {"gripper_list_grippers", "gripper_move_to"}
ENVIRONMENT = {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_SIMULATED": "1"}
PROTOCOL_VERSION = "2025-06-18"


class SmokeFailure(Exception):
    pass


def read_lines(stream, lines):
    for line in stream:
        lines.put(line)
    lines.put(None)


def send(server, message):
    try:
        server.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
        server.stdin.flush()
    except OSError:
        pass


def exit_code(server):
    try:
        return server.wait(timeout=EXIT_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        server.kill()
        raise SmokeFailure("the command closed its output but did not exit") from None


def next_line(server, lines, deadline, method):
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SmokeFailure(f"no answer to {method} within {TIMEOUT_SECONDS} seconds")
        try:
            line = lines.get(timeout=min(remaining, POLL_SECONDS))
        except queue.Empty:
            if server.poll() is None:
                continue
            line = None
        if line is None:
            raise SmokeFailure(f"the command ended (exit code {exit_code(server)}) before it answered {method}")
        return line


def request(server, lines, deadline, identifier, method, params=None):
    send(server, {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params or {}})
    while True:
        line = next_line(server, lines, deadline, method)
        try:
            message = json.loads(line)
        except ValueError:
            message = None
        if not isinstance(message, dict):
            raise SmokeFailure(f"the command wrote a line that is not valid JSON-RPC: {line!r}")
        names_no_request = "error" in message and message.get("id") is None
        if "method" in message or (message.get("id") != identifier and not names_no_request):
            continue
        if "error" in message:
            raise SmokeFailure(f"{method} failed: {message['error']}")
        if "result" not in message:
            raise SmokeFailure(f"the answer to {method} has neither a result nor an error: {message}")
        return message["result"]


def check(server, lines):
    started = time.monotonic()
    deadline = started + TIMEOUT_SECONDS
    info = request(
        server,
        lines,
        deadline,
        1,
        "initialize",
        {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "smoke_launch", "version": "0"},
        },
    )["serverInfo"]
    send(server, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    names = {tool["name"] for tool in request(server, lines, deadline, 2, "tools/list")["tools"]}
    missing = EXPECTED_TOOLS - names
    if missing:
        raise SmokeFailure(f"the tools {sorted(missing)} are not listed; the server lists {sorted(names)}")
    listing = request(server, lines, deadline, 3, "tools/call", {"name": "gripper_list_grippers", "arguments": {}})
    if listing.get("isError"):
        raise SmokeFailure(f"gripper_list_grippers answered with an error: {listing}")
    grippers = listing.get("structuredContent", {}).get("result") or []
    if [gripper.get("backend") for gripper in grippers] != ["simulated"]:
        raise SmokeFailure(f"expected one simulated gripper, got {grippers}")
    name = grippers[0]["gripper_name"]
    health = request(
        server, lines, deadline, 4, "tools/call", {"name": "gripper_get_health", "arguments": {"gripper_name": name}}
    )
    if health.get("isError") or not health.get("structuredContent", {}).get("reachable"):
        raise SmokeFailure(f"gripper_get_health did not find the simulated gripper {name}: {health}")
    elapsed = time.monotonic() - started
    print(f"{info['name']} {info['version']}: {len(names)} tools, gripper {name} is simulated ({elapsed:.1f} s)")


def stop(server):
    try:
        server.stdin.close()
    except OSError:
        pass
    try:
        server.wait(timeout=SHUTDOWN_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait()


def main(command):
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as errors:
        try:
            server = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
                env={**os.environ, **ENVIRONMENT},
            )
        except OSError as error:
            print(f"cannot start {command[0]}: {error}", file=sys.stderr)
            return 1
        lines = queue.Queue()
        threading.Thread(target=read_lines, args=(server.stdout, lines), daemon=True).start()
        failure = None
        try:
            check(server, lines)
        except SmokeFailure as error:
            failure = error
        except (KeyError, TypeError, AttributeError) as error:
            failure = SmokeFailure(f"an answer of the command does not have the expected shape: {error!r}")
        finally:
            stop(server)
        if failure is None:
            return 0
        errors.seek(0)
        written = errors.read().strip()
        print(f"FAILED: {failure}", file=sys.stderr)
        if written:
            print(f"--- what the command wrote on its error output ---\n{written}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments[:1] == ["--"]:
        arguments = arguments[1:]
    if not arguments:
        sys.exit("usage: smoke_launch.py -- COMMAND [ARGUMENT...]")
    sys.exit(main(arguments))
