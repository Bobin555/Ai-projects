"""Keyword search with aliases and exact identifiers."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Collection

from goldthread.aliases import AliasTable, normalise_term
from goldthread.core import Passage
from goldthread.store import Store

STOPWORDS = frozenset("""
a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having
he her here hers him his how i if in into is it its itself just me more most my no nor not now of off on
once only or other our ours out over own same she should so some such than that the their them then there
these they this those through to too under until up very was we were what when where which while who whom
why will with would you your yours shall must may might said say says tell show give list find
""".split())

_IDENTIFIER_RES = (re.compile(r"\d+(?:\.\d+)+(?:\([a-z0-9]+\))*"), re.compile(r"\bML\d{5}[A-Z]\d{3}\b"))
SCOPE_SHARE = 0.5  # at least this share of results comes from documents a question names, when they match
OWN_MAX = 2  # passages whose heading ends with an identifier the question cites lead the results
_NUMBERED = re.compile(r"\d(?:\([a-z0-9]+\))*\s*$", re.IGNORECASE)  # "PDC 10", "RG 1.232", "10 CFR 50.34(a)"
_TOKEN = re.compile(r"[A-Za-z0-9]+")
_WORD = re.compile(r"[A-Za-z]{3,}")


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float


def find_identifiers(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for pattern in _IDENTIFIER_RES:
        found.extend((m.start(), m.group(0)) for m in pattern.finditer(text))
    return [s for _, s in sorted(found)]


def _phrase(text: str) -> str:
    return '"' + " ".join(t.lower() for t in _TOKEN.findall(text)) + '"'


def _bounded(term: str) -> re.Pattern[str]:
    """The normalised term as a whole token run: "pdc 1" does not match inside "pdc 10", nor "se" inside "release"."""
    return re.compile(r"(?<![a-z0-9])" + re.escape(normalise_term(term)) + r"(?![a-z0-9])")


def _filters(question: str, aliases: AliasTable) -> list[str]:
    """Terms a passage must contain: exact identifiers, and alias groups whose name ends in a number (PDC 10,
    RG 1.232). Acronym groups (SE, PDC) and titles (even "Xe-100 … Topical Report") widen the search but never
    filter: an acronym filter let "PDC 16" through for "PDC 10", and a document rarely repeats its own title."""
    terms = find_identifiers(question)
    for canon in aliases.find(question):
        if _NUMBERED.search(canon.strip()):
            terms.extend(aliases.variants(canon))
    return terms


def named_documents(question: str, aliases: AliasTable, doc_ids: Collection[str]) -> set[str]:
    """Documents the question names: by doc id, or through an alias group that lists the doc id as a variant. A group
    whose name contains a naming group's name ("Safety Evaluation of the <report>") names its documents too: a
    question about a report is also about the evaluation of it."""
    norm = normalise_term(question)
    named = {d for d in doc_ids if _bounded(d).search(norm)}
    by_norm = {normalise_term(d): d for d in doc_ids}

    def docs_of(canon: str) -> set[str]:
        return {by_norm[normalise_term(v)] for v in [canon, *aliases.variants(canon)] if normalise_term(v) in by_norm}

    for canon in aliases.find(question):
        if docs := docs_of(canon):
            named |= docs
            inner = _bounded(canon)
            for other in aliases.canonicals():
                if other != canon and inner.search(normalise_term(other)):
                    named |= docs_of(other)
    return named


def build_match_expr(question: str, aliases: AliasTable) -> str:
    terms: list[str] = [_phrase(i) for i in find_identifiers(question)]
    strip = list(find_identifiers(question))
    for canon in aliases.find(question):
        for variant in aliases.variants(canon):
            terms.append(_phrase(variant))
            strip.append(variant)
    remaining = normalise_term(question)
    for term in sorted(strip, key=len, reverse=True):  # longest first: "mhtgr dc criterion 10" before "criterion 10"
        remaining = _bounded(term).sub(" ", remaining)
    terms.extend(f'"{w}"' for w in _WORD.findall(remaining) if w not in STOPWORDS)
    terms = [t for t in dict.fromkeys(terms) if t != '""']
    return " OR ".join(terms)


def _own_passages(store: Store, filters: list[str], include_superseded: bool) -> list[Hit]:
    """A cited identifier's own text: passages whose heading ends with it, such as the paragraph headed
    "10 CFR 50.34(a)(4)" or the row "… > MHTGR-DC 16". Short passages that only cite it outscore them on keywords."""
    own: dict[str, Hit] = {}
    for term in dict.fromkeys(filters):
        phrase = _phrase(term)
        if phrase == '""':
            continue
        ends = re.compile(r"(?<![a-z0-9])" + re.escape(normalise_term(term)) + r"$")
        for passage, score in store.fts_search(f"heading : {phrase}", include_superseded, 200):
            if passage.kind not in ("heading", "no_text") and ends.search(normalise_term(passage.heading)):
                own.setdefault(passage.address, Hit(passage, score))
    return sorted(own.values(), key=lambda h: h.score)[:OWN_MAX]


def _contains(haystack: str, needle: str) -> bool:
    return _bounded(needle).search(normalise_term(haystack)) is not None


def search(store: Store, aliases: AliasTable, question: str, k: int = 10,
           include_superseded: bool = False) -> list[Hit]:
    """Up to k passages, best first. Filters (identifiers, numbered aliases) apply inside the query; documents the
    question names are searched on keywords alone and keep at least SCOPE_SHARE of the results when they match; a
    cited identifier's own passages come first."""
    expr = build_match_expr(question, aliases)
    if not expr:
        return []
    filters = _filters(question, aliases)
    scope = named_documents(question, aliases, {d.doc_id for d in store.documents()})
    filter_expr = " OR ".join(p for p in dict.fromkeys(_phrase(f) for f in filters) if p != '""')
    if filters:  # a named document widens a filtered search; it never narrows an unfiltered one
        general = store.fts_search(expr, include_superseded, k * 5, scope_docs=scope, filter_expr=filter_expr)
    else:
        general = store.fts_search(expr, include_superseded, k * 5)
    scoped = store.fts_search(expr, include_superseded, k * 5, scope_docs=scope) if scope else []

    def usable(p: Passage) -> bool:
        if p.kind in ("no_text", "heading"):
            return False
        if not filters or p.doc_id in scope:
            return True
        return any(_contains(p.heading + "\n" + p.text, f) for f in filters)

    seen: set[str] = set()
    candidates: list[Hit] = []
    for passage, score in sorted(general + scoped, key=lambda pair: pair[1]):
        if passage.address not in seen and usable(passage):
            seen.add(passage.address)
            candidates.append(Hit(passage, score))
    hits = candidates[:k]
    in_scope = [h for h in candidates if h.passage.doc_id in scope]
    have = [h for h in hits if h.passage.doc_id in scope]
    need = min(math.ceil(k * SCOPE_SHARE), len(in_scope))
    if len(have) < need:  # citing passages outscore the named document's own text on keywords
        extra = [h for h in in_scope if h not in have][: need - len(have)]
        others = [h for h in hits if h.passage.doc_id not in scope]
        hits = sorted(have + others[: len(others) - len(extra)] + extra, key=lambda h: h.score)
    own = _own_passages(store, filters, include_superseded)
    first = {h.passage.address for h in own}
    return (own + [h for h in hits if h.passage.address not in first])[:k]
