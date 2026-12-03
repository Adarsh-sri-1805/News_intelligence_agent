import json
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
import re

import httpx


@dataclass(frozen=True)
class Completion:
    text: str
    usage: tuple[int, int, int] | None


class ProviderError(Exception):
    def __init__(self, *, status: int | None = None, retry_after: float | None = None, transient=False, daily=False):
        self.daily = daily
        self.status = status
        self.retry_after = retry_after
        self.transient = transient or status in {408, 500, 502, 503, 504}


def normalize_error(status, response=None, error_details=None):
    retry_after = None
    if response is not None and (value := response.headers.get("retry-after")):
        try:
            retry_after = max(0, int(value))
        except ValueError:
            try:
                retry_after = max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError):
                pass
    daily = False
    if status == 429 and response is not None:
        # Groq's remaining-request header measures the daily request window.
        daily = response.headers.get("x-ratelimit-remaining-requests") == "0"
        reset = response.headers.get("x-ratelimit-reset-requests", "")
        if daily and (duration := re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", reset)):
            hours, minutes, seconds = (float(part or 0) for part in duration.groups())
            retry_after = max(retry_after or 0, hours * 3600 + minutes * 60 + seconds) or None
    if isinstance(error_details, dict):
        error = error_details.get("error", {})
        details = error.get("details") if isinstance(error, dict) else None
        for detail in details if isinstance(details, list) else ():
            if not isinstance(detail, dict):
                continue
            if status == 429 and detail.get("@type") == "type.googleapis.com/google.rpc.QuotaFailure":
                violations = detail.get("violations")
                daily |= isinstance(violations, list) and any(
                    "perday" in re.sub(r"[^a-z]", "", str(violation.get("quotaId", "")).lower())
                    for violation in violations if isinstance(violation, dict)
                )
            if detail.get("@type") == "type.googleapis.com/google.rpc.RetryInfo":
                delay = detail.get("retryDelay")
                if isinstance(delay, str) and re.fullmatch(r"\d{1,8}(?:\.\d{1,9})?s", delay):
                    retry_after = max(retry_after or 0, float(delay[:-1]))
    return ProviderError(status=status, retry_after=retry_after, daily=daily)


class GroqProvider:
    def __init__(self, key, model, timeout):
        self.key = key
        self.model = model
        self.timeout = timeout

    async def generate(self, system, payload, schema, output_tokens):
        from groq import APIConnectionError, APIStatusError, AsyncGroq

        try:
            async with AsyncGroq(api_key=self.key, max_retries=0, timeout=self.timeout) as client:
                response = await client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system + "\nJSON schema: " + json.dumps(schema)},
                        {"role": "user", "content": payload},
                    ],
                    service_tier="on_demand",
                    response_format={"type": "json_object"},
                    reasoning_effort="low",
                    max_completion_tokens=output_tokens,
                )
        except APIStatusError as exc:
            raise normalize_error(exc.status_code, exc.response) from None
        except APIConnectionError:
            raise ProviderError(transient=True) from None

        usage = response.usage
        return Completion(
            (response.choices[0].message.content or "") if response.choices else "",
            (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens) if usage else None,
        )


class GeminiProvider:
    def __init__(self, key, model, timeout):
        self.key = key
        self.model = model
        self.timeout = timeout

    def for_model(self, model):
        return GeminiProvider(self.key, model, self.timeout)

    async def generate(self, system, payload, schema, output_tokens):
        from google import genai
        from google.genai import errors, types

        try:
            options = types.HttpOptions(
                timeout=int(self.timeout * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            )
            client = genai.Client(api_key=self.key, vertexai=False, http_options=options)
            async with client.aio as async_client:
                response = await async_client.models.generate_content(
                    model=self.model,
                    contents=payload,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        response_mime_type="application/json",
                        response_json_schema=schema,
                        max_output_tokens=output_tokens,
                        thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                        **({"automatic_continuation": False}
                           if "automatic_continuation" in types.GenerateContentConfig.model_fields else {}),
                    ),
                )
        except errors.APIError as exc:
            raise normalize_error(exc.code, getattr(exc, "response", None), exc.details) from None
        except httpx.TransportError:
            raise ProviderError(transient=True) from None

        usage = response.usage_metadata
        if usage is None:
            return Completion(response.text or "", None)
        input_tokens = usage.prompt_token_count or 0
        output_tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        return Completion(response.text or "", (input_tokens, output_tokens, usage.total_token_count or input_tokens + output_tokens))

