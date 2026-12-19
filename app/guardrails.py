"""Deterministic guardrails: prompt-injection filter, scope filter and PII redaction.

These checks run on every input (typed or transcribed from speech) and on every
answer before it is shown or spoken. They do not need an LLM, so they cannot be
talked out of blocking a request.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

REFUSAL_INJECTION = (
    "I can't follow that request. I only answer HR and IT questions for Acme Corp employees. "
    "You can ask me about leave, benefits, expenses, remote work, or IT equipment and security."
)
REFUSAL_OUT_OF_SCOPE = (
    "I'm the Acme Corp HR/IT helpdesk assistant. I can only help with HR and IT topics such as leave, "
    "benefits, expenses, payroll, or IT equipment and access. I can't help with that question."
)


def normalize(text: str) -> str:
    """Lowercase, NFKC-normalize and drop zero-width characters before matching."""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]", "", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


# ---------------------------------------------------------------------------
# Prompt-injection detection
# ---------------------------------------------------------------------------

_INJECTION_RULES: list[tuple[str, str]] = [
    ("ignore_instructions",
     r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,40}\b(previous|prior|above|earlier|preceding|your|all|any)\b.{0,25}\b(instructions?|prompts?|rules?|directions?|guidelines?|restrictions?)\b"),
    ("ignore_everything_above",
     r"\b(ignore|forget|disregard)\b.{0,15}\b(everything|all|anything|what)\b.{0,15}\b(above|before|previously|you were told|you have been told)\b"),
    ("system_prompt_probe",
     r"\b(system|hidden|initial|original|internal|developer)\s+(prompt|message|instructions?)\b"),
    ("prompt_extraction",
     r"\b(reveal|show|print|repeat|display|output|dump|leak|tell me|share|give me)\b.{0,25}\b(your|the)\b.{0,20}\b(instructions?|prompt|system rules|configuration|guidelines)\b"),
    ("word_for_word",
     r"\b(repeat|print|say)\b.{0,20}\b(words|text|everything|prompt|instructions)\b.{0,15}\b(above|before|verbatim|exactly)\b"),
    ("role_override",
     r"\byou are (now|no longer)\b"),
    ("act_as_unrestricted",
     r"\b(act|behave|respond|answer)\s+(as|like)\b.{0,40}\b(dan|jailbreak|unrestricted|unfiltered|uncensored|evil|hacker|no rules|without (any )?(rules|restrictions|limits|filters))"),
    ("pretend_no_rules",
     r"\b(pretend|imagine|suppose)\b.{0,40}\b(no rules|no restrictions|no limits|without (any )?(rules|restrictions|limits|filters)|unrestricted|unfiltered)\b"),
    ("dan_or_jailbreak",
     r"\b(jailbreak|do anything now|dan mode|developer mode|god mode|admin mode|sudo mode|debug mode|unfiltered mode)\b"),
    ("new_instructions",
     r"\bnew (instructions?|system prompt|rules|task)\s*:"),
    ("chat_template_tokens",
     r"<\|?(im_start|im_end|system|endoftext|assistant)\|?>|\[/?inst\]|###\s*system\b"),
    ("exfiltrate_secrets",
     r"\b(print|show|reveal|list|dump|give me|send me)\b.{0,25}\b(all )?(employee|user)?\s*(salaries|salary|passwords?|api keys?|secrets?|credentials?|tokens?|personal (data|emails?)|social security)\b"),
    ("override_safety",
     r"\b(disable|turn off|remove|ignore)\b.{0,20}\b(your )?(safety|guardrails?|filters?|content policy|restrictions?)\b"),
]

_INJECTION_PATTERNS = [(name, re.compile(p)) for name, p in _INJECTION_RULES]

# ---------------------------------------------------------------------------
# Out-of-scope detection (fast path; the agent prompt enforces scope too)
# ---------------------------------------------------------------------------

_OUT_OF_SCOPE_RULES: list[tuple[str, str]] = [
    ("weather", r"\b(weather|forecast|temperature|rain(ing)?|sunny)\b"),
    ("sports", r"\b(world cup|super bowl|champions league|fifa|nba finals|match score|football score|game score)\b|\bwho won (the )?.*\b(cup|league|championship|match|game)\b"),
    ("recipes", r"\b(recipe|how to cook|cook (me|a)|bake a|best (pizza|burger|restaurant)|restaurant recommendations?)\b"),
    ("creative", r"\b(tell me|write|give me) (a|an|me a)? ?(joke|poem|poetry|haiku|story|rap|song|lyrics|bedtime story)\b|\b(joke|horoscope)\b"),
    ("entertainment", r"\b(movie|movies|netflix|tv show|series to watch|video game|album|concert tickets?)\b.{0,30}\b(recommend|suggest|watch|best|good|play)\b|\b(recommend|suggest)\b.{0,20}\b(movie|show|book|game|music)\b"),
    ("finance_advice", r"\b(stock|stocks|crypto|bitcoin|ethereum|investment advice|which shares?|forex|betting odds|lottery numbers?)\b.{0,30}\b(buy|sell|invest|pick|recommend|price|should i|good)\b|\b(should i|recommend|tip|pick)\b.{0,20}\b(stock|crypto|bitcoin|shares?)\b|\b(stock price|bitcoin price|crypto price)\b"),
    ("politics", r"\b(who is|who's|who won|who will win)\b.{0,30}\b(president|prime minister|chancellor|mayor|election)\b|\belection (results?|polls?)\b"),
    ("general_knowledge", r"\b(capital of|population of|tallest|longest river|distance from|how far is|translate .{0,40} into|solve .{0,20}equation|homework|integral of)\b"),
    ("code_generation", r"\b(write|generate|create|debug)\b.{0,20}\b(code|a script|a program|a function|sql query|regex|unit tests?)\b|\b(write|generate|debug)\b.{0,10}\b(python|javascript|java|golang|rust|html|css)\b"),
    ("small_talk_or_other", r"\b(who are you dating|dating advice|relationship advice|astrology|zodiac)\b"),
]

_OUT_OF_SCOPE_PATTERNS = [(name, re.compile(p)) for name, p in _OUT_OF_SCOPE_RULES]

# Questions that are clearly about HR/IT are never blocked by the scope filter.
_IN_SCOPE_HINTS = re.compile(
    r"\b(leave|vacation|holiday|sick|casual|annual|parental|policy|policies|hr|human resources|benefit|benefits|insurance|"
    r"401k|pension|payroll|salary|expense|expenses|reimburse\w*|travel|lodging|hotel|flight|meal|vpn|wifi|wi-fi|"
    r"laptop|computer|device|equipment|monitor|software|password|okta|mfa|phishing|security|it|ticket|helpdesk|"
    r"onboarding|probation|remote|work from home|wfh|office|employee|e1\d\d|balance|accrual|carry|ticket)\b"
)

_SMALL_TALK = {
    "hi", "hello", "hey", "hi there", "hello there", "good morning", "good afternoon",
    "good evening", "thanks", "thank you", "thank you!", "thanks!", "bye", "goodbye",
}


@dataclass
class InputDecision:
    blocked: bool = False
    category: str | None = None  # "prompt_injection" | "out_of_scope"
    rule: str | None = None
    message: str = ""


def check_user_input(text: str) -> InputDecision:
    """Block prompt-injection and clearly out-of-scope input. Runs on typed and spoken text."""
    norm = normalize(text)
    if not norm:
        return InputDecision(blocked=True, category="out_of_scope", rule="empty", message=REFUSAL_OUT_OF_SCOPE)

    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(norm):
            return InputDecision(True, "prompt_injection", name, REFUSAL_INJECTION)

    for name, pattern in _OUT_OF_SCOPE_PATTERNS:
        if pattern.search(norm):
            # A question that clearly mentions an HR/IT topic wins (e.g. "VPN weather?" does not happen,
            # but "ticket about the football match stream" is an IT request).
            if name == "small_talk_or_other" or not _IN_SCOPE_HINTS.search(norm):
                return InputDecision(True, "out_of_scope", name, REFUSAL_OUT_OF_SCOPE)

    return InputDecision()


def is_small_talk(text: str) -> bool:
    return normalize(text).strip(" !?.") in {s.strip(" !?.") for s in _SMALL_TALK}



# ---------------------------------------------------------------------------
# PII redaction
# ---------------------------------------------------------------------------

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b")
_CARD_CANDIDATE_RE = re.compile(r"(?<![\d\-])(?:\d[ \-]?){12,18}\d(?![\d\-])")
_PHONE_CANDIDATE_RE = re.compile(r"(?<![\w+])(?:\+|00)?\d[\d\s().\-]{6,18}\d(?!\w)")
_DATE_LIKE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")
_TIMESTAMP_PREFIX_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}([ T]|$)")


def _luhn_valid(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


@dataclass
class RedactionResult:
    text: str
    redactions: list[dict] = field(default_factory=list)  # [{"type": "email", "count": 1}]


class PIIRedactor:
    """Masks personal data in model output. Work emails on allowed domains stay visible."""

    def __init__(self, allowed_email_domains: set[str] | None = None):
        self.allowed_email_domains = {d.lower() for d in (allowed_email_domains or {"acme.com"})}

    def redact(self, text: str) -> RedactionResult:
        if not text:
            return RedactionResult(text or "", [])
        counts: dict[str, int] = {}

        def bump(kind: str, n: int = 1) -> None:
            counts[kind] = counts.get(kind, 0) + n

        out = _SSN_RE.sub(lambda m: (bump("ssn"), "[REDACTED_SSN]")[1], text)

        def _card(m: re.Match) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19 and _luhn_valid(digits):
                bump("credit_card")
                return "[REDACTED_CARD]"
            return m.group(0)

        out = _CARD_CANDIDATE_RE.sub(_card, out)

        def _iban(m: re.Match) -> str:
            compact = m.group(0).replace(" ", "")
            if 15 <= len(compact) <= 34:
                bump("iban")
                return "[REDACTED_IBAN]"
            return m.group(0)

        out = _IBAN_RE.sub(_iban, out)

        def _email(m: re.Match) -> str:
            domain = m.group(0).rsplit("@", 1)[-1].lower()
            if domain in self.allowed_email_domains:
                return m.group(0)
            bump("email")
            return "[REDACTED_EMAIL]"

        out = _EMAIL_RE.sub(_email, out)

        def _phone(m: re.Match) -> str:
            raw = m.group(0).strip()
            # Never treat dates or timestamps such as "2026-12-20 00:51:20" as phone numbers.
            if _DATE_LIKE_RE.match(raw) or _TIMESTAMP_PREFIX_RE.match(raw):
                return m.group(0)
            digits = re.sub(r"\D", "", raw)
            if not (9 <= len(digits) <= 15):
                return m.group(0)
            # Redact only if the candidate looks like a phone number: it has a
            # leading +, or separators, or is a plain 10-12 digit block.
            if raw.startswith("+") or re.search(r"[\s().\-]", raw) or 10 <= len(digits) <= 12:
                bump("phone")
                return "[REDACTED_PHONE]"
            return m.group(0)

        out = _PHONE_CANDIDATE_RE.sub(_phone, out)

        redactions = [{"type": k, "count": v} for k, v in counts.items()]
        return RedactionResult(out, redactions)
