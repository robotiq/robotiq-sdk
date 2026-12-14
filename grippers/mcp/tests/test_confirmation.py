import asyncio
from types import SimpleNamespace

import anyio
import pytest
from fakes.gripper import YES
from fastmcp.client.elicitation import ElicitResult
from mcp_types import (
    ClientCapabilities,
    ElicitationCapability,
    FormElicitationCapability,
    ListRootsResult,
    UrlElicitationCapability,
)

from robotiq_mcp.backend import README_POINTER, RECOVERY_EFFECT, SAFETY_NOTICE, SAFETY_RULES
from robotiq_mcp.confirmation import (
    ANSWER,
    MAX_OPEN_QUESTIONS,
    NOT_ANSWERED,
    Confirmation,
    activation_question,
    can_show_a_form,
    recovery_question,
    said_yes,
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
