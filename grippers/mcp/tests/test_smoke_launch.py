import importlib.util
import json
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "smoke_launch.py"

HANDSHAKE = {"serverInfo": {"name": "fake", "version": "1"}}
TOOLS = {"tools": [{"name": "gripper_list_grippers"}, {"name": "gripper_move_to"}]}
LISTING = {"structuredContent": {"result": [{"gripper_name": "g", "backend": "simulated"}]}}
HEALTH = {"structuredContent": {"gripper_name": "g", "reachable": True}}

FAKE_SERVER = """
import json, sys
answers = json.loads(sys.argv[1])
initialized = False
for line in sys.stdin:
    request = json.loads(line)
    if request.get("method") == "notifications/initialized":
        initialized = True
    if "id" not in request:
        continue
    if request["method"] != "initialize" and not initialized:
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32602, "message": "not initialized"}}), flush=True)
        continue
    key = request["method"]
    if key == "tools/call":
        key += ":" + request["params"]["name"]
    for message in answers[key]:
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **message}), flush=True)
"""


def serving(**overrides):
    answers = {
        "initialize": [{"result": HANDSHAKE}],
        "tools/list": [{"result": TOOLS}],
        "tools/call:gripper_list_grippers": [{"result": LISTING}],
        "tools/call:gripper_get_health": [{"result": HEALTH}],
    }
    answers.update(overrides)
    return [sys.executable, "-c", FAKE_SERVER, json.dumps(answers)]


def smoke(*command, environment=None, timeout=120):
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--", *command],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=environment,
    )


def load_script():
    spec = importlib.util.spec_from_file_location("smoke_launch_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def installed_command():
    path = shutil.which("robotiq-mcp", path=str(Path(sys.executable).parent))
    assert path is not None, "robotiq-mcp is not installed in this environment"
    return path


def test_the_script_accepts_the_installed_server_and_says_the_gripper_is_simulated(installed_command):
    done = smoke(installed_command)

    assert done.returncode == 0, done.stderr
    assert "simulated" in done.stdout


def test_the_script_keeps_the_simulation_when_the_caller_asks_for_a_real_gripper(installed_command):
    done = smoke(
        installed_command,
        environment={**os.environ, "ROBOTIQ_GRIPPER_SIMULATED": "0", "ROBOTIQ_GRIPPER_MODEL": "2f_140"},
    )

    assert done.returncode == 0, done.stderr


def test_the_script_accepts_a_server_with_the_right_answers_and_says_how_long_it_took():
    done = smoke(*serving())

    assert done.returncode == 0, done.stderr
    assert "gripper g is simulated" in done.stdout
    assert " s)" in done.stdout


def test_the_script_fails_and_shows_what_the_command_wrote_when_the_command_dies():
    done = smoke(sys.executable, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)")

    assert done.returncode == 1
    assert "boom" in done.stderr
    assert "exit code 3" in done.stderr


def test_the_script_fails_when_the_command_is_not_an_mcp_server():
    done = smoke(sys.executable, "-c", "print('hello')")

    assert done.returncode == 1
    assert "not valid JSON-RPC" in done.stderr
    assert "hello" in done.stderr


def test_the_script_fails_when_the_command_does_not_exist():
    done = smoke("robotiq-mcp-does-not-exist")

    assert done.returncode == 1
    assert "robotiq-mcp-does-not-exist" in done.stderr


def test_the_script_fails_cleanly_on_a_line_that_is_not_a_json_object():
    done = smoke(sys.executable, "-c", "print(123)")

    assert done.returncode == 1
    assert "not valid JSON-RPC" in done.stderr
    assert "Traceback" not in done.stderr


def test_the_script_does_not_take_a_request_of_the_server_for_the_answer():
    request = '{"jsonrpc": "2.0", "id": 1, "method": "ping"}'
    done = smoke(sys.executable, "-c", f"import sys; sys.stdin.readline(); print('{request}', flush=True)")

    assert done.returncode == 1
    assert "before it answered initialize" in done.stderr
    assert "Traceback" not in done.stderr


def test_the_script_fails_when_the_command_closes_its_output_and_does_not_exit():
    done = smoke(sys.executable, "-c", "import os, time; os.close(1); time.sleep(120)")

    assert done.returncode == 1
    assert "did not exit" in done.stderr


def test_the_script_fails_at_once_when_the_command_exits_and_a_child_keeps_its_output_open(tmp_path):
    release = tmp_path / "release"
    lingering = (
        "import os, sys, time\n"
        "stop = time.monotonic() + 300\n"
        "while not os.path.exists(sys.argv[1]) and time.monotonic() < stop:\n"
        "    time.sleep(0.05)\n"
    )
    command = (
        f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {lingering!r}, sys.argv[1]]); sys.exit(3)"
    )

    try:
        done = smoke(sys.executable, "-c", command, str(release))
    finally:
        release.touch()

    assert done.returncode == 1
    assert "exit code 3" in done.stderr


def test_the_script_fails_when_a_listed_tool_is_missing():
    done = smoke(*serving(**{"tools/list": [{"result": {"tools": [{"name": "gripper_list_grippers"}]}}]}))

    assert done.returncode == 1
    assert "gripper_move_to" in done.stderr


def test_the_script_fails_when_the_listing_of_the_grippers_is_an_error():
    done = smoke(*serving(**{"tools/call:gripper_list_grippers": [{"result": {"isError": True, "content": []}}]}))

    assert done.returncode == 1
    assert "gripper_list_grippers answered with an error" in done.stderr


@pytest.mark.parametrize(
    "grippers",
    [
        [],
        [{"gripper_name": "g", "backend": "sdk"}],
        [{"gripper_name": "g", "backend": "simulated"}, {"gripper_name": "h", "backend": "sdk"}],
        [{"gripper_name": "g", "backend": "sdk"}, {"gripper_name": "h", "backend": "simulated"}],
    ],
)
def test_the_script_fails_unless_the_one_gripper_is_simulated(grippers):
    done = smoke(
        *serving(**{"tools/call:gripper_list_grippers": [{"result": {"structuredContent": {"result": grippers}}}]})
    )

    assert done.returncode == 1
    assert "expected one simulated gripper" in done.stderr


@pytest.mark.parametrize(
    "answer",
    [
        {"result": {"isError": True, "content": [], **HEALTH}},
        {"result": {"structuredContent": {"reachable": False}}},
        {"result": {}},
    ],
)
def test_the_script_fails_when_the_health_of_the_gripper_is_an_error_or_not_reachable(answer):
    done = smoke(*serving(**{"tools/call:gripper_get_health": [answer]}))

    assert done.returncode == 1
    assert "gripper_get_health" in done.stderr


def test_the_script_does_not_take_the_answer_to_another_request_for_its_own():
    done = smoke(*serving(**{"tools/list": [{"id": 99, "result": {"tools": []}}, {"result": TOOLS}]}))

    assert done.returncode == 0, done.stderr


def test_the_script_skips_a_notification_that_comes_before_the_answer():
    done = smoke(*serving(**{"tools/list": [{"method": "notifications/message", "params": {}}, {"result": TOOLS}]}))

    assert done.returncode == 0, done.stderr


def test_the_script_reports_an_error_answer_with_the_name_of_the_method():
    done = smoke(*serving(initialize=[{"error": {"code": -1, "message": "no"}}]))

    assert done.returncode == 1
    assert "initialize failed" in done.stderr


def test_the_script_fails_at_once_on_an_error_that_names_no_request(capsys):
    script = load_script()
    script.TIMEOUT_SECONDS = 5
    unparsed = {"id": None, "error": {"code": -32700, "message": "Parse error"}}

    status = script.main(serving(initialize=[unparsed]))

    assert status == 1
    err = capsys.readouterr().err
    assert "initialize failed" in err
    assert "Parse error" in err


def test_the_script_fails_cleanly_on_an_answer_with_neither_a_result_nor_an_error():
    done = smoke(*serving(initialize=[{}]))

    assert done.returncode == 1
    assert "neither a result nor an error" in done.stderr
    assert "Traceback" not in done.stderr


def test_the_script_fails_cleanly_when_the_command_closes_its_input_before_it_answers():
    answer = (
        "import json, os, sys; sys.stdin.readline(); os.close(0); "
        "print(json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': {'serverInfo': {'name': 'f', 'version': '1'}}}), "
        "flush=True)"
    )

    done = smoke(sys.executable, "-c", answer)

    assert done.returncode == 1
    assert "before it answered tools/list" in done.stderr
    assert "Traceback" not in done.stderr


@pytest.mark.parametrize(
    "answers",
    [
        {"tools/list": [{"result": {"tools": [1]}}]},
        {"tools/call:gripper_list_grippers": [{"result": {"structuredContent": None}}]},
        {"tools/call:gripper_get_health": [{"result": {"structuredContent": None}}]},
    ],
)
def test_the_script_fails_cleanly_on_each_kind_of_unexpected_shape(answers):
    done = smoke(*serving(**answers))

    assert done.returncode == 1
    assert "does not have the expected shape" in done.stderr
    assert "Traceback" not in done.stderr


def test_the_script_fails_cleanly_and_shows_the_error_output_when_the_answer_has_an_unexpected_shape():
    answer = (
        "import json, sys; print('warned', file=sys.stderr); sys.stdin.readline(); "
        "print(json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': {}}), flush=True); sys.stdin.read()"
    )

    done = smoke(sys.executable, "-c", answer)

    assert done.returncode == 1
    assert "Traceback" not in done.stderr
    assert "does not have the expected shape" in done.stderr
    assert "warned" in done.stderr


def test_the_script_fails_after_the_timeout_when_the_command_never_answers(capsys):
    script = load_script()
    script.TIMEOUT_SECONDS = 1

    status = script.main([sys.executable, "-c", "import sys; sys.stdin.read()"])

    assert status == 1
    assert "no answer to initialize within 1 seconds" in capsys.readouterr().err


def test_the_script_prints_the_usage_and_fails_without_a_command():
    done = smoke()

    assert done.returncode != 0
    assert "usage" in done.stderr


def test_the_script_kills_a_command_that_ignores_the_closing_of_its_input():
    class Stubborn:
        killed = False
        stdin = types.SimpleNamespace(close=lambda: None)

        def wait(self, timeout=None):
            if self.killed:
                return -9
            assert timeout is not None, "waited without a bound for a command that does not exit"
            raise subprocess.TimeoutExpired("command", timeout)

        def kill(self):
            self.killed = True

    server = Stubborn()

    load_script().stop(server)

    assert server.killed
