import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from fastmcp.exceptions import ToolError

from robotiq_mcp.defaults import GRIPPER_NAME, SIMULATED_BACKEND

STEPS = ("gripper_get_health", "gripper_get_state", "gripper_activate", "gripper_close", "gripper_recover")
ENTRY_POINT = shutil.which("robotiq-mcp", path=str(Path(sys.executable).parent))


@pytest.fixture(autouse=True)
def installed_command():
    assert ENTRY_POINT is not None, "robotiq-mcp is not installed in this environment"


def run_against_the_server(environment, interaction):
    async def run():
        async with Client(StdioTransport(command=ENTRY_POINT, args=[], env=environment)) as client:
            return await interaction(client)

    return asyncio.run(run())


def test_the_installed_command_serves_the_tools_over_stdio():
    async def interaction(client):
        names = {tool.name for tool in await client.list_tools()}
        listing = (await client.call_tool("gripper_list_grippers", {})).data
        return names, listing

    names, (info,) = run_against_the_server({"ROBOTIQ_GRIPPER_MODEL": "2f_85"}, interaction)

    assert "gripper_move_to" in names and len(names) == 9
    assert (info.model, info.max_opening_mm, info.backend) == ("2f_85", 85.0, "sdk")


def test_a_simulated_gripper_answers_through_the_installed_command_and_needs_no_port():
    environment = {
        "ROBOTIQ_GRIPPER_MODEL": "2f_85",
        "ROBOTIQ_GRIPPER_SIMULATED": "1",
        "ROBOTIQ_GRIPPER_PORT": "/dev/robotiq-does-not-exist",
    }

    async def interaction(client):
        listing = (await client.call_tool("gripper_list_grippers", {})).structured_content["result"][0]
        target = {"gripper_name": listing["gripper_name"]}
        answers = {name: (await client.call_tool(name, target)).structured_content for name in STEPS}
        return listing, answers

    listing, answers = run_against_the_server(environment, interaction)

    assert (listing["gripper_name"], listing["backend"]) == (f"{GRIPPER_NAME}_{SIMULATED_BACKEND}", SIMULATED_BACKEND)
    assert all(answer["backend"] == SIMULATED_BACKEND for answer in answers.values())
    assert answers["gripper_get_health"]["reachable"] is True
    assert answers["gripper_get_state"]["opening_mm"] is None
    assert answers["gripper_activate"]["outcome"] == "activated"
    assert (answers["gripper_close"]["outcome"], answers["gripper_close"]["achieved_opening_mm"]) == ("reached", 0.0)
    assert answers["gripper_recover"]["outcome"] == "refused"


def test_a_missing_model_is_explained_by_the_tool_and_does_not_stop_the_server():
    async def interaction(client):
        with pytest.raises(ToolError) as error:
            await client.call_tool("gripper_list_grippers", {})
        return str(error.value), len(await client.list_tools())

    message, tool_count = run_against_the_server({}, interaction)

    assert "Ask the user which Robotiq gripper model they have" in message
    assert tool_count == 9


def test_a_port_that_does_not_exist_is_explained_at_the_first_tool_that_needs_the_gripper():
    environment = {"ROBOTIQ_GRIPPER_MODEL": "2f_85", "ROBOTIQ_GRIPPER_PORT": "/dev/robotiq-does-not-exist"}

    async def interaction(client):
        with pytest.raises(ToolError) as error:
            await client.call_tool("gripper_get_health", {"gripper_name": "gripper"})
        return str(error.value)

    assert "/dev/robotiq-does-not-exist" in run_against_the_server(environment, interaction)


def test_nothing_but_json_rpc_goes_to_stdout():
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }

    done = subprocess.run(
        [ENTRY_POINT],
        input=json.dumps(initialize) + "\n",
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "ROBOTIQ_GRIPPER_MODEL": "2f_85"},
    )

    assert done.stdout
    assert all(json.loads(line)["jsonrpc"] == "2.0" for line in done.stdout.splitlines())


def test_a_user_can_name_the_model_in_the_conversation_and_a_port_that_does_not_exist_is_refused():
    async def interaction(client):
        with pytest.raises(ToolError) as missing:
            await client.call_tool("gripper_list_grippers", {})
        configured = (await client.call_tool("gripper_configure", {"model": "2f_140"})).data
        (info,) = (await client.call_tool("gripper_list_grippers", {})).data
        with pytest.raises(ToolError) as refused:
            await client.call_tool("gripper_configure", {"model": "2f_140", "port": "/dev/robotiq-does-not-exist"})
        return str(missing.value), configured, info, str(refused.value)

    missing, configured, info, refused = run_against_the_server({}, interaction)

    assert "gripper_configure" in missing
    assert (configured.model, configured.port) == ("2f_140", None)
    assert info.model == "2f_140" and info.max_opening_mm == 140.0
    assert "/dev/robotiq-does-not-exist is not a serial port on this computer" in refused
