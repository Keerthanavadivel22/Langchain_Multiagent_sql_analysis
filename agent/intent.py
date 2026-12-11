"""Rule-based intent detection (no model call needed).

The original supervisor spent a model call per message on a decision that
keywords settle reliably.  Set SUPERVISOR_MODE=llm to also consult the model.
"""
from __future__ import annotations

import re

CHART_RE = re.compile(
    r"\b(charts?|graphs?|plots?|visuali[sz](?:e|ation)s?|histograms?)\b"
    r"|\bas\s+an?\s+(?:pie|bar|line)\b",
    re.IGNORECASE,
)
ANALYSIS_RE = re.compile(
    r"\b(analy[sz]e|analysis|investigate|insights?|trends?|patterns?|anomal\w+|"
    r"recommend\w*|interpret|explain|why|business performance)\b",
    re.IGNORECASE,
)
CHAT_ONLY_RE = re.compile(
    r"^\s*(hi|hello|hey|yo|thanks|thank you|thx|ok|okay|cool|great|nice|bye|goodbye|"
    r"good\s+(?:morning|afternoon|evening)|who are you|what can you do|help)\b[\s!.?,]*$",
    re.IGNORECASE,
)
META_RE = re.compile(
    r"\bwhat\s+did\s+(?:i|we)\s+(?:just\s+)?(?:ask|say|talk)|"
    r"\bwhat\s+do\s+you\s+(?:remember|know)\s+about\s+me|"
    r"\bwhat(?:'s|\s+is)\s+my\s+name|\bwho\s+am\s+i\b|"
    r"\bsummari[sz]e\s+(?:our|this)\s+(?:chat|conversation)",
    re.IGNORECASE,
)
DEIXIS_RE = re.compile(
    r"\b(that|this|these|those|it|them|above|previous|same\s+(?:data|results?|numbers|table))\b",
    re.IGNORECASE,
)
NEW_DATA_RE = re.compile(
    r"\b(list|find|fetch|top|count|total|sum|average|avg|how\s+many|how\s+much|per|by|each|"
    r"between|compare|breakdown|last\s+(?:month|year|week|quarter)|in\s+(?:19|20)\d\d)\b",
    re.IGNORECASE,
)

SCHEMA_RE = re.compile(
    r"^\s*(?:please\s+)?(?:show|list|display|describe|give|tell|what|which|get)\b.*"
    r"\b(?:tables?|schema|columns?|database\s+structure)\b",
    re.IGNORECASE,
)
SCHEMA_EXCLUDE_RE = re.compile(
    r"\b(revenue|sales|total|top|average|avg|sum|per|by|order|customer|product|payment)s?\b.*"
    r"\b(table|column)s?\b.*\b(of|for|from)\b|\bhow\s+many\s+rows\b",
    re.IGNORECASE,
)

_REMEMBER_RE = re.compile(
    r"^\s*(?:please\s+)?(?:remember|note|keep\s+in\s+mind|don'?t\s+forget)\s*"
    r"(?:that\s+|:\s*)?(.+)$",
    re.IGNORECASE | re.DOTALL,
)
_STATEMENT_RE = re.compile(
    r"^\s*(?:my\s+(?:name|role|team|company|department|currency|fiscal\s+year|timezone)\s+is\b|"
    r"i\s+(?:prefer|like|usually|always|work\s+(?:in|for|at|on))\b|"
    r"i(?:\s+am|'m)\s+(?:a|an|the)\b|"
    r"(?:always|by\s+default|from\s+now\s+on)\b)",
    re.IGNORECASE,
)


def extract_memory(text: str) -> str | None:
    """Return a fact to store when the message is a 'remember ...' command or a
    clear statement about the user; otherwise None."""
    text = (text or "").strip()
    if not text or text.endswith("?"):
        return None
    match = _REMEMBER_RE.match(text)
    fact = match.group(1) if match else (text if _STATEMENT_RE.match(text) else None)
    if not fact:
        return None
    fact = " ".join(fact.split()).rstrip(".!")
    return fact[:300] or None


_PREFER_CHARTS_RE = re.compile(
    r"\b(?:prefer|like|want|always|every)\b.*\bcharts?\b|\bcharts?\b.*\b(?:every|each|all|always)\b",
    re.I,
)
_NO_CHARTS_RE = re.compile(r"\b(?:no|not|never|don'?t|without|stop)\b[^.\n]*\bcharts?\b", re.I)


def prefers_charts(notes: str) -> bool:
    """True when the user's saved notes say they want a chart with every answer."""
    for line in (notes or "").splitlines():
        if _PREFER_CHARTS_RE.search(line) and not _NO_CHARTS_RE.search(line):
            return True
    return False


def classify(question: str, has_previous_data: bool) -> dict:
    """Return routing flags for one user message."""
    question = (question or "").strip()
    memory = extract_memory(question)
    flags = {
        "memory": memory,
        "chat_only": bool(memory) or bool(CHAT_ONLY_RE.match(question)) or bool(META_RE.search(question)),
        "needs_chart": bool(CHART_RE.search(question)),
        "needs_analysis": bool(ANALYSIS_RE.search(question)),
        "reuse_data": False,
        "schema": False,
    }
    flags["schema"] = (not flags["chat_only"] and bool(SCHEMA_RE.search(question))
                       and not SCHEMA_EXCLUDE_RE.search(question) and not flags["needs_chart"])
    if (not flags["chat_only"] and has_previous_data
            and (flags["needs_chart"] or flags["needs_analysis"])
            and DEIXIS_RE.search(question) and not NEW_DATA_RE.search(question)
            and len(question.split()) <= 14):
        flags["reuse_data"] = True
    return flags
