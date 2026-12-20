"""Extractive, citation-bound answer composition.

The default composer performs no synthesis: every factual line is a
verbatim excerpt of one evidence item followed by its ``[E#]`` citation.
When the retrieved evidence does not ground the question it says so
explicitly instead of answering from model memory.  Grounding is checked
generically (see :func:`insufficient_evidence_reason`): a score threshold
alone is not enough, because out-of-scope, live-state, and future-forecast
questions retrieve high-scoring but non-answering evidence on shared
generic terms (``flood``, ``warning``, ``level``).  An LLM may be plugged
in only through the :class:`AnswerGenerator` protocol -- no API, vendor,
or key is assumed -- and its output must still pass citation validation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol, Sequence, runtime_checkable

from .embeddings import tokenize
from .evidence import Evidence

INSUFFICIENT_EVIDENCE_TEXT = (
    "Insufficient evidence to answer this question from the retrieved sources."
)

_CITATION_RE = re.compile(r"\[(E\d+)\]")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")
_IDENTIFIER_RE = re.compile(r"\b(?=[A-Za-z0-9]*\d)[A-Za-z0-9]+\b")

# Generic English question scaffolding: words that frame a question rather
# than name the fact being asked for.  Excluded from the coverage check so
# paraphrased framing verbs do not count against grounding.
_STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be
    because been before being below between both but by can could did do
    does doing down during each few for from further had has have having
    how if in into is it its itself may might more most must no nor not
    of off on once only or other ought our out over own per same shall
    should so some such than that the their them then there these they
    this those through to too under until up upon very via was we were
    what when where which while who whom whose why will with would you
    your
    compare describe explain give list many much name named say says
    tell trace
    """.split()
)

_MONTHS_WEEKDAYS = frozenset(
    """
    january february march april may june july august september october
    november december monday tuesday wednesday thursday friday saturday
    sunday
    """.split()
)

_RELATIVE_FUTURE_RE = re.compile(
    r"\b(?:next|coming|following)\s+"
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"week|weekend|month|year)\b"
    r"|\btomorrow\b"
    r"|\bin\s+\d+\s+(?:days?|weeks?|months?)\b",
    re.IGNORECASE,
)
_FORECAST_RE = re.compile(
    r"\b(?:forecast|forecasts|predict\w*|projection|projected)\b",
    re.IGNORECASE,
)
_FORECAST_EVIDENCE_TOKENS = frozenset(
    {"forecast", "forecasts", "predicted", "prediction", "predictions",
     "projected", "projection"}
)
# Present-state intent: a relative-now expression, or a live/current/latest
# modifier next to a state noun (level, warning status, reading, ...).
_NOW_RE = re.compile(
    r"\b(?:today|now|right\s+now|at\s+present|in\s+force)\b", re.IGNORECASE
)
_LIVE_STATE_RE = re.compile(
    r"\b(?:current|currently|latest|live|real[-\s]time)\b"
    r"(?:\s+\w+){0,3}?\s+"
    r"(?:level|levels|reading|readings|flow|status|warning|warnings|"
    r"alert|alerts|value|height)\b",
    re.IGNORECASE,
)
_DEFINITION_RE = re.compile(
    r"\b(?:mean|means|meaning|definition|defined|code|codes)\b",
    re.IGNORECASE,
)
# Asked-attribute patterns.  A question can name a well-documented entity
# yet ask for an attribute of it that no retrieved evidence mentions (a
# count of people evacuated during a documented storm, a contact address
# for a documented station).  Overall content coverage cannot catch that:
# the entity terms ground and swamp the one missing attribute term.  So
# the attribute phrase itself -- the counted entity and its qualifying
# predicate in a "how many/much ..." clause, or the noun phrase in
# "what is the <attribute> of/for/at ..." -- must be grounded term by
# term.  Framing verbs that merely point at a source ("how many areas
# does the plan identify") are not attributes and are excluded.
_QUANTITY_RE = re.compile(r"\bhow\s+(?:many|much)\b", re.IGNORECASE)
_CLAUSE_BOUNDARY_RE = re.compile(
    r",?\s+and\s+(?:what|which|how|when|where|who)\b|;|\?",
    re.IGNORECASE,
)
_ATTRIBUTE_OF_RE = re.compile(
    r"\bwhat\s+(?:is|are|was|were)\s+the\s+(.+?)\s+"
    r"(?:of|for|at|in|on)\b",
    re.IGNORECASE,
)
_FRAMING_VERB_STEMS = frozenset(
    {"identify", "identifi", "list", "name", "nam", "say", "state",
     "describe", "explain", "give", "tell", "call"}
)


@dataclass(frozen=True)
class Citation:
    label: str  # "E1", "E2", ... in answer order
    evidence_id: str
    source_kind: str
    title: str | None = None
    source: str | None = None
    date: str | None = None
    url: str | None = None


@dataclass(frozen=True)
class Answer:
    question: str
    text: str
    citations: tuple[Citation, ...]
    evidence: tuple[Evidence, ...]  # evidence actually cited, in label order
    sufficient: bool
    refusal_reason: str | None = None

    @property
    def cited_evidence_ids(self) -> tuple[str, ...]:
        return tuple(citation.evidence_id for citation in self.citations)


@runtime_checkable
class AnswerGenerator(Protocol):
    """Optional LLM interface. Implementations must cite as [E1], [E2], ...

    numbering the supplied evidence in order, and must return
    ``INSUFFICIENT_EVIDENCE_TEXT`` (or equivalent refusal) when the
    evidence does not support an answer.  No implementation is provided
    or assumed by this package.
    """

    def generate(self, question: str, evidence: Sequence[Evidence]) -> str:
        ...


@lru_cache(maxsize=8192)
def _stem(token: str) -> str:
    """Light suffix stripping so plural/verb forms match (areas~area)."""

    if len(token) > 4 and token.endswith("ies"):
        token = token[:-3] + "y"
    elif len(token) > 5 and token.endswith("ing"):
        token = token[:-3]
    elif len(token) > 4 and token.endswith("ed"):
        token = token[:-2]
    elif len(token) > 3 and token.endswith("es"):
        token = token[:-2]
    elif len(token) > 3 and token.endswith("s"):
        token = token[:-1]
    return token


def _evidence_tokens(evidence: Sequence[Evidence]) -> set[str]:
    tokens: set[str] = set()
    for item in evidence:
        text = " ".join(
            part for part in (item.text, item.title, item.source) if part
        )
        tokens.update(tokenize(text))
        if item.date is not None:
            tokens.update(tokenize(item.date.isoformat()))
    return tokens


def _named_phrases(question: str) -> list[list[str]]:
    """Capitalized name phrases in the question (acronyms excluded).

    Sentence-initial words, month/weekday names, and all-caps acronyms
    (organisation abbreviations are often spelled out in evidence) are
    not treated as named entities that must be grounded verbatim.
    """

    words = [(m.group(), m.start(), m.end())
             for m in _WORD_RE.finditer(question)]
    phrases: list[list[str]] = []
    current: list[str] = []
    for index, (word, start, _end) in enumerate(words):
        # A comma/semicolon between capitalized words separates two
        # names ("Saxons Lode, Mythe Bridge"), it does not join them.
        if current and any(
            char in ",;:" for char in question[words[index - 1][2]:start]
        ):
            phrases.append(current)
            current = []
        is_name = (
            index > 0
            and word[0].isupper()
            and not word.isupper()
            and word.lower() not in _MONTHS_WEEKDAYS
        )
        if is_name:
            current.append(word.lower())
        elif current:
            phrases.append(current)
            current = []
    if current:
        phrases.append(current)
    return phrases


def _term_grounded(term_stem: str, stemmed: set[str]) -> bool:
    """Exact stem match, or a long shared prefix (evacuated/evacuation).

    The prefix rule only fires for terms of 7+ characters sharing their
    first 7 characters, so short look-alikes never ground each other.
    """

    if term_stem in stemmed:
        return True
    if len(term_stem) < 7:
        return False
    prefix = term_stem[:7]
    return any(len(other) >= 7 and other[:7] == prefix for other in stemmed)


def _asked_attribute_terms(question: str) -> list[str]:
    """Content terms naming the attribute the question asks for.

    Two generic shapes (see the pattern definitions above): the clause
    after "how many/much" up to the next coordinated question clause,
    and the noun phrase in "what is the <attribute> of/for/at ...".
    Named-entity words are excluded -- they are grounded separately and
    must not mask a missing attribute.  Returns stemmed terms.
    """

    named = {word for phrase in _named_phrases(question) for word in phrase}
    phrases: list[str] = []
    quantity = _QUANTITY_RE.search(question)
    if quantity:
        clause = question[quantity.end():]
        boundary = _CLAUSE_BOUNDARY_RE.search(clause)
        if boundary:
            clause = clause[:boundary.start()]
        phrases.append(clause)
    attribute = _ATTRIBUTE_OF_RE.search(question)
    if attribute:
        # Only the first conjunct is the head attribute ("what was the
        # overall flood risk and Severn expectation in ..." asks about
        # the risk; the coordinated paraphrase is left to the coverage
        # check rather than refused on a synonym).
        phrases.append(re.split(r"\s+and\s+", attribute.group(1),
                                flags=re.IGNORECASE)[0])
    terms: list[str] = []
    for phrase in phrases:
        for token in tokenize(phrase):
            if (
                token in _STOPWORDS
                or token in named
                or token in _MONTHS_WEEKDAYS
                or token.isdigit()
            ):
                continue
            stem = _stem(token)
            if stem in _FRAMING_VERB_STEMS or stem in terms:
                continue
            terms.append(stem)
    return terms


def insufficient_evidence_reason(
    question: str,
    evidence: Sequence[Evidence],
    *,
    min_coverage: float = 0.50,
) -> str | None:
    """Why ``evidence`` cannot answer ``question``, or None if it can.

    Generic grounding checks, in order:

    1. **Future intent** -- a relative-future expression (``next
       Tuesday``, ``tomorrow``, ``in 3 days``) or a forecast/prediction
       request needs evidence that itself mentions that time or a
       forecast; archived/historical evidence cannot answer it.
    2. **Live intent** -- a present-state question (``today``, ``in
       force``, ``current ... level``) needs timestamped observation
       evidence; undated documents and typical ranges cannot answer it.
    3. **Named-entity grounding** -- each capitalized name phrase in the
       question must be at least half present in the evidence, so a
       question about a place/station/report the corpus does not cover
       is refused even when generic terms retrieve well.
    4. **Identifier grounding** -- every number/code in the question
       (station id, area code, year, date) must appear in the evidence.
    5. **Asked-attribute grounding** -- the attribute the question asks
       for (the counted entity and its predicate in a "how many/much"
       clause, or the noun phrase in "what is the <attribute> of/for/
       at ...") must appear term by term in the evidence, so an
       unsupported attribute of a well-documented entity is refused
       even when the entity terms ground and overall coverage is high.
    6. **Content coverage** -- at least ``min_coverage`` of the
       question's content tokens must appear in the evidence; below
       that the retrieved set is about something else.

    This is a lexical gate, not semantic entailment: an attribute
    phrased with a synonym the evidence does not use can be refused
    (a long-shared-prefix rule covers morphological variants such as
    evacuated/evacuation), and an attribute mentioned only in passing
    can pass.  Those limitations are reported in the benchmark results
    rather than hidden.
    """

    if not evidence:
        return "no evidence retrieved"
    tokens = _evidence_tokens(evidence)
    stemmed = {_stem(token) for token in tokens}
    evidence_text = " ".join(item.text.lower() for item in evidence)

    for match in _RELATIVE_FUTURE_RE.finditer(question):
        phrase = " ".join(match.group().lower().split())
        if phrase not in evidence_text:
            return (
                f"question asks about a future time ({phrase!r}) that "
                "no retrieved evidence covers"
            )
    if _FORECAST_RE.search(question) and not (
        tokens & _FORECAST_EVIDENCE_TOKENS
        or any(token.startswith("predict") for token in tokens)
    ):
        return "question asks for a forecast/prediction no evidence provides"

    live_intent = bool(_NOW_RE.search(question)) or (
        bool(_LIVE_STATE_RE.search(question))
        and not _DEFINITION_RE.search(question)
    )
    if live_intent and not any(item.timestamp is not None for item in evidence):
        return (
            "question asks for a current/live state but no retrieved "
            "evidence is a timestamped observation"
        )

    for phrase in _named_phrases(question):
        grounded = sum(1 for word in phrase if _stem(word) in stemmed)
        if grounded * 2 < len(phrase):
            return (
                "named entity "
                + repr(" ".join(phrase))
                + " is not grounded in the retrieved evidence"
            )

    for identifier in _IDENTIFIER_RE.findall(question):
        if identifier.lower() not in tokens:
            return (
                f"identifier {identifier!r} in the question does not "
                "appear in the retrieved evidence"
            )

    for term in _asked_attribute_terms(question):
        if not _term_grounded(term, stemmed):
            return (
                f"asked attribute term {term!r} does not appear in "
                "the retrieved evidence"
            )

    content = {
        _stem(token)
        for token in tokenize(question)
        if token not in _STOPWORDS and not token.isdigit()
    }
    if content:
        coverage = len(content & stemmed) / len(content)
        if coverage < min_coverage:
            return (
                f"only {coverage:.0%} of the question's content terms "
                "appear in the retrieved evidence"
            )
    return None


def _excerpt(text: str, max_chars: int) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_chars:
        return collapsed
    cut = collapsed[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:")
    return cut + "…"


class ExtractiveAnswerComposer:
    """Verbatim-excerpt answers with [E#] citations; no uncited synthesis.

    Refuses (``sufficient=False``, no citations) when no evidence meets
    ``min_score`` or when :func:`insufficient_evidence_reason` finds the
    selected evidence does not ground the question.  Set
    ``require_grounding=False`` only to reproduce the old score-only
    behaviour for comparison.
    """

    def __init__(
        self,
        *,
        min_score: float = 0.0,
        max_evidence: int = 5,
        max_chars_per_evidence: int = 400,
        require_grounding: bool = True,
        min_coverage: float = 0.50,
    ) -> None:
        if max_evidence <= 0:
            raise ValueError("max_evidence must be positive")
        if max_chars_per_evidence <= 0:
            raise ValueError("max_chars_per_evidence must be positive")
        if not 0.0 <= min_coverage <= 1.0:
            raise ValueError("min_coverage must be within [0, 1]")
        self.min_score = min_score
        self.max_evidence = max_evidence
        self.max_chars_per_evidence = max_chars_per_evidence
        self.require_grounding = require_grounding
        self.min_coverage = min_coverage

    def compose(self, question: str, evidence: Sequence[Evidence]) -> Answer:
        if not question.strip():
            raise ValueError("question must be non-empty")
        # Deduplicate by id (first/highest-ranked copy wins), then threshold.
        seen: set[str] = set()
        selected: list[Evidence] = []
        for item in evidence:
            if item.evidence_id in seen:
                continue
            seen.add(item.evidence_id)
            if item.score >= self.min_score:
                selected.append(item)
            if len(selected) >= self.max_evidence:
                break
        reason: str | None = None
        if not selected:
            reason = "no evidence met the score threshold"
        elif self.require_grounding:
            reason = insufficient_evidence_reason(
                question, selected, min_coverage=self.min_coverage
            )
        if reason is not None:
            return Answer(
                question=question,
                text=f"{INSUFFICIENT_EVIDENCE_TEXT} Reason: {reason}.",
                citations=(),
                evidence=(),
                sufficient=False,
                refusal_reason=reason,
            )
        lines = ["Based on the retrieved evidence:"]
        citations: list[Citation] = []
        for index, item in enumerate(selected, start=1):
            label = f"E{index}"
            lines.append(f"- {_excerpt(item.text, self.max_chars_per_evidence)} [{label}]")
            citations.append(
                Citation(
                    label=label,
                    evidence_id=item.evidence_id,
                    source_kind=item.source_kind.value,
                    title=item.title,
                    source=item.source,
                    date=item.date.isoformat() if item.date is not None else None,
                    url=item.url,
                )
            )
        return Answer(
            question=question,
            text="\n".join(lines),
            citations=tuple(citations),
            evidence=tuple(selected),
            sufficient=True,
        )


def validate_citations(text: str, evidence: Sequence[Evidence]) -> list[str]:
    """Return citation problems in generated text ([] means valid).

    Every ``[E#]`` must reference supplied evidence (1-based, in order),
    and a non-refusal answer must cite at least one item.  This checks
    citation *form*, not factual support -- that remains human/benchmark
    judgement.
    """

    problems: list[str] = []
    labels = _CITATION_RE.findall(text)
    for label in labels:
        index = int(label[1:])
        if index < 1 or index > len(evidence):
            problems.append(f"citation [{label}] has no corresponding evidence")
    if not labels and INSUFFICIENT_EVIDENCE_TEXT not in text:
        problems.append("answer contains no citations")
    return problems
