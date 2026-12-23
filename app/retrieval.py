"""Keyword ranking of shared-context records.

Matching is by word, not by meaning: related words match only through shared stems or the
synonym groups below. It needs no API key and never sends team records anywhere.
"""

from __future__ import annotations

import math
import re

WORD_RE = re.compile(r"[a-z0-9]+")
# "sign in", "log-in" and "logging in" would otherwise lose "in" and match nothing.
LOGIN_RE = re.compile(r"\b(?:sign|signed|signing|log|logged|logging)[ -]?in\b")

# Words that say nothing about the subject of a question.
STOPWORDS = frozenset(
    """a about after again all already also am an and any anybody anyone anything are as at be because been before
    being between both but by can could current currently did do does doing don done down during each else every
    everyone few for from further get give go going good got had has have having he help her here hers him his how i
    if in into is it its itself just know let like ll look may me might more most must my need no nor not now of off
    ok on once only or other our out over own please re s same she should show so some somebody someone something
    still such t take tell than thank thanks that the their them then there these they thing think this those
    through to too under until up us ve very want was we were what when where which while who whom whose why will
    with would yes yet you your""".split()
)
# Words common to most work. They can break a tie but do not make a record relevant by themselves.
GENERIC_WORDS = (
    "build built complete create finish implement make new project ready set start team update use user work write"
).split()
SYNONYM_GROUPS = (
    "authentication auth login signin oauth",
    "database db postgres postgresql mongo mongodb",
    "postgres postgresql",
    "mongo mongodb",
    "dashboard ui",
    "documentation docs",
    "complete finish",
    "decision decide choose chosen",
)
# How much each kind of match counts, relative to the same word appearing in the record.
SYNONYM_WEIGHT = 0.6
GENERIC_WEIGHT = 0.3
TITLE_WEIGHT = 2.0
REUSABLE_ARTIFACT_WEIGHT = 1.2
REUSABLE_ARTIFACTS = frozenset({"handoff", "documentation", "conflict"})
# A record must match two subject words, or this share of them, to be relevant.
MINIMUM_COVERAGE = 0.25
# Records scoring far below the best match are usually incidental.
MINIMUM_RELATIVE_SCORE = 0.35


def stem(word: str) -> str:
    """Reduce common English endings so "calculating" and "calculation" are the same word."""
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for ending in ("ing", "ion", "ed"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            if word[-1] == word[-2] and word[-1] not in "ls":
                word = word[:-1]
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


GENERIC_STEMS = frozenset(stem(word) for word in GENERIC_WORDS)
SYNONYMS: dict[str, set[str]] = {}
for _group in SYNONYM_GROUPS:
    _stems = {stem(word) for word in _group.split()}
    for _stem in _stems:
        SYNONYMS.setdefault(_stem, set()).update(_stems - {_stem})


def terms(text: str) -> set[str]:
    words = WORD_RE.findall(LOGIN_RE.sub("login", text.lower()))
    return {stem(word) for word in words if word not in STOPWORDS}


def rank_records(query: str, records: list[dict], limit: int) -> list[dict]:
    """Return the records relevant to ``query``, best first."""
    requested = terms(query)
    subject = requested - GENERIC_STEMS
    # "What is complete?" has only generic words, so there they are the subject.
    subject = subject or requested
    if not subject or not records:
        return []

    documents = [(record, terms(record["content"]), terms(record.get("title") or "")) for record in records]

    def rarity(term: str) -> float:
        containing = sum(term in content or term in title for _, content, title in documents)
        return math.log(1 + (len(documents) - containing + 0.5) / (containing + 0.5))

    rarities = {term: rarity(term) for term in requested}
    scored: list[tuple[float, dict]] = []
    for record, content, title in documents:
        score, matched_subjects = 0.0, 0
        for term in requested:
            if term in title or term in content:
                weight = 1.0
            elif SYNONYMS.get(term, set()) & (title | content):
                weight = SYNONYM_WEIGHT
            else:
                continue
            if term in title or SYNONYMS.get(term, set()) & title:
                weight *= TITLE_WEIGHT
            if term in subject:
                matched_subjects += 1
            else:
                weight *= GENERIC_WEIGHT
            score += weight * rarities[term]
        if matched_subjects >= 2 or (matched_subjects and matched_subjects / len(subject) >= MINIMUM_COVERAGE):
            if record.get("artifact_type") in REUSABLE_ARTIFACTS:
                score *= REUSABLE_ARTIFACT_WEIGHT
            scored.append((score, record))
    if not scored:
        return []
    threshold = max(score for score, _ in scored) * MINIMUM_RELATIVE_SCORE
    relevant = [item for item in scored if item[0] >= threshold]
    relevant.sort(key=lambda item: (item[0], item[1]["created_at"]), reverse=True)
    return [record for _, record in relevant[:limit]]
