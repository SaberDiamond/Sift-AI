"""Local feedback analysis. All classifications are reviewable heuristics."""

import hashlib
import json
import re
from typing import Literal, Self

from pydantic import Field, model_validator

from app import customer_sources, documents
from app.schemas import ShortText, StrictModel


class Feedback(StrictModel):
    record_id: ShortText = Field(max_length=100)
    kind: Literal["review", "survey", "ticket", "interview"]
    origin: Literal["direct", "note", "assumption", "simulation"]
    text: ShortText


class Insights(StrictModel):
    capability: Literal["customer_insights"]
    retain_unmatched: bool = Field(default=False, strict=True)
    dataset: ShortText | None = Field(default=None, max_length=100)
    records: list[Feedback] = Field(default_factory=list, max_length=100)
    document_task: str | None = Field(default=None, pattern=r"^t[1-8]$")

    @model_validator(mode="after")
    def check_sources(self) -> Self:
        if bool(self.dataset) != bool(self.records) or not (self.records or self.document_task):
            raise ValueError("Provide a named dataset or an approved document reference")
        if len({r.record_id for r in self.records}) != len(self.records):
            raise ValueError("Use unique record IDs within the dataset")
        return self


class Citation(StrictModel):
    source: str
    reference: str
    kind: str
    origin: Literal["direct", "note", "document", "assumption", "simulation"]
    excerpt: ShortText
    page: int | None = None
    signals: list[str] = Field(default_factory=list)


class Theme(StrictModel):
    topic: str
    record_count: int | None
    signal_record_counts: dict[str, int]
    evidence: list[Citation]
    mixed_signals: bool
    opportunity_hypothesis: str | None


class InsightResult(StrictModel):
    source_filter: Literal["sections-v1"] | None = None
    themes: list[Theme]
    simulated_themes: list[Theme] = Field(default_factory=list)
    excluded: list[Citation]
    records_supplied: int
    passages_supplied: int
    cache_hit: bool = False


# Labels and hypotheses, never assertions about how many people want a feature.
TOPICS = {
    "Export": (r"exports?|exporting|downloads?|csv", "Test a simpler export flow"),
    "Onboarding": (r"onboarding|sign[ -]?up|setup|getting started", "Test guided setup"),
    "Performance": (r"slow|lag\w*|latency|freez\w*|speed|load times?", "Investigate slow interactions"),
    "Notifications": (r"notifications?|alerts?|reminders?", "Test configurable notifications"),
    "Pricing": (r"pric\w*|costs?|expensive|billing|bills?|invoices?", "Check pricing clarity and fit"),
    "Search": (r"search\w*|filters?|find", "Test search and filtering improvements"),
    "Collaboration": (r"shar\w*|permissions?|invites?|collaborat\w*", "Explore sharing controls"),
    "Reliability": (r"crash\w*|bugs?|errors?|outages?|broken", "Investigate reported failures"),
}
SIGNALS = {
    "pain": r"slow|hard|difficult|confusing|expensive|broken|fail\w*|crash\w*|cannot|can't|missing|frustrat\w*|too many",
    "request": r"please|wish|could you|would like|add|request\w*",
    "need": r"need\w*|require\w*|must have|want",
    "positive": r"fast|easy|love|great|helpful|works well|happy",
    "opposition": r"do not want|don't want|do not need|don't need|no need|please don't|unnecessary",
}
HYPOTHETICAL = re.compile(r"\b(simulat\w*|hypothetical|imagined|fictional|synthetic|mock|persona|assum\w*|"
                          r"(?:users?|customers?|they) (?:might|would|could|may))\b", re.I)


def matches(pattern, text):
    return re.search(r"\b(?:" + pattern + r")\b", text, re.I)


def classify(spec: Insights, passages: list[documents.Passage]) -> InsightResult:
    sources = [Citation(source=spec.dataset, reference=r.record_id, kind=r.kind,
                        origin=r.origin, excerpt=r.text) for r in spec.records]
    sources.extend(Citation(source=p.document, reference=p.chunk_id, kind="passage",
                            page=p.page, origin="simulation" if p.simulated else "document", excerpt=p.evidence) for p in passages)
    observed, simulated = {}, {}
    excluded = []
    for source in sources:
        # Preserve qualification signals even when narrowing a mixed table to survey rows.
        hypothetical = HYPOTHETICAL.search(source.excerpt)
        if source.kind == "passage":
            segment = customer_sources.excerpt(source.excerpt)
            if not segment:
                excluded.append(source)
                continue
            source = source.model_copy(update={"excerpt": segment})
        if source.origin in ("simulation", "assumption") or hypothetical:
            if source.origin not in ("assumption", "simulation"):
                source.origin = "assumption" if hypothetical.group().lower().startswith("assum") else "simulation"
            excluded.append(source)  # excluded from observed counts and scoring
            if source.origin == "assumption":
                continue
        grouped = simulated if source.origin == "simulation" else observed
        matched = False
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", source.excerpt):
            if not sentence.strip():
                continue
            # Treat simple negations conservatively. Keep the original excerpt intact.
            classified = re.sub(r"\b(?:not|never|no longer)\s+(?:very\s+)?\w+", "", sentence, flags=re.I)
            signals = {s for s, pattern in SIGNALS.items() if matches(pattern, classified)}
            if matches(SIGNALS["opposition"], sentence):
                signals.add("opposition")
            if "opposition" in signals:
                signals -= {"request", "need"}
            for topic, (pattern, _) in TOPICS.items():
                if matches(pattern, sentence):
                    matched = True
                    grouped.setdefault(topic, []).append(source.model_copy(update={
                        "excerpt": sentence, "signals": sorted(signals) or ["mention"],
                    }))
        if grouped is simulated and not matched:
            simulated.setdefault("Other simulated feedback", []).append(source)
    return InsightResult(source_filter="sections-v1", themes=summarize(observed), simulated_themes=summarize(simulated),
                         excluded=excluded, records_supplied=len(spec.records), passages_supplied=len(passages))


def summarize(grouped):
    themes = []
    for topic, evidence in grouped.items():
        ids = {e.reference for e in evidence if e.kind != "passage"}
        signals = {s for e in evidence for s in e.signals}
        mixed = ("positive" in signals and "pain" in signals) or (
            "opposition" in signals and bool(signals & {"request", "need"}))
        opportunity = TOPICS[topic][1] if topic in TOPICS and signals & {"pain", "request", "need"} else None
        counts = {s: len({e.reference for e in evidence if e.kind != "passage" and s in e.signals})
                  for s in sorted(signals)}
        themes.append(Theme(topic=topic, record_count=len(ids) or None,
                            signal_record_counts={s: n for s, n in counts.items() if n}, evidence=evidence,
                            mixed_signals=mixed, opportunity_hypothesis=opportunity))
    themes.sort(key=lambda t: (-(t.record_count or 0), t.topic))
    return themes


def analyze(workspace: str, spec: Insights, passages: list[documents.Passage]) -> InsightResult:
    # The workspace cache is cleared atomically on document changes.
    payload = json.dumps([spec.model_dump(), [p.model_dump() for p in passages]], sort_keys=True)
    key = "insights-v4:" + hashlib.sha256(payload.encode()).hexdigest()
    with documents.database(workspace) as db:
        row = db.execute("SELECT findings FROM cache WHERE key=?", (key,)).fetchone()
        if row:
            return InsightResult.model_validate_json(row[0]).model_copy(update={"cache_hit": True})
        result = classify(spec, passages)
        db.execute("INSERT INTO cache VALUES (?,?)", (key, result.model_dump_json()))
        return result
