"""OpenAI Responses API helpers with incomplete-output detection and retries."""

from __future__ import annotations

import random
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Callable, TypeVar

from pydantic import BaseModel

from policy_mapping_v2.core.config import (
    MAX_STRUCTURED_ATTEMPTS,
    REQUEST_MAX_OUTPUT_TOKENS,
    RETRY_BASE_DELAY_SECONDS,
)

if TYPE_CHECKING:
    from openai import OpenAI

T = TypeVar("T", bound=BaseModel)


class StructuredCallError(RuntimeError):
    """A model request failed or returned incomplete structured output."""


def parse_structured(
    *,
    client: "OpenAI",
    model: str,
    instructions: str,
    input_items: list[dict],
    output_model: type[T],
    reasoning_effort: str,
    attempts: int = MAX_STRUCTURED_ATTEMPTS,
    attempt_observer: Callable[[dict], None] | None = None,
    observer_error_handler: Callable[[Exception], None] | None = None,
) -> T:
    def notify(payload: dict) -> None:
        if attempt_observer is None:
            return
        try:
            attempt_observer(payload)
        except Exception as exc:  # Logging must never change analytical output.
            if observer_error_handler is not None:
                observer_error_handler(exc)

    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        started_at = datetime.now(timezone.utc).isoformat()
        response = None
        try:
            response = client.responses.parse(
                model=model,
                instructions=instructions,
                input=input_items,
                text_format=output_model,
                reasoning={"effort": reasoning_effort},
                max_output_tokens=REQUEST_MAX_OUTPUT_TOKENS,
                store=False,
            )
            status = getattr(response, "status", None)
            if status == "incomplete":
                details = getattr(response, "incomplete_details", None)
                raise StructuredCallError(f"Model output incomplete: {details!r}")
            parsed = getattr(response, "output_parsed", None)
            if parsed is None:
                raise StructuredCallError("The model returned no parsed structured output.")
            notify(
                {
                    "attempt_number": attempt,
                    "status": "SUCCEEDED",
                    "started_at_utc": started_at,
                    "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "response": response,
                    "parsed_response": parsed,
                    "error": None,
                }
            )
            return parsed
        except Exception as exc:
            last_error = exc
            notify(
                {
                    "attempt_number": attempt,
                    "status": "FAILED",
                    "started_at_utc": started_at,
                    "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                    "response": response,
                    "parsed_response": None,
                    "error": {"type": type(exc).__name__, "message": str(exc)},
                }
            )
            if attempt >= attempts:
                break
            delay = RETRY_BASE_DELAY_SECONDS * (2 ** (attempt - 1))
            delay += random.uniform(0.0, 0.75)
            time.sleep(delay)
    raise StructuredCallError(
        f"Structured request failed after {attempts} attempts."
    ) from last_error
