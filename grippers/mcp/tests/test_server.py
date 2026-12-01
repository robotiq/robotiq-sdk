import asyncio
import json

import pytest
from fakes.gripper import LATCHED, MockGripperBackend, instant, service_of
from fastmcp import Client
from fastmcp.exceptions import ToolError

from robotiq_mcp import __version__
from robotiq_mcp.config import GRIPPER_NAME
from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.server import INSTRUCTIONS, build_mcp
from robotiq_mcp.service import GripperService


def mcp_of(gripper):
    return build_mcp(service_of(gripper))


@pytest.fixture
def gripper():
    return MockGripperBackend(object_width_mm=40.0, sleep_fn=instant)


@pytest.fixture
def mcp(gripper):
    return mcp_of(gripper)


@pytest.fixture
def tools(mcp):
    return {tool.name: tool for tool in asyncio.run(mcp.list_tools())}


def call(mcp, tool, **arguments):
    async def run():
        async with Client(mcp) as client:
            return (await client.call_tool(tool, arguments)).data

    return asyncio.run(run())


def test_every_tool_name_fits_in_sixty_four_characters(tools):
    assert all(len(name) <= 64 for name in tools)


def test_the_server_reports_the_version_of_the_package(mcp):
    assert mcp.version == __version__


def test_the_listing_gives_the_gripper(mcp):
    (info,) = call(mcp, "gripper_list_grippers")

    assert (info.gripper_name, info.max_opening_mm, info.backend) == (GRIPPER_NAME, 85.0, "mock")


def test_the_state_is_read_in_millimetres(mcp, gripper):
    gripper.opening_mm = 12.5

    state = call(mcp, "gripper_get_state", gripper_name=GRIPPER_NAME)

    assert (state.opening_mm, state.object_detected) == (12.5, False)


def test_the_health_is_returned_with_its_fault_and_recovery_flag():
    gripper = MockGripperBackend(health=LATCHED)

    health = call(mcp_of(gripper), "gripper_get_health", gripper_name=GRIPPER_NAME)

    assert (health.reachable, health.fault, health.fault_needs_recover) == (True, "gripper fault InternalFault", True)


@pytest.mark.parametrize("tool", sorted({"gripper_get_state", "gripper_get_health"}))
def test_an_unknown_gripper_comes_back_as_an_error_listing_the_known_ones(mcp, gripper, tool):
    arguments = {"position_mm": 40.0} if tool == "gripper_move_to" else {}

    with pytest.raises(ToolError, match=f"Unknown gripper 'left'. Available: {GRIPPER_NAME}"):
        call(mcp, tool, gripper_name="left", **arguments)

    assert gripper.calls == []


def test_a_discovery_failure_reaches_the_model_in_words():
    def find_nothing():
        raise DiscoveryError("The gripper model is not set. Ask the user which model they have.")

    with pytest.raises(ToolError, match="Ask the user which model they have"):
        call(build_mcp(GripperService(find_nothing)), "gripper_list_grippers")


def test_the_state_description_says_a_thin_part_goes_unseen(tools):
    assert "thin or flat part" in tools["gripper_get_state"].description


def test_the_reads_say_they_move_nothing(tools):
    for name in ("gripper_get_state", "gripper_get_health"):
        assert "moves nothing" in tools[name].description, name


def test_the_server_sends_its_instructions_to_the_client():
    mcp = mcp_of(MockGripperBackend())

    async def run():
        async with Client(mcp) as client:
            return client.instructions

    assert asyncio.run(run()) == INSTRUCTIONS


def test_every_argument_of_every_tool_is_described(tools):
    for name, tool in tools.items():
        for argument in tool.parameters.get("properties", {}):
            assert f"{argument}:" in tool.description, (name, argument)


def test_no_output_schema_offers_a_backend_that_only_the_tests_use(mcp):
    async def listed():
        async with Client(mcp) as client:
            return await client.list_tools()

    for tool in asyncio.run(listed()):
        assert "mock" not in json.dumps(tool.output_schema), tool.name


def test_the_state_description_says_the_opening_is_null_until_the_gripper_is_activated(tools):
    assert "not activated" in tools["gripper_get_state"].description
