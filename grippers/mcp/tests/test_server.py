import asyncio
import json
import math
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import fastmcp
import pytest
from fakes.gripper import (
    HEALTHY,
    INACTIVE,
    LATCHED,
    LATCHED_BUT_UNREACHABLE,
    MockGripperBackend,
    instant,
    says_yes,
    service_of,
)
from fakes.locks import HANG_CAP_S
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError

from robotiq_mcp import __version__, server
from robotiq_mcp import _core as sdk
from robotiq_mcp.backend import RECOVERY_EFFECT, SAFETY_NOTICE, SWEEP_WARNING, BackendActivation, BackendState
from robotiq_mcp.defaults import DEFAULT_EFFORT, GRIPPER_NAME, REAL_BACKEND, SIMULATED_BACKEND
from robotiq_mcp.discovery import discover_grippers
from robotiq_mcp.errors import DiscoveryError
from robotiq_mcp.models import GripperConfiguration, GripperMotionResult
from robotiq_mcp.sdk_backend import NOT_ACTIVE_MOTION, SdkBackend
from robotiq_mcp.server import (
    ACTIVATE_WHEN,
    ACTIVATE_WHEN_SIMULATED,
    INSTRUCTIONS,
    NOTICE_BEFORE_ACTIVATING,
    NOTICE_ROLE,
    OBJECT_STAYS_IN_THE_JAWS,
    RECOVER_ON_REQUEST,
    RECOVER_WHEN,
    SIMULATED_INSTRUCTIONS,
    Finite,
    build_mcp,
    main,
)
from robotiq_mcp.service import NOTICE_NOT_CONFIRMED, GripperService

EXPECTED_TOOLS = {
    "gripper_list_grippers",
    "gripper_get_state",
    "gripper_open",
    "gripper_close",
    "gripper_move_to",
    "gripper_get_health",
    "gripper_recover",
    "gripper_configure",
    "gripper_activate",
}
MOTIONS = {"gripper_open", "gripper_close", "gripper_move_to"}
CONSENT_TOOLS = {"gripper_activate", "gripper_recover"}
USER_APPROVAL_KEY = "anthropic/requiresUserInteraction"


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
    return tools_of(mcp)


@pytest.fixture
def queue(monkeypatch):
    signals = SimpleNamespace(waiting=asyncio.Event(), abandoned=asyncio.Event())

    class SignallingLock(asyncio.Lock):
        async def acquire(self):
            if self.locked():
                signals.waiting.set()
            try:
                return await super().acquire()
            except asyncio.CancelledError:
                signals.abandoned.set()
                raise

    monkeypatch.setattr(server, "asyncio", SimpleNamespace(Lock=SignallingLock))
    return signals


def call(mcp, tool, **arguments):
    async def run():
        async with Client(mcp, elicitation_handler=says_yes) as client:
            return (await client.call_tool(tool, arguments)).data

    return asyncio.run(run())


def listed_on_the_wire(mcp):
    async def listed():
        async with Client(mcp) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    return asyncio.run(listed())


def test_the_server_offers_the_nine_tools_and_nothing_else(tools):
    assert set(tools) == EXPECTED_TOOLS


def test_every_tool_name_fits_in_sixty_four_characters(tools):
    assert all(len(name) <= 64 for name in tools)


def test_every_tool_has_a_title_on_the_wire_and_says_whether_it_reads_or_changes_things(mcp):
    for tool in listed_on_the_wire(mcp).values():
        assert tool.title, tool.name
        assert tool.annotations.title == tool.title, tool.name
        assert isinstance(tool.annotations.read_only_hint, bool), tool.name
        assert isinstance(tool.annotations.destructive_hint, bool), tool.name


def test_the_titles_of_the_two_tools_that_sweep_the_fingers_say_so(mcp):
    listed = listed_on_the_wire(mcp)

    assert "sweep" in listed["gripper_activate"].title
    assert "sweep" in listed["gripper_recover"].title


def test_every_gripper_tool_requires_a_target_the_configuration_a_model_and_a_move_a_position(tools):
    for name, tool in tools.items():
        if name not in {"gripper_list_grippers", "gripper_configure"}:
            assert "gripper_name" in tool.parameters["required"], name
    assert "position_mm" in tools["gripper_move_to"].parameters["required"]
    assert tools["gripper_configure"].parameters["required"] == ["model"]


WHEN_TO_CALL = ("Use it when", "Call it before", "Call this before", "call it only when")


def test_every_tool_description_says_when_to_call_the_tool(tools):
    for name, tool in tools.items():
        text = words(tool.description)
        assert any(phrase in text for phrase in WHEN_TO_CALL), name


def test_the_open_description_does_not_promise_that_a_grip_is_released(tools):
    description = tools["gripper_open"].description
    assert "releasing anything it holds" not in description
    assert "pass a high effort" in description


def test_the_instructions_say_that_an_incomplete_motion_is_not_cancelled():
    assert "incomplete" in INSTRUCTIONS
    assert "nothing was cancelled" in INSTRUCTIONS


def test_the_recovery_says_it_releases_what_the_gripper_holds_and_when_it_applies(tools):
    description = tools["gripper_recover"].description
    assert "releases anything the gripper holds" in description
    assert "fault_needs_recover=true" in description
    assert "incomplete" in description


def test_the_instructions_name_the_unit_and_what_an_incomplete_motion_means():
    assert "millimetres" in INSTRUCTIONS
    assert "incomplete" in INSTRUCTIONS


def test_the_server_reports_the_version_of_the_package(mcp):
    assert mcp.version == __version__


def test_the_listing_gives_the_gripper(mcp):
    (info,) = call(mcp, "gripper_list_grippers")

    assert (info.gripper_name, info.max_opening_mm, info.backend) == (GRIPPER_NAME, 85.0, "mock")


def test_the_state_is_read_in_millimetres(mcp, gripper):
    gripper.opening_mm = 12.5

    state = call(mcp, "gripper_get_state", gripper_name=GRIPPER_NAME)

    assert (state.opening_mm, state.object_detected) == (12.5, False)


def test_a_close_on_an_object_reports_it(mcp):
    result = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert (result.outcome, result.object_detected, result.achieved_opening_mm) == ("stopped_on_object", True, 40.0)


def test_a_move_takes_a_position_an_effort_and_a_speed(mcp, gripper):
    result = call(mcp, "gripper_move_to", gripper_name=GRIPPER_NAME, position_mm=60.0, effort=0.5, speed_mm_s=80.0)

    assert (result.outcome, result.commanded_opening_mm) == ("reached", 60.0)
    assert (gripper.calls[0].effort, gripper.calls[0].speed_mm_s) == (0.5, 80.0)


def test_an_open_reaches_the_widest_opening(mcp):
    call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    result = call(mcp, "gripper_open", gripper_name=GRIPPER_NAME)

    assert (result.outcome, result.achieved_opening_mm) == ("reached", 85.0)


def test_a_recovery_without_a_latched_fault_comes_back_refused_not_as_an_error(mcp, gripper):
    result = call(mcp, "gripper_recover", gripper_name=GRIPPER_NAME)

    assert (result.outcome, gripper.recoveries) == ("refused", 0)


def test_a_latched_fault_can_be_recovered():
    gripper = MockGripperBackend(health=LATCHED)

    result = call(mcp_of(gripper), "gripper_recover", gripper_name=GRIPPER_NAME)

    assert (result.outcome, gripper.recoveries) == ("recovered", 1)


def test_the_health_is_returned_with_its_fault_and_recovery_flag():
    gripper = MockGripperBackend(health=LATCHED)

    health = call(mcp_of(gripper), "gripper_get_health", gripper_name=GRIPPER_NAME)

    assert (health.reachable, health.fault, health.fault_needs_recover) == (True, "gripper fault InternalFault", True)


@pytest.mark.parametrize("tool", sorted(EXPECTED_TOOLS - {"gripper_list_grippers", "gripper_configure"}))
def test_an_unknown_gripper_comes_back_as_an_error_listing_the_known_ones(mcp, gripper, tool):
    arguments = {"position_mm": 40.0} if tool == "gripper_move_to" else {}

    with pytest.raises(ToolError, match=f"Unknown gripper 'left'. Available: {GRIPPER_NAME}"):
        call(mcp, tool, gripper_name="left", **arguments)

    assert gripper.calls == []


def test_a_name_is_checked_before_a_command_is_queued(monkeypatch, mcp):
    checked = []
    monkeypatch.setattr(GripperService, "require_known", lambda self, name: checked.append(name))

    call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert checked == [GRIPPER_NAME]


def test_a_discovery_failure_reaches_the_model_in_words():
    def find_nothing():
        raise DiscoveryError("The gripper model is not set. Ask the user which model they have.")

    with pytest.raises(ToolError, match="Ask the user which model they have"):
        call(build_mcp(GripperService(find_nothing)), "gripper_list_grippers")


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_the_finite_alias_rejects_a_number_that_is_not_finite(bad):
    with pytest.raises(ValidationError):
        TypeAdapter(Finite).validate_python(bad)


@pytest.mark.parametrize(
    ("tool", "argument"),
    [
        ("gripper_open", "effort"),
        ("gripper_open", "speed_mm_s"),
        ("gripper_close", "effort"),
        ("gripper_close", "speed_mm_s"),
        ("gripper_move_to", "position_mm"),
        ("gripper_move_to", "effort"),
        ("gripper_move_to", "speed_mm_s"),
    ],
)
def test_a_json_boolean_is_refused_where_a_number_is_expected_and_nothing_moves(mcp, gripper, tool, argument):
    arguments = {"gripper_name": GRIPPER_NAME, "position_mm": 40.0, argument: True}
    if tool != "gripper_move_to":
        del arguments["position_mm"]

    with pytest.raises(ToolError):
        call(mcp, tool, **arguments)

    assert gripper.calls == []


def test_a_json_integer_is_still_accepted_as_a_number(mcp, gripper):
    call(mcp, "gripper_move_to", gripper_name=GRIPPER_NAME, position_mm=40, effort=1, speed_mm_s=80)

    assert (gripper.calls[0].opening_mm, gripper.calls[0].effort, gripper.calls[0].speed_mm_s) == (40.0, 1.0, 80.0)


@pytest.mark.parametrize("tool", ["gripper_open", "gripper_close"])
def test_an_open_and_a_close_take_an_effort_and_a_speed(mcp, gripper, tool):
    call(mcp, tool, gripper_name=GRIPPER_NAME, effort=0.5, speed_mm_s=80.0)

    assert (gripper.calls[0].effort, gripper.calls[0].speed_mm_s) == (0.5, 80.0)


def test_a_motion_cancelled_while_it_waits_never_reaches_the_gripper(queue):
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(HANG_CAP_S)

    gripper = MockGripperBackend(sleep_fn=block)
    mcp = mcp_of(gripper)

    async def run():
        async with Client(mcp) as client:
            first = asyncio.create_task(client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME}))
            await asyncio.to_thread(started.wait, HANG_CAP_S)
            second = asyncio.create_task(client.call_tool("gripper_open", {"gripper_name": GRIPPER_NAME}))
            await asyncio.wait_for(queue.waiting.wait(), HANG_CAP_S)
            second.cancel()
            await asyncio.wait_for(queue.abandoned.wait(), HANG_CAP_S)
            with pytest.raises(asyncio.CancelledError):
                await second
            release.set()
            await first
            await client.call_tool("gripper_move_to", {"gripper_name": GRIPPER_NAME, "position_mm": 30.0})

    asyncio.run(run())

    assert [call.opening_mm for call in gripper.calls] == [0.0, 30.0]


def test_the_effort_argument_derives_its_default_from_the_configuration(tools):
    for name in MOTIONS:
        assert f"default {DEFAULT_EFFORT:g}" in tools[name].parameters["properties"]["effort"]["description"], name


def test_the_instructions_say_what_a_stop_means_and_that_a_thin_part_goes_unseen():
    assert "stopped_on_object" in INSTRUCTIONS
    assert "thin or flat part" in INSTRUCTIONS


def test_the_reads_say_they_move_nothing(tools):
    for name in ("gripper_get_state", "gripper_get_health"):
        assert "moves nothing" in words(tools[name].description), name


def test_the_instructions_tell_the_caller_to_keep_hands_clear():
    assert "hands clear" in INSTRUCTIONS


def test_the_server_runs_over_stdio_without_the_banner_that_looks_for_updates(monkeypatch):
    runs = []
    monkeypatch.setattr(FastMCP, "run", lambda self, **options: runs.append(options))

    main()

    assert runs == [{"transport": "stdio", "show_banner": False}]


@pytest.mark.parametrize(
    ("value", "simulated"),
    [("1", True), ("0", False), ("", False), ("yes", False)],
)
def test_the_mode_is_read_once_at_start_and_a_mistyped_value_never_stops_the_server(monkeypatch, value, simulated):
    names = []
    monkeypatch.setenv("ROBOTIQ_GRIPPER_SIMULATED", value)
    monkeypatch.setattr(FastMCP, "run", lambda self, **options: names.append(self.name))

    main()

    assert names == [build_mcp(service_of(MockGripperBackend()), simulated=simulated).name]


def test_the_values_are_called_nominal_to_a_millimetre_or_two():
    assert "millimetre or two" in INSTRUCTIONS


def test_the_recovery_and_the_listing_state_their_conditions(tools):
    recover = tools["gripper_recover"].description
    assert "do not call it again" in recover
    assert "not reachable" in recover
    assert "Does not contact the gripper" in tools["gripper_list_grippers"].description


def test_the_instructions_tell_the_caller_to_ask_when_a_named_gripper_is_not_listed():
    assert "does not list" in INSTRUCTIONS
    assert "ask which one they mean" in INSTRUCTIONS


def test_the_instructions_have_the_model_tell_the_safety_notice_before_the_activation_and_leave_the_recovery_to_a_request():
    assert "active=false in gripper_get_health" in INSTRUCTIONS
    assert NOTICE_BEFORE_ACTIVATING in INSTRUCTIONS
    assert RECOVER_ON_REQUEST in INSTRUCTIONS
    assert "power-cycle" not in INSTRUCTIONS


def instructions_of(simulated=False):
    async def run():
        async with Client(build_mcp(service_of(MockGripperBackend()), simulated)) as client:
            return client.instructions

    return asyncio.run(run())


def simulated_instructions():
    return instructions_of(simulated=True)


def test_only_a_simulated_server_tells_the_caller_that_nothing_real_moves():
    simulated = simulated_instructions()

    assert simulated == SIMULATED_INSTRUCTIONS
    assert f'backend="{SIMULATED_BACKEND}"' in simulated
    assert "simulated" not in INSTRUCTIONS


def test_a_simulated_server_does_not_tell_the_model_to_give_the_safety_notice():
    assert NOTICE_BEFORE_ACTIVATING not in simulated_instructions()
    assert SAFETY_NOTICE not in simulated_instructions()
    assert SAFETY_NOTICE not in descriptions_of(simulated=True)["gripper_activate"]


def test_a_simulated_server_leaves_the_recovery_to_a_request_like_a_real_one():
    assert RECOVER_ON_REQUEST in simulated_instructions()


def test_the_instructions_of_both_servers_fit_the_limit_of_older_clients():
    assert len(INSTRUCTIONS) <= 2048
    assert len(simulated_instructions()) <= 2048


def descriptions_of(simulated=False):
    mcp = build_mcp(service_of(MockGripperBackend()), simulated)
    return {name: words(tool.description) for name, tool in tools_of(mcp).items()}


def words(text):
    return " ".join(text.split())


def tools_of(mcp):
    return {tool.name: tool for tool in asyncio.run(mcp.list_tools())}


def test_a_simulated_server_has_a_name_of_its_own():
    assert mcp_of(MockGripperBackend()).name != build_mcp(service_of(MockGripperBackend()), simulated=True).name


def test_the_listing_says_what_each_backend_means(tools):
    description = words(tools["gripper_list_grippers"].description)

    assert f'"{REAL_BACKEND}"' in description
    assert f'"{SIMULATED_BACKEND}"' in description


@pytest.mark.parametrize("name", sorted(CONSENT_TOOLS))
def test_the_activation_and_the_recovery_have_the_client_ask_the_user_on_every_call(mcp, name):
    assert listed_on_the_wire(mcp)[name].meta[USER_APPROVAL_KEY] is True


@pytest.mark.parametrize("name", sorted(EXPECTED_TOOLS - CONSENT_TOOLS))
def test_the_other_tools_leave_the_approval_to_the_users_own_settings(mcp, name):
    assert USER_APPROVAL_KEY not in (listed_on_the_wire(mcp)[name].meta or {})


def test_a_simulated_server_never_asks_since_nothing_real_moves():
    simulated = listed_on_the_wire(build_mcp(service_of(MockGripperBackend()), simulated=True))

    assert set(simulated) == EXPECTED_TOOLS
    assert all(USER_APPROVAL_KEY not in (tool.meta or {}) for tool in simulated.values())


def gated(health=HEALTHY):
    gripper = MockGripperBackend(object_width_mm=40.0, sleep_fn=instant, health=health)
    return gripper, build_mcp(service_of(gripper, require_notice=True))


MOTION_CALLS = [
    ("gripper_open", {}),
    ("gripper_close", {}),
    ("gripper_move_to", {"position_mm": 40.0}),
]


@pytest.mark.parametrize(("tool", "arguments"), MOTION_CALLS)
def test_a_motion_is_refused_and_nothing_is_sent_until_the_safety_notice_is_confirmed(tool, arguments):
    gripper, mcp = gated()

    motion = call(mcp, tool, gripper_name=GRIPPER_NAME, **arguments)

    assert motion.outcome == "refused"
    assert NOTICE_NOT_CONFIRMED in motion.detail
    assert SAFETY_NOTICE in motion.detail
    assert gripper.calls == []


@pytest.mark.parametrize(("tool", "arguments"), MOTION_CALLS)
def test_the_activation_confirms_the_notice_even_on_a_gripper_that_is_already_active(tool, arguments):
    gripper, mcp = gated(HEALTHY)

    call(mcp, "gripper_activate", gripper_name=GRIPPER_NAME)
    motion = call(mcp, tool, gripper_name=GRIPPER_NAME, **arguments)

    assert motion.outcome in ("reached", "stopped_on_object")
    assert len(gripper.calls) == 1


def test_the_recovery_confirms_the_notice_once_the_user_has_confirmed_it():
    _, mcp = gated(LATCHED)

    recovery = call(mcp, "gripper_recover", gripper_name=GRIPPER_NAME)
    motion = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert recovery.outcome == "recovered"
    assert motion.outcome in ("reached", "stopped_on_object")


def test_the_reads_work_before_the_notice_is_confirmed():
    _, mcp = gated()

    assert call(mcp, "gripper_get_health", gripper_name=GRIPPER_NAME).active is True
    assert call(mcp, "gripper_get_state", gripper_name=GRIPPER_NAME).opening_mm is not None


def test_a_gripper_that_is_not_active_is_still_refused_after_the_notice_is_confirmed_until_it_is_activated():
    gripper, mcp = gated(INACTIVE)
    gripper.activate = lambda: BackendActivation("incomplete", "the gripper is still not active")

    call(mcp, "gripper_activate", gripper_name=GRIPPER_NAME)
    refused = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert refused.outcome == "refused"
    assert NOTICE_NOT_CONFIRMED not in refused.detail


def test_the_notice_gate_over_the_sdk_backend_on_the_simulated_gripper():
    backend = SdkBackend("2f_85", sdk.profile_named("2f_85"), sdk.make_fake_gripper)
    mcp = build_mcp(service_of(backend, require_notice=True))

    before_the_notice = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)
    activated = call(mcp, "gripper_activate", gripper_name=GRIPPER_NAME)
    closed = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert before_the_notice.outcome == "refused" and NOTICE_NOT_CONFIRMED in before_the_notice.detail
    assert activated.outcome == "activated"
    assert closed.outcome == "reached"


@pytest.mark.parametrize(("value", "required"), [("1", False), ("0", True), ("", True)])
def test_a_real_server_requires_the_notice_and_a_simulated_one_does_not(monkeypatch, value, required):
    required_by = []
    monkeypatch.setenv("ROBOTIQ_GRIPPER_SIMULATED", value)
    monkeypatch.setattr(
        server,
        "GripperService",
        lambda *args, **options: required_by.append(options["require_notice"]) or GripperService(*args, **options),
    )
    monkeypatch.setattr(FastMCP, "run", lambda self, **options: None)

    main()

    assert required_by == [required]


def test_the_instructions_say_openings_assume_the_parallel_finger_mode():
    assert "parallel-finger" in INSTRUCTIONS


@pytest.mark.parametrize(
    ("name", "hints"),
    [
        ("gripper_get_state", (True, False, True, True)),
        ("gripper_get_health", (True, False, True, True)),
        ("gripper_list_grippers", (True, False, True, False)),
        ("gripper_open", (False, True, True, True)),
        ("gripper_close", (False, True, True, True)),
        ("gripper_move_to", (False, True, True, True)),
        ("gripper_recover", (False, True, False, True)),
        ("gripper_activate", (False, True, False, True)),
    ],
)
def test_the_four_annotation_hints_of_every_tool(tools, name, hints):
    annotations = tools[name].annotations

    assert (
        annotations.read_only_hint,
        annotations.destructive_hint,
        annotations.idempotent_hint,
        annotations.open_world_hint,
    ) == hints


def test_a_recovery_cancelled_while_it_waits_never_runs(queue):
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(HANG_CAP_S)

    gripper = MockGripperBackend(sleep_fn=block)
    mcp = mcp_of(gripper)

    async def run():
        async with Client(mcp, elicitation_handler=says_yes) as client:
            first = asyncio.create_task(client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME}))
            await asyncio.to_thread(started.wait, HANG_CAP_S)
            gripper.current_health = LATCHED
            second = asyncio.create_task(client.call_tool("gripper_recover", {"gripper_name": GRIPPER_NAME}))
            await asyncio.wait_for(queue.waiting.wait(), HANG_CAP_S)
            second.cancel()
            await asyncio.wait_for(queue.abandoned.wait(), HANG_CAP_S)
            with pytest.raises(asyncio.CancelledError):
                await second
            release.set()
            await first
            await client.call_tool("gripper_move_to", {"gripper_name": GRIPPER_NAME, "position_mm": 30.0})

    asyncio.run(run())

    assert gripper.recoveries == 0


def test_a_call_cancelled_while_it_runs_keeps_the_gripper_and_a_queued_one_never_starts(queue):
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(HANG_CAP_S)

    gripper = MockGripperBackend(sleep_fn=block)
    mcp = mcp_of(gripper)

    async def run():
        async with Client(mcp) as client:
            first = asyncio.create_task(client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME}))
            await asyncio.to_thread(started.wait, HANG_CAP_S)
            first.cancel()
            second = asyncio.create_task(client.call_tool("gripper_open", {"gripper_name": GRIPPER_NAME}))
            await asyncio.wait_for(queue.waiting.wait(), HANG_CAP_S)
            second.cancel()
            await asyncio.wait_for(queue.abandoned.wait(), HANG_CAP_S)
            release.set()
            await asyncio.wait({first, second}, timeout=HANG_CAP_S)
            await client.call_tool("gripper_move_to", {"gripper_name": GRIPPER_NAME, "position_mm": 30.0})

    asyncio.run(run())

    assert [call.opening_mm for call in gripper.calls] == [0.0, 30.0]


@pytest.mark.parametrize("read", ["gripper_get_state", "gripper_get_health"])
def test_a_read_is_answered_while_a_motion_is_running(read):
    started, release = threading.Event(), threading.Event()

    def block(_seconds):
        started.set()
        release.wait(HANG_CAP_S)

    mcp = mcp_of(MockGripperBackend(sleep_fn=block))

    async def run():
        async with Client(mcp) as client:
            motion = asyncio.create_task(client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME}))
            await asyncio.to_thread(started.wait, HANG_CAP_S)
            try:
                await asyncio.wait_for(client.call_tool(read, {"gripper_name": GRIPPER_NAME}), HANG_CAP_S)
                assert not release.is_set() and not motion.done()
            finally:
                release.set()
                await motion

    asyncio.run(run())


def test_the_tools_over_the_sdk_backend_on_the_simulated_gripper():
    backend = SdkBackend("2f_85", sdk.profile_named("2f_85"), sdk.make_fake_gripper)
    mcp = build_mcp(service_of(backend))

    refused_move = call(mcp, "gripper_move_to", gripper_name=GRIPPER_NAME, position_mm=40.0)
    activated = call(mcp, "gripper_activate", gripper_name=GRIPPER_NAME)
    moved = call(mcp, "gripper_move_to", gripper_name=GRIPPER_NAME, position_mm=40.0)
    closed = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)
    refusal = call(mcp, "gripper_recover", gripper_name=GRIPPER_NAME)

    assert refused_move.outcome == "refused" and NOT_ACTIVE_MOTION in refused_move.detail
    assert activated.outcome == "activated"
    assert (moved.outcome, moved.achieved_opening_mm) == ("reached", pytest.approx(40.0, abs=1.0))
    assert (closed.outcome, closed.object_detected) == ("reached", False)
    assert refusal.outcome == "refused"


def test_the_instructions_say_what_a_refusal_and_an_incomplete_motion_mean():
    assert "refused means nothing was sent" in INSTRUCTIONS
    assert "after incomplete they can still move" in INSTRUCTIONS


def test_no_text_for_the_model_asks_for_an_agreement(tools):
    texts = [INSTRUCTIONS, tools["gripper_recover"].description, tools["gripper_activate"].description]

    assert not [text for text in texts if "agree" in text]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("gripper_open", {}), ("gripper_close", {}), ("gripper_move_to", {"position_mm": 40.0})],
)
def test_a_tool_called_without_effort_or_speed_sends_the_defaults(tool, arguments):
    gripper = MockGripperBackend(sleep_fn=instant)

    call(mcp_of(gripper), tool, gripper_name=GRIPPER_NAME, **arguments)

    assert (gripper.calls[0].effort, gripper.calls[0].speed_mm_s) == (DEFAULT_EFFORT, 150.0)


def test_the_server_sends_its_instructions_to_the_client():
    assert instructions_of() == INSTRUCTIONS


def test_every_argument_of_every_tool_is_described(tools):
    for name, tool in tools.items():
        for argument, schema in tool.parameters.get("properties", {}).items():
            assert schema.get("description"), (name, argument)


@pytest.mark.parametrize("read", ["gripper_get_state", "gripper_get_health"])
def test_a_read_blocked_in_the_backend_does_not_freeze_the_server(read):
    started, release = threading.Event(), threading.Event()
    released = []
    gripper = MockGripperBackend()

    def slow_state():
        started.set()
        released.append(release.wait(HANG_CAP_S))
        return BackendState(1.0, False)

    def slow_health():
        started.set()
        released.append(release.wait(HANG_CAP_S))
        return HEALTHY

    gripper.read_state = slow_state
    gripper.health = slow_health
    mcp = mcp_of(gripper)

    async def run():
        async with Client(mcp) as client:
            blocked = asyncio.create_task(client.call_tool(read, {"gripper_name": GRIPPER_NAME}))
            try:
                await asyncio.to_thread(started.wait, HANG_CAP_S)
                await asyncio.wait_for(client.list_tools(), HANG_CAP_S)
            finally:
                release.set()
                await blocked

    asyncio.run(run())

    assert released == [True]


def test_a_tool_call_that_fails_does_not_stop_the_next_one_from_running():
    gripper = MockGripperBackend(sleep_fn=instant)
    real = gripper.move_to
    attempts = []

    def flaky(*arguments):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transport error")
        return real(*arguments)

    gripper.move_to = flaky
    mcp = mcp_of(gripper)

    async def run():
        async with Client(mcp) as client:
            with pytest.raises(ToolError):
                await client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME})
            return await asyncio.wait_for(client.call_tool("gripper_close", {"gripper_name": GRIPPER_NAME}), HANG_CAP_S)

    assert asyncio.run(run()).data.outcome == "reached"


def test_the_guidance_of_a_discovery_error_survives_a_server_that_masks_error_details(monkeypatch):
    monkeypatch.setattr(fastmcp.settings, "mask_error_details", True)
    service = GripperService(lambda: discover_grippers({}))

    async def run():
        async with Client(build_mcp(service)) as client:
            with pytest.raises(ToolError, match="Ask the user which Robotiq gripper model"):
                await client.call_tool("gripper_get_health", {"gripper_name": GRIPPER_NAME})

    asyncio.run(run())


def test_no_output_schema_offers_a_backend_that_only_the_tests_use(mcp):
    async def listed():
        async with Client(mcp) as client:
            return await client.list_tools()

    for tool in asyncio.run(listed()):
        assert "mock" not in json.dumps(tool.output_schema), tool.name


def test_every_tool_name_the_texts_mention_is_a_tool_of_the_server(tools):
    sources = Path(__file__).parents[1].joinpath("robotiq_mcp").glob("*.py")
    mentioned = {name for source in sources for name in re.findall(r"gripper_[a-z_]+", source.read_text())}

    assert mentioned - {"gripper_name", "gripper_fault", "gripper_mcp", "gripper_mcp_simulated"} <= set(tools)


def test_the_state_description_says_the_opening_is_null_until_the_gripper_is_activated(tools):
    assert "not activated" in words(tools["gripper_get_state"].description)


def test_the_recovery_description_names_the_three_ways_it_ends_incomplete(tools):
    description = words(tools["gripper_recover"].description)

    assert "link dropped before the fault could be read" in description


def test_the_recovery_description_says_what_the_user_is_told_before_it_and_about_an_object_left_in_the_jaws(tools):
    description = words(tools["gripper_recover"].description)

    assert RECOVERY_EFFECT in description
    assert RECOVER_WHEN in description
    assert OBJECT_STAYS_IN_THE_JAWS in description


def test_the_result_says_that_a_refused_motion_still_carries_a_target_nothing_was_sent_for():
    description = GripperMotionResult.model_json_schema()["properties"]["commanded_opening_mm"]["description"]

    assert "refused" in description


def test_the_configure_tool_is_neither_read_only_nor_destructive_and_can_be_repeated(mcp):
    async def listed():
        async with Client(mcp) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    annotations = asyncio.run(listed())["gripper_configure"].annotations

    assert (annotations.read_only_hint, annotations.destructive_hint, annotations.idempotent_hint) == (
        False,
        False,
        True,
    )


def test_the_configure_tool_says_never_to_guess_and_that_it_sends_nothing_to_the_gripper(tools):
    description = words(tools["gripper_configure"].description)

    assert "never guess" in description
    assert "sends nothing to the gripper" in description
    assert "restarted" in description


def test_the_configure_tool_applies_the_values_through_the_service(gripper):
    configured = []

    def configurator(model, port):
        configured.append((model, port))
        return GripperConfiguration(model=model, port=port, detail="Applied.", backend=REAL_BACKEND)

    mcp = build_mcp(GripperService(lambda: {GRIPPER_NAME: gripper}, configurator))

    result = call(mcp, "gripper_configure", model="2f_140", port="/dev/ttyUSB1")

    assert configured == [("2f_140", "/dev/ttyUSB1")]
    assert (result.model, result.port, result.detail) == ("2f_140", "/dev/ttyUSB1", "Applied.")


def test_the_configure_tool_is_refused_in_words_once_the_gripper_was_used(gripper):
    mcp = build_mcp(GripperService(lambda: {GRIPPER_NAME: gripper}, lambda model, port: None))
    call(mcp, "gripper_get_health", gripper_name=GRIPPER_NAME)

    with pytest.raises(ToolError, match="restart"):
        call(mcp, "gripper_configure", model="2f_85")


@pytest.mark.parametrize("tool", sorted(MOTIONS))
def test_a_motion_on_a_gripper_that_is_not_active_is_refused_and_nothing_moves(tool):
    gripper = MockGripperBackend(sleep_fn=instant, health=INACTIVE)
    arguments = {"position_mm": 40.0} if tool == "gripper_move_to" else {}

    result = call(mcp_of(gripper), tool, gripper_name=GRIPPER_NAME, **arguments)

    assert result.outcome == "refused"
    assert gripper.calls == [] and gripper.activations == 0


def test_a_motion_is_refused_on_a_latched_or_unreachable_gripper_and_nothing_moves():
    for health in (LATCHED, LATCHED_BUT_UNREACHABLE):
        gripper = MockGripperBackend(sleep_fn=instant, health=health)

        result = call(mcp_of(gripper), "gripper_close", gripper_name=GRIPPER_NAME)

        assert result.outcome == "refused" and gripper.calls == []


def test_activating_a_gripper_is_what_lets_the_next_motion_through():
    gripper = MockGripperBackend(sleep_fn=instant, health=INACTIVE)
    mcp = mcp_of(gripper)

    activation = call(mcp, "gripper_activate", gripper_name=GRIPPER_NAME)
    motion = call(mcp, "gripper_close", gripper_name=GRIPPER_NAME)

    assert (activation.outcome, gripper.activations) == ("activated", 1)
    assert motion.outcome in ("reached", "stopped_on_object")
    assert call(mcp, "gripper_get_health", gripper_name=GRIPPER_NAME).active is True


def test_the_activation_description_says_what_the_sweep_does_and_when_it_is_refused(tools):
    description = words(tools["gripper_activate"].description)
    assert "full range" in description
    assert ACTIVATE_WHEN in description
    assert NOTICE_ROLE in description
    assert SAFETY_NOTICE in description
    assert SWEEP_WARNING in ACTIVATE_WHEN
    assert not any("unless" in sentence and SWEEP_WARNING in sentence for sentence in ACTIVATE_WHEN.split(". "))
    assert "gripper_recover" not in description
    assert "do not call it again" in description


def test_the_texts_the_model_reads_say_the_user_is_asked_to_confirm_and_never_that_the_client_asks(tools):
    descriptions = [words(tools[name].description) for name in ("gripper_activate", "gripper_recover")]
    for text in (NOTICE_BEFORE_ACTIVATING, ACTIVATE_WHEN, NOTICE_ROLE, INSTRUCTIONS, *descriptions):
        assert "the client asks" not in text
        assert "the client ask" not in text
    assert "the user is asked to confirm" in NOTICE_BEFORE_ACTIVATING
    assert "the user is asked to confirm each call" in ACTIVATE_WHEN
    assert "until the user has confirmed it once" in NOTICE_ROLE


def test_the_refusals_the_descriptions_list_include_the_user_not_confirming(tools):
    for name in ("gripper_activate", "gripper_recover"):
        assert "when the user does not confirm" in words(tools[name].description), name


def test_the_health_schema_does_not_send_the_caller_to_the_recovery_tool(tools):
    assert "gripper_recover" not in json.dumps(tools["gripper_get_health"].output_schema)


def test_a_simulated_server_describes_the_activation_as_a_call_for_when_a_motion_is_refused():
    description = descriptions_of(simulated=True)["gripper_activate"]

    assert ACTIVATE_WHEN_SIMULATED in description
    assert ACTIVATE_WHEN not in description
    assert NOTICE_ROLE not in description
