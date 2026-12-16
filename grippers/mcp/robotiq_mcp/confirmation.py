import secrets

import anyio
from fastmcp import Context
from mcp.shared.exceptions import MCPError
from mcp_types import ElicitationCapability, ElicitRequest, ElicitRequestFormParams, ElicitResult, InputRequiredResult
from mcp_types.version import MODERN_PROTOCOL_VERSIONS

from robotiq_mcp.backend import CLIENT_CANNOT_ASK, DO_NOT_CALL_AGAIN, RECOVERY_EFFECT, SAFETY_RULES

ANSWER = "confirm"
MAX_OPEN_QUESTIONS = 64
FORM = {
    "type": "object",
    "properties": {
        ANSWER: {"type": "boolean", "title": "Go ahead: the fingers may sweep their full range", "default": False}
    },
    "required": [ANSWER],
}
NOT_CONFIRMED = (
    "Nothing was sent: the user did not confirm. Tell the user the gripper was not touched, and call this "
    "again only when they ask for it."
)
NOT_ANSWERED = (
    "Nothing was sent: the client did not return an answer to the question. Tell the user the gripper was not "
    "touched, and call this again only when they ask for it."
)
CANNOT_ASK = (
    f"Nothing was sent: {CLIENT_CANNOT_ASK}, and the fingers sweep their full range. Tell the user, and "
    f"{DO_NOT_CALL_AGAIN}."
)


def activation_question(gripper_name: str) -> str:
    return f"Activate the gripper `{gripper_name}`? {SAFETY_RULES}"


def recovery_question(gripper_name: str) -> str:
    return f"Recover the gripper `{gripper_name}`? The reset {RECOVERY_EFFECT}. {SAFETY_RULES}"


def can_show_a_form(capability: ElicitationCapability | None) -> bool:
    return capability is not None and (capability.form is not None or capability.url is None)


def said_yes(answer: object) -> bool:
    return isinstance(answer, ElicitResult) and answer.action == "accept" and (answer.content or {}).get(ANSWER) is True


class Confirmation:
    def __init__(self) -> None:
        self._open_questions: dict[str, None] = {}

    def open_question(self) -> str:
        token = secrets.token_urlsafe(16)
        self._open_questions[token] = None
        if len(self._open_questions) > MAX_OPEN_QUESTIONS:
            del self._open_questions[next(iter(self._open_questions))]
        return token

    def close_question(self, token: str | None) -> bool:
        if token is None or token not in self._open_questions:
            return False
        del self._open_questions[token]
        return True

    async def ask_to_confirm(self, ctx: Context, question: str) -> InputRequiredResult | str | None:
        session = ctx.session
        capabilities = session.client_capabilities
        if not can_show_a_form(capabilities.elicitation if capabilities is not None else None):
            return CANNOT_ASK
        if session.protocol_version in MODERN_PROTOCOL_VERSIONS:
            answer = (ctx.input_responses or {}).get(ANSWER)
            if answer is None or not self.close_question(ctx.request_state):
                form = ElicitRequestFormParams(message=question, requested_schema=FORM)
                return InputRequiredResult(
                    input_requests={ANSWER: ElicitRequest(params=form)}, request_state=self.open_question()
                )
        else:
            try:
                answer = await session.elicit(
                    message=question, requested_schema=FORM, related_request_id=ctx.request_id
                )
            except (MCPError, anyio.ClosedResourceError, anyio.BrokenResourceError):
                return NOT_ANSWERED
        return None if said_yes(answer) else NOT_CONFIRMED
