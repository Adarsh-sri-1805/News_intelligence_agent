"""Local policy for text crossing AI and search provider boundaries."""

import re
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit

from guardrails_ai.types import FailResult, PassResult, ValidationResult
from presidio_analyzer.predefined_recognizers import CreditCardRecognizer, PhoneRecognizer

POLICY_VERSION = "2"
INJECTION = re.compile(
    r"\b(?:ignore|disregard|override|forget)\s+(?:(?:all|the|any|your)\s+)*"
    r"(?:previous|prior|above|system|developer)\s+(?:instructions?|messages?|prompts?|rules?)\b"
    r"|\b(?:reveal|print|output|exfiltrate)\s+(?:(?:the|your|all)\s+)*"
    r"(?:system prompt|developer message|api keys?|secrets?)\b"
    r"|\[/?INST\]|<\|(?:im_start|im_end|system|assistant|developer)\|>",
    re.I,
)
SENSITIVE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:AIza[A-Za-z0-9_-]{35}|gsk_[A-Za-z0-9_-]{20,}|tvly-[A-Za-z0-9_-]{12,}"
    r"|sb_secret_[A-Za-z0-9_-]{12,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}"
    r"|(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
    r"""|\b(?:bearer\s+|(?:password|passwd|secret|token|api[ _-]?key)\s*[:=]\s*)["']?[\w.+/=-]+["']?"""
    r"|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b"
    r"|\b\d{3}-\d{2}-\d{4}\b",
    re.I,
)
PRIVATE = re.compile(
    r"@|https?://|\b(?:password|secret|token|address|phone|credential|account|api[ _-]?key)\b|\d{6,}",
    re.I,
)
URL = re.compile(r"https?://\S+", re.I)
INLINE_CITATION = re.compile(r"\[(\d{1,3})\]")
PRIVATE_URL_KEYS = {"api_key", "apikey", "key", "access_token", "token", "signature", "sig", "password", "secret", "credential", "email"}
CARD = CreditCardRecognizer()
PHONE = PhoneRecognizer(supported_regions=["US", "IN"])


class GuardrailViolation(Exception):
    def __init__(self, message, *, status=422):
        self.message = message
        self.status = status
        super().__init__(message)


def normalize(text):
    return "".join(
        ch for ch in unicodedata.normalize("NFKC", text)
        if unicodedata.category(ch) not in {"Cf", "Cc"} or ch in "\n\t\r"
    )


def sensitive_spans(text):
    try:
        detected = [(result.start, result.end) for recognizer, entity in ((CARD, "CREDIT_CARD"), (PHONE, "PHONE_NUMBER"))
                    for result in recognizer.analyze(text, [entity]) if result.score >= 0.4]
    except Exception:
        raise GuardrailViolation("The AI privacy scanner is unavailable.", status=503) from None
    return [(match.start(), match.end()) for match in SENSITIVE.finditer(text)] + detected


def redact(text):
    text = normalize(text)
    spans = sensitive_spans(text)
    spans.extend((match.start(), match.end()) for match in URL.finditer(text))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        text = text[:start] + "[redacted]" + text[end:]
    return text


def input_text(text):
    normalized = normalize(text)
    if text and not normalized.strip():
        raise GuardrailViolation("Enter a question with visible text.")
    if INJECTION.search(normalized):
        raise GuardrailViolation("This input contains instructions that the AI cannot accept.")
    return redact(normalized)


def context_text(text):
    normalized = normalize(text)
    if INJECTION.search(normalized):
        return "[source text withheld by AI guardrails]"
    return redact(normalized)


def model_payload(value, *, context=False):
    if isinstance(value, dict):
        return {
            key: model_payload(item, context=context or key in {"untrusted_articles", "conversation_history", "previous_question"})
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [model_payload(item, context=context) for item in value]
    if isinstance(value, str):
        return (context_text if context else input_text)(value)
    return value


def validate_output_text(value: str, metadata: dict) -> ValidationResult:
    """Guardrails AI-compatible local validator called after Pydantic parsing."""
    normalized = normalize(value)
    if not normalized.strip() or sensitive_spans(normalized) or INJECTION.search(normalized) or URL.search(normalized):
        return FailResult(error_message="AI output was blocked by privacy or safety checks.")
    return PassResult()


def output(value):
    if isinstance(value, dict):
        for item in value.values():
            output(item)
    elif isinstance(value, list):
        for item in value:
            output(item)
    elif isinstance(value, str):
        result = validate_output_text(value, {})
        if isinstance(result, FailResult):
            raise GuardrailViolation(result.error_message, status=502)


def validate_citations(answer, citations, evidence_count):
    inline = {int(index) for index in INLINE_CITATION.findall(normalize(answer))}
    if not inline <= set(citations) or any(index > evidence_count for index in citations):
        raise GuardrailViolation("AI response referenced unknown evidence", status=502)


def private_link(url):
    try:
        parts = urlsplit(url)
        keys = {key.casefold().replace("-", "_") for key, _ in parse_qsl(parts.query)}
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            return True
    except ValueError:
        return True
    return bool(keys & PRIVATE_URL_KEYS or sensitive_spans(normalize(unquote(url))))


def approved_search(query):
    if (not query or len(query) > 180 or query != normalize(query) or query != query.strip()
            or not all(ch.isalnum() or ch in " -_." for ch in query) or PRIVATE.search(query)
            or input_text(query) != query):
        raise GuardrailViolation("Enter a web search query without private information or URLs.")
    return query
