import asyncio
import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import NamedTuple

import anyio
import pytest
from fakes.gripper import (
    HEALTHY,
    LATCHED,
    LATCHED_BUT_UNREACHABLE,
    YES,
    MockGripperBackend,
    instant,
    says_yes,
    service_of,
)
from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp_types import (
    CallToolResult,
    ClientCapabilities,
    ElicitationCapability,
    FormElicitationCapability,
    Implementation,
    InputRequiredResult,
    ListRootsResult,
    UrlElicitationCapability,
)

from robotiq_mcp.backend import (
    CLIENT_CANNOT_ASK,
    DO_NOT_CALL_AGAIN,
    README_POINTER,
    RECOVERY_EFFECT,
    SAFETY_NOTICE,
    SAFETY_RULES,
    BackendHealth,
)
from robotiq_mcp.confirmation import (
    ANSWER,
    CANNOT_ASK,
    MAX_OPEN_QUESTIONS,
    NOT_ANSWERED,
    NOT_CONFIRMED,
    Confirmation,
    activation_question,
    can_show_a_form,
    recovery_question,
    said_yes,
)
from robotiq_mcp.defaults import GRIPPER_NAME
from robotiq_mcp.server import build_mcp
from robotiq_mcp.service import (
    ACTIVATION_FAULT_LATCHED,
    ACTIVATION_NOT_REACHABLE,
    NO_FAULT,
    NOT_REACHABLE,
    NOTICE_NOT_CONFIRMED,
    STOP_WHEN_THE_CLIENT_CANNOT_ASK,
)


@pytest.mark.parametrize(
    ("capability", "can"),
    [
        pytest.param(None, False, id="none"),
        pytest.param(ElicitationCapability(), True, id="empty-means-forms"),
        pytest.param(ElicitationCapability(form=FormElicitationCapability()), True, id="forms"),
        pytest.param(
            ElicitationCapability(form=FormElicitationCapability(), url=UrlElicitationCapability()), True, id="both"
        ),
        pytest.param(ElicitationCapability(url=UrlElicitationCapability()), False, id="links-only"),
    ],
)
def test_a_client_can_show_the_question_when_it_declares_forms_or_declares_nothing_more_specific(capability, can):
    assert can_show_a_form(capability) is can


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param(ElicitResult(action="accept", content={}), id="accepted-with-nothing"),
        pytest.param(ElicitResult(action="accept"), id="accepted-without-content"),
        pytest.param(ElicitResult(action="accept", content={ANSWER: "yes"}), id="accepted-with-a-word"),
        pytest.param(ElicitResult(action="decline", content={ANSWER: True}), id="declined-with-a-ticked-box"),
        pytest.param(ElicitResult(action="cancel", content={ANSWER: True}), id="cancelled-with-a-ticked-box"),
        pytest.param(ListRootsResult(roots=[]), id="another-kind-of-answer"),
    ],
)
def test_an_answer_that_does_not_say_yes_to_the_question_is_a_no(answer):
    assert said_yes(answer) is False


def test_the_rules_are_the_notice_without_its_last_sentence_that_points_to_the_readme():
    assert SAFETY_NOTICE == f"{SAFETY_RULES} {README_POINTER}"


def test_an_accepted_box_is_a_yes():
    assert said_yes(YES) is True


@pytest.mark.parametrize("question", [activation_question, recovery_question])
def test_a_question_names_the_gripper_and_gives_the_rules_without_the_readme_pointer(question):
    asked = question("left")

    assert "`left`" in asked
    assert SAFETY_RULES in asked
    assert README_POINTER not in asked


def test_the_question_for_the_recovery_says_what_the_reset_does():
    assert RECOVERY_EFFECT in recovery_question("left")


def test_a_question_for_another_gripper_is_another_question():
    assert activation_question("left") != activation_question("right")
    assert activation_question("left") != recovery_question("left")


def test_an_open_question_can_be_closed_once():
    confirmation = Confirmation()
    token = confirmation.open_question()

    assert confirmation.close_question(token) is True
    assert confirmation.close_question(token) is False


def test_each_open_question_has_its_own_token():
    confirmation = Confirmation()

    tokens = {confirmation.open_question() for _ in range(10)}

    assert len(tokens) == 10


@pytest.mark.parametrize("token", [None, "", "never-issued"], ids=["none", "empty", "never-issued"])
def test_a_token_that_was_never_issued_closes_nothing(token):
    confirmation = Confirmation()
    confirmation.open_question()

    assert confirmation.close_question(token) is False


def test_a_token_closes_only_in_the_confirmation_that_issued_it():
    token = Confirmation().open_question()

    assert Confirmation().close_question(token) is False


def test_closing_a_token_leaves_the_others_open():
    confirmation = Confirmation()
    first, second = confirmation.open_question(), confirmation.open_question()

    confirmation.close_question(first)

    assert confirmation.close_question(second) is True


def test_the_oldest_open_question_is_forgotten_after_too_many():
    confirmation = Confirmation()
    first = confirmation.open_question()
    others = [confirmation.open_question() for _ in range(MAX_OPEN_QUESTIONS)]

    assert confirmation.close_question(first) is False
    assert all(confirmation.close_question(token) for token in others)


@pytest.mark.parametrize("error", [anyio.ClosedResourceError, anyio.BrokenResourceError], ids=["closed", "broken"])
def test_a_link_that_ends_during_the_question_counts_as_no_answer(error):
    async def elicit(**_):
        raise error()

    session = SimpleNamespace(
        client_capabilities=ClientCapabilities(elicitation=ElicitationCapability()),
        protocol_version="2025-06-18",
        elicit=elicit,
    )
    context = SimpleNamespace(session=session, request_id=1)

    assert asyncio.run(Confirmation().ask_to_confirm(context, "Go ahead?")) == NOT_ANSWERED


ERAS = ["legacy", "2026-07-28"]
CODEX = "codex-mcp-client"
CLIENTS = ["claude-code", CODEX, "a-client-nobody-knows"]
NO = ElicitResult(action="decline")


class Command(NamedTuple):
    tool: str
    health: BackendHealth
    counter: str
    outcome: str
    question: Callable[[str], str]
    refusal: str


COMMANDS = {
    "activation": Command(
        "gripper_activate", HEALTHY, "activations", "activated", activation_question, "refuse_activation"
    ),
    "recovery": Command("gripper_recover", LATCHED, "recoveries", "recovered", recovery_question, "refuse_recovery"),
}
NOT_A_YES = [
    pytest.param(ElicitResult(action="accept", content={ANSWER: False}), id="accepted-with-false"),
    pytest.param(NO, id="declined"),
    pytest.param(ElicitResult(action="cancel"), id="cancelled"),
]
CANNOT_RUN = {
    "activation with a latched fault": ("gripper_activate", LATCHED, ACTIVATION_FAULT_LATCHED),
    "activation of a gripper that cannot be reached": (
        "gripper_activate",
        LATCHED_BUT_UNREACHABLE,
        ACTIVATION_NOT_REACHABLE,
    ),
    "recovery with no fault": ("gripper_recover", HEALTHY, NO_FAULT),
    "recovery of a gripper that cannot be reached": ("gripper_recover", LATCHED_BUT_UNREACHABLE, NOT_REACHABLE),
}


class StaysLatched(MockGripperBackend):
    def recover(self):
        recovery = super().recover()
        self.current_health = LATCHED
        return recovery


@pytest.fixture(params=ERAS)
def era(request):
    return request.param


@pytest.fixture(params=COMMANDS.values(), ids=COMMANDS.keys())
def command(request):
    return request.param


@pytest.fixture(params=CANNOT_RUN.values(), ids=CANNOT_RUN.keys())
def cannot_run(request):
    return request.param


class Session:
    def __init__(self, mcp, era, *answers, client=CODEX, can_ask=True):
        self.questions = []
        self.schemas = []
        self._mcp, self._era, self._can_ask = mcp, era, can_ask
        self._answers = list(answers) or [YES]
        self._client = Implementation(name=client, version="1")

    async def _answer_it(self, message, response_type, params, context):
        self.questions.append(message)
        self.schemas.append(params.requested_schema)
        answer = self._answers.pop(0) if len(self._answers) > 1 else self._answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def connect(self):
        return Client(
            self._mcp,
            mode=self._era,
            client_info=self._client,
            elicitation_handler=self._answer_it if self._can_ask else None,
        )

    def call(self, tool, **arguments):
        return self.call_each(tool, **arguments)[0]

    def call_each(self, *tools, **arguments):
        async def run():
            async with self.connect() as client:
                return [
                    (await client.call_tool(tool, {"gripper_name": GRIPPER_NAME, **arguments})).data for tool in tools
                ]

        return asyncio.run(run())


def server_of(health, simulated=False, require_notice=False, gripper_class=MockGripperBackend):
    gripper = gripper_class(sleep_fn=instant, health=health)
    return gripper, build_mcp(service_of(gripper, require_notice=require_notice), simulated)


def nothing_ran(gripper):
    return (gripper.activations, gripper.recoveries) == (0, 0)


def test_the_command_runs_once_the_user_says_yes(era, command):
    gripper, mcp = server_of(command.health)

    result = Session(mcp, era).call(command.tool)

    assert result.outcome == command.outcome
    assert getattr(gripper, command.counter) == 1


def test_the_user_is_asked_before_the_command_runs_and_is_given_the_safety_rules_without_the_readme_pointer(
    era, command
):
    _, mcp = server_of(command.health)
    session = Session(mcp, era)

    session.call(command.tool)

    assert session.questions == [command.question(GRIPPER_NAME)]
    assert SAFETY_RULES in session.questions[0]
    assert README_POINTER not in session.questions[0]


def test_the_question_names_the_gripper_it_is_about(era, command):
    _, mcp = server_of(command.health)
    session = Session(mcp, era)

    session.call(command.tool)

    assert f"`{GRIPPER_NAME}`" in session.questions[0]


def test_the_question_the_user_sees_for_the_recovery_says_what_the_reset_does(era):
    _, mcp = server_of(LATCHED)
    session = Session(mcp, era)

    session.call("gripper_recover")

    assert RECOVERY_EFFECT in session.questions[0]


def test_the_question_is_one_box_that_starts_unticked_and_must_be_ticked(era, command):
    _, mcp = server_of(command.health)
    session = Session(mcp, era)

    session.call(command.tool)

    [schema] = session.schemas
    assert schema["required"] == [ANSWER]
    assert schema["properties"][ANSWER]["type"] == "boolean"
    assert schema["properties"][ANSWER]["default"] is False


@pytest.mark.parametrize("answer", NOT_A_YES)
def test_anything_but_a_yes_refuses_the_command_and_sends_nothing(era, answer, command):
    gripper, mcp = server_of(command.health)

    result = Session(mcp, era, answer).call(command.tool)

    assert (result.outcome, result.detail) == ("refused", NOT_CONFIRMED)
    assert nothing_ran(gripper)


@pytest.mark.parametrize("answer", NOT_A_YES)
def test_a_no_leaves_the_motions_refused_until_a_yes(era, answer, command):
    gripper, mcp = server_of(command.health, require_notice=True)

    Session(mcp, era, answer).call(command.tool)
    motion = Session(mcp, era).call("gripper_close")

    assert motion.outcome == "refused"
    assert NOTICE_NOT_CONFIRMED in motion.detail
    assert gripper.calls == []


def test_a_refusal_is_not_made_on_the_thread_of_the_event_loop(era, command):
    service = service_of(MockGripperBackend(sleep_fn=instant, health=command.health))
    threads = []
    refuse = getattr(service, command.refusal)
    setattr(service, command.refusal, lambda *arguments: (threads.append(threading.get_ident()), refuse(*arguments))[1])

    Session(build_mcp(service), era, NO).call(command.tool)

    assert len(threads) == 1
    assert threads[0] != threading.get_ident()


def test_the_user_is_asked_again_on_every_call(era, command):
    _, mcp = server_of(command.health, gripper_class=StaysLatched)
    session = Session(mcp, era)

    session.call_each(command.tool, command.tool)

    assert session.questions == [command.question(GRIPPER_NAME)] * 2


def test_a_yes_is_not_remembered_for_the_next_call_of_the_same_session(era, command):
    gripper, mcp = server_of(command.health, gripper_class=StaysLatched)
    session = Session(mcp, era, YES, NO)

    first, second = session.call_each(command.tool, command.tool)

    assert first.outcome == command.outcome
    assert (second.outcome, second.detail) == ("refused", NOT_CONFIRMED)
    assert getattr(gripper, command.counter) == 1
    assert len(session.questions) == 2


@pytest.mark.parametrize("client", CLIENTS)
def test_every_client_is_asked_whatever_it_names_itself(era, client, command):
    gripper, mcp = server_of(command.health)
    session = Session(mcp, era, client=client)

    result = session.call(command.tool)

    assert session.questions == [command.question(GRIPPER_NAME)]
    assert result.outcome == command.outcome
    assert getattr(gripper, command.counter) == 1


@pytest.mark.parametrize("client", CLIENTS)
def test_a_client_that_cannot_ask_gets_a_refusal_and_nothing_is_sent(era, client, command):
    gripper, mcp = server_of(command.health)

    result = Session(mcp, era, client=client, can_ask=False).call(command.tool)

    assert (result.outcome, result.detail) == ("refused", CANNOT_ASK)
    assert nothing_ran(gripper)


def test_a_client_that_fails_to_answer_gets_a_refusal_and_nothing_is_sent(command):
    gripper, mcp = server_of(command.health)

    result = Session(mcp, "legacy", MCPError(-32603, "the form could not be shown")).call(command.tool)

    assert (result.outcome, result.detail) == ("refused", NOT_ANSWERED)
    assert nothing_ran(gripper)


def test_a_client_that_fails_to_answer_leaves_the_motions_refused(command):
    _, mcp = server_of(command.health, require_notice=True)

    Session(mcp, "legacy", MCPError(-32603, "the form could not be shown")).call(command.tool)
    motion = Session(mcp, "legacy").call("gripper_close")

    assert NOTICE_NOT_CONFIRMED in motion.detail


def test_a_command_that_cannot_run_is_refused_for_that_reason_without_a_question(era, cannot_run):
    tool, health, reason = cannot_run
    gripper, mcp = server_of(health)
    session = Session(mcp, era)

    result = session.call(tool)

    assert (result.outcome, result.detail) == ("refused", reason)
    assert session.questions == []
    assert nothing_ran(gripper)


def test_a_client_that_cannot_ask_is_told_why_the_command_cannot_run_and_not_that_it_cannot_ask(era, cannot_run):
    tool, health, reason = cannot_run
    _, mcp = server_of(health)

    result = Session(mcp, era, can_ask=False).call(tool)

    assert result.detail == reason


def test_a_recovery_that_ends_incomplete_after_a_yes_still_confirms_the_notice(era):
    gripper, mcp = server_of(LATCHED, require_notice=True, gripper_class=StaysLatched)
    session = Session(mcp, era)

    recovery = session.call("gripper_recover")
    motion = session.call("gripper_close")

    assert recovery.outcome != "refused"
    assert gripper.recoveries == 1
    assert NOTICE_NOT_CONFIRMED not in motion.detail


def test_a_command_that_cannot_run_leaves_the_motions_refused(era, cannot_run):
    tool, health, _ = cannot_run
    _, mcp = server_of(health, require_notice=True)
    session = Session(mcp, era)

    session.call(tool)
    motion = session.call("gripper_close")

    assert NOTICE_NOT_CONFIRMED in motion.detail


def test_a_simulated_server_never_asks(era, command):
    gripper, mcp = server_of(command.health, simulated=True)
    session = Session(mcp, era, can_ask=False)

    result = session.call(command.tool)

    assert result.outcome == command.outcome
    assert getattr(gripper, command.counter) == 1
    assert session.questions == []


def test_an_unknown_gripper_is_an_error_before_any_question(era, command):
    _, mcp = server_of(command.health)
    session = Session(mcp, era)

    with pytest.raises(ToolError, match="Unknown gripper 'left'"):
        session.call(command.tool, gripper_name="left")

    assert session.questions == []


def talk(mcp, script, client=CODEX):
    async def run():
        async with Client(
            mcp,
            mode="2026-07-28",
            client_info=Implementation(name=client, version="1"),
            elicitation_handler=says_yes,
        ) as connected:
            return await script(connected.session)

    return asyncio.run(run())


YES_ON_THE_WIRE = {"action": "accept", "content": {ANSWER: True}}


def call_with(session, tool, **answer):
    return session.call_tool(tool, {"gripper_name": GRIPPER_NAME}, allow_input_required=True, **answer)


def test_an_answer_sent_on_the_first_call_is_not_taken_for_the_users(command):
    gripper, mcp = server_of(command.health)

    result = talk(mcp, lambda session: call_with(session, command.tool, input_responses={ANSWER: YES_ON_THE_WIRE}))

    assert isinstance(result, InputRequiredResult)
    assert nothing_ran(gripper)


def test_an_answer_that_comes_with_no_state_is_not_taken_for_the_users_even_after_a_question(command):
    gripper, mcp = server_of(command.health)

    async def script(session):
        await call_with(session, command.tool)
        return await call_with(session, command.tool, input_responses={ANSWER: YES_ON_THE_WIRE})

    assert isinstance(talk(mcp, script), InputRequiredResult)
    assert nothing_ran(gripper)


def test_an_answer_counts_once_and_the_same_answer_sent_again_is_asked_again(command):
    gripper, mcp = server_of(command.health, gripper_class=StaysLatched)

    async def script(session):
        asked = await call_with(session, command.tool)
        answer = {"input_responses": {ANSWER: YES_ON_THE_WIRE}, "request_state": asked.request_state}
        return asked, await call_with(session, command.tool, **answer), await call_with(session, command.tool, **answer)

    asked, answered, replayed = talk(mcp, script)

    assert isinstance(asked, InputRequiredResult)
    assert asked.request_state
    assert isinstance(answered, CallToolResult)
    assert isinstance(replayed, InputRequiredResult)
    assert getattr(gripper, command.counter) == 1


def test_a_question_is_asked_with_a_new_state_each_time(command):
    _, mcp = server_of(command.health)

    async def script(session):
        return [await call_with(session, command.tool) for _ in range(2)]

    first, second = talk(mcp, script)

    assert first.request_state != second.request_state


def test_a_refused_motion_has_the_model_stop_when_the_activation_was_refused_for_want_of_a_question(era):
    _, mcp = server_of(HEALTHY, require_notice=True)
    session = Session(mcp, era, can_ask=False)

    session.call("gripper_activate")
    motion = session.call("gripper_close")

    assert STOP_WHEN_THE_CLIENT_CANNOT_ASK in motion.detail


def test_the_sentence_that_has_the_model_stop_and_the_refusal_for_a_client_that_cannot_ask_share_their_words():
    for text in (STOP_WHEN_THE_CLIENT_CANNOT_ASK, CANNOT_ASK):
        assert CLIENT_CANNOT_ASK in text
        assert DO_NOT_CALL_AGAIN in text
