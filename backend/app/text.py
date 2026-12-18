"""Tiny text utilities shared by retrieval, clustering and evals.

Deliberately dependency-free (no NLTK): a crude suffix stemmer is enough for
a demo-sized KB and keeps the Docker image small.
"""
from __future__ import annotations

import re
from typing import List

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

# Words that appear in almost every Trust & Safety question. They carry no
# signal about *which* SOP applies, so they are ignored when we measure how
# much of a question the retrieved article actually covers.
GENERIC_TERMS = {
    "seller", "buyer", "customer", "account", "listing", "product", "item", "case",
    "sop", "policy", "action", "warn", "suspend", "ban", "violation", "apply",
    "applies", "cover", "covers", "handle", "look", "looks", "like", "should",
    "do", "does", "need", "guidance", "process", "step", "say", "says", "take",
    "marketplace", "enforce", "scope", "investigator", "team", "question", "help",
    "order", "time", "new", "use", "using", "make", "seem", "thing", "got",
    "what", "which", "who", "how", "when", "one", "two", "first", "lot", "multi",
}

STOP = set(ENGLISH_STOP_WORDS) | {"s", "t", "don", "doesn", "isn", "ve", "ll", "re"}


def stem(word: str) -> str:
    """Very small suffix stripper: reviews->review, abusive->abus, suspended->suspend."""
    w = word
    for suf in ("ations", "ation", "ings", "ing", "ively", "ive", "edly", "ed", "ies", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            if suf == "ies":
                w = w[:-3] + "y"
            elif suf == "es" and not w.endswith(("ses", "xes", "ches", "shes")):
                w = w[:-1]
            else:
                w = w[: -len(suf)]
            break
    # price/prices/pricing -> pric ; generate/generated -> generat
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def words(text: str) -> List[str]:
    return _WORD.findall(text.lower())


def content_tokens(text: str) -> List[str]:
    """Stemmed tokens with stop words removed (hyphenated words are split too)."""
    out: List[str] = []
    for w in words(text):
        parts = [w] if "-" not in w else w.split("-")
        for p in parts:
            if p and p not in STOP and not p.isdigit():
                out.append(stem(p))
    return out


def analyzer(text: str) -> List[str]:
    """Analyzer for scikit-learn's TfidfVectorizer: stemmed unigrams + bigrams."""
    toks = content_tokens(text)
    return toks + [f"{a} {b}" for a, b in zip(toks, toks[1:])]


# A PII placeholder plus the word that introduced it ("email is [REDACTED_EMAIL]").
_REDACTED = re.compile(
    r"\b(?:(?:e-?mail|phone|card|ssn|number|cc)(?:\s+(?:is|number|no\.?))?:?\s*)?\[REDACTED_[A-Z]+\]",
    re.I,
)
_GENERIC_STEMS = {stem(g) for g in GENERIC_TERMS}

# Light synonym folding so paraphrases of the same gap land in one cluster.
SYNONYMS = {
    "photo": "imag", "picture": "imag", "image": "imag",
    "collud": "collus", "colluding": "collus", "collusion": "collus",
    "sponsorship": "sponsor", "undisclos": "disclos",
}


def specific_tokens(text: str) -> List[str]:
    """Content tokens minus generic T&S vocabulary and PII placeholders (used for coverage)."""
    text = _REDACTED.sub(" ", text)
    return [t for t in content_tokens(text) if t not in _GENERIC_STEMS]


def cluster_tokens(text: str) -> List[str]:
    """Analyzer for gap clustering: specific unigrams with synonym folding."""
    return [SYNONYMS.get(t, t) for t in specific_tokens(text)]
