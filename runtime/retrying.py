from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import httpx

from . import model_options
from .completions import ReplyCut, StreamFailure
from .errors import BrainError, Unanswered, Unreadable, api_error
from .providers import registry
from .refusals import refusal_mentions_reasoning, refusal_reason, refusal_status, refuses_pictures, refuses_size
from .unsettled import forget_request

if TYPE_CHECKING:
    from .planner import Call

LINES_ONLY = "Your reply ran out of room before its first action line. Reply now with the action lines only."


@dataclass(frozen=True)
class Attempt:
    """One request of a turn: its messages, its language and what it is allowed to spend."""

    messages: list[dict[str, object]]
    lang: str
    reasoning_error: BrainError | None = None
    dropped_picture: bool = False
    reads_no_pictures: bool = False
    remembers_reasoning: bool = False
    maximum_tokens: int | None = None
    leaves_thought_out: bool = False


class Refused(Exception):
    """The provider refused a request, carrying the answer the one retry may read."""

    def __init__(self, response: httpx.Response, body: dict[str, object]) -> None:
        """Keep the refused response and the body it refused."""
        super().__init__("the provider refused the request")
        self.response, self.body = response, body


def refusal_error(response: httpx.Response, provider: str) -> BrainError:
    """The error for a refused request, carrying the vendor's own short reason when it has one."""
    reason = refusal_reason(response)
    message = f"{provider} HTTP {response.status_code}"

    return api_error(message if reason is None else f"{message}: {reason}", refusal_status(response), is_uncharged=True)


def lost_error(error: httpx.HTTPError, provider: str, call: Call) -> Unanswered:
    """The error for a request with no answer, which costs nothing when it never reached the service."""
    is_uncharged = isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout))
    if is_uncharged:
        forget_request(call)

    return Unanswered(f"{provider}: {type(error).__name__}", is_uncharged=is_uncharged)


def next_attempt(call: Call, attempt: Attempt, refused: Refused) -> Attempt:
    """The one retry a refusal allows, or the first refusal raised when none is left."""
    forget_request(call)
    response = refused.response
    vendor = registry.vendor_for(call.provider)
    is_local = vendor is not None and vendor.is_local
    decision = model_options.Refusal(refusal_status(response), refused.body, call.has_picture,
                                     attempt.reasoning_error is not None,
                                     refuses_pictures=is_local and refuses_pictures(response),
                                     refuses_no_thought=is_local and refusal_mentions_reasoning(response)).retry()
    if decision is model_options.Retry.WITH_REASONING:
        error = refusal_error(response, call.provider)
        return replace(attempt, reasoning_error=error, remembers_reasoning=refusal_mentions_reasoning(response))
    if decision is model_options.Retry.WITHOUT_PICTURE:
        call.has_picture, call.picture_omitted = False, True
        return Attempt(model_options.without_picture(attempt.messages), attempt.lang,
                       attempt.reasoning_error, dropped_picture=True, reads_no_pictures=not refuses_size(response),
                       maximum_tokens=attempt.maximum_tokens)
    if attempt.reasoning_error is not None:
        raise attempt.reasoning_error
    raise refusal_error(response, call.provider)


def after_cut(cut: ReplyCut, body: dict[str, object], attempt: Attempt) -> Attempt | None:
    """The one attempt a reply cut before any line allows: with more room, or else asked to leave the thought out."""
    if not cut.truncated or attempt.maximum_tokens is not None:
        return None

    roomy = replace(attempt, maximum_tokens=model_options.MAX_TOKENS_WITH_REASONING)
    if model_options.reply_limit(body) < model_options.MAX_TOKENS_WITH_REASONING:
        return roomy

    return replace(roomy, leaves_thought_out=True, messages=[*attempt.messages, {"role": "user", "content": LINES_ONLY}])


def cut_error(cut: ReplyCut, message: str) -> BrainError:
    """The error for a reply with no whole line: one that never said how it ended was lost on its way."""
    return Unreadable(message) if cut.is_lost else BrainError(message)


def stream_error(failure: StreamFailure, message: str) -> BrainError:
    """The error for a stream that failed: what the service said of it, or a reply nobody could read."""
    return Unreadable(message) if failure.is_malformed else api_error(message, failure.status_code)
