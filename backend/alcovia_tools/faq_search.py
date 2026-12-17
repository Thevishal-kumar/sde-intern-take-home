"""Deterministic, audience-aware FAQ search."""

from __future__ import annotations

import re
from typing import Any

STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "be",
        "can",
        "do",
        "does",
        "for",
        "get",
        "how",
        "i",
        "in",
        "is",
        "it",
        "my",
        "of",
        "on",
        "or",
        "the",
        "there",
        "to",
        "what",
        "when",
        "where",
        "who",
        "with",
    }
)

SYNONYMS: dict[str, set[str]] = {
    "cancel": {"reschedule", "miss"},
    "college": {"university"},
    "cost": {"payment", "fee", "refund", "discount"},
    "duration": {"long", "minute"},
    "fee": {"payment", "refund", "discount"},
    "holiday": {"break", "winter"},
    "length": {"long", "minute"},
    "pay": {"payment", "upi", "instalment"},
    "replace": {"change"},
    "suspend": {"pause"},
    "switch": {"change"},
    "timing": {"hour", "when"},
    "vacation": {"break", "winter"},
}


def _stem(token: str) -> str:
    """Lightweight suffix normalization for English FAQ terms."""
    if len(token) <= 3:
        return token
    for suffix in ("ings", "ing", "ied", "ies", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            if suffix == "ies":
                return token[:-3] + "y"
            if suffix == "ied":
                return token[:-3] + "y"
            return token[: -len(suffix)]
    return token


def _tokenize(text: str) -> list[str]:
    raw_tokens = re.findall(r"[a-z0-9]+", text.lower())
    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in STOP_WORDS:
            continue
        stemmed = _stem(tok)
        if stemmed not in STOP_WORDS:
            tokens.append(stemmed)
    return tokens


def search_faqs(faqs: list[dict[str, Any]], query: str, role: str) -> list[dict[str, Any]]:
    """Search FAQs visible to `role`, returning relevant entries best-first.

    Entries with audience == 'internal' are strictly excluded unless role == 'coach'.
    Returns an empty list when no entry meets the relevance threshold.
    """
    q_clean = " ".join(query.lower().split())
    q_tokens = _tokenize(query)
    if not q_tokens:
        return []

    expanded_tokens: set[str] = set(q_tokens)
    for tok in q_tokens:
        if tok in SYNONYMS:
            expanded_tokens.update(_stem(s) for s in SYNONYMS[tok])

    scored: list[tuple[float, str, dict[str, Any]]] = []
    for faq in faqs:
        audience = faq.get("audience", "all")
        if audience != "all" and role != "coach":
            continue

        question_text = faq["question"]
        answer_text = faq["answer"]
        category_text = faq.get("category", "")

        q_field_tokens = set(_tokenize(question_text))
        a_field_tokens = set(_tokenize(answer_text))
        c_field_tokens = set(_tokenize(category_text))

        direct_q_hits = sum(1 for t in q_tokens if t in q_field_tokens)
        direct_a_hits = sum(1 for t in q_tokens if t in a_field_tokens)
        direct_c_hits = sum(1 for t in q_tokens if t in c_field_tokens)

        syn_hits = sum(
            1
            for t in expanded_tokens - set(q_tokens)
            if t in q_field_tokens or t in a_field_tokens
        )

        # Require at least one meaningful overlap (direct or synonym).
        if direct_q_hits == 0 and direct_a_hits == 0 and direct_c_hits == 0 and syn_hits == 0:
            continue

        score = (
            direct_q_hits * 3.0
            + direct_a_hits * 1.5
            + direct_c_hits * 1.0
            + syn_hits * 0.8
        )

        # Coverage bonus rewards matching a larger fraction of query terms.
        matched_query_terms = sum(
            1
            for t in q_tokens
            if t in q_field_tokens or t in a_field_tokens or t in c_field_tokens
        )
        coverage = matched_query_terms / len(q_tokens)
        score += coverage * 2.0

        # Exact substring / normalized question match bonus.
        q_norm = " ".join(re.findall(r"[a-z0-9]+", question_text.lower()))
        query_norm = " ".join(re.findall(r"[a-z0-9]+", q_clean))
        if query_norm and query_norm in q_norm:
            score += 5.0
        elif query_norm and query_norm in " ".join(re.findall(r"[a-z0-9]+", answer_text.lower())):
            score += 2.5

        if score < 2.5:
            continue

        scored.append((score, faq["updated_at"], faq))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

    return [
        {
            "faq_id": item[2]["faq_id"],
            "question": item[2]["question"],
            "answer": item[2]["answer"],
            "updated_at": item[2]["updated_at"],
        }
        for item in scored
    ]
