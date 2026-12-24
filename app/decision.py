"""Local, citation-bound comparison of reviewer-proposed options."""

import re
from datetime import datetime, timedelta, timezone
from typing import Literal, Self

from pydantic import Field, PrivateAttr, model_validator

from app.documents import DocumentResult
from app.insights import HYPOTHETICAL, InsightResult
from app.research import ResearchResult
from app.schemas import ShortText, StrictModel
from app import scenario
from app.preferences import digest
from app.tasks import checked_table, Reference, Task, calculate, dollar_choices


class Evidence(StrictModel):
    task_id: str
    kind: Literal["document", "unverified_search", "verified_number", "calculation",
                  "feedback", "note", "hypothesis", "simulation", "assumption"]
    detail: str
    financial_summary: str | None = Field(default=None, exclude_if=lambda v: v is None)
    sources: list[str] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=list)
    metric: str | None = None
    value: float | None = Field(default=None, allow_inf_nan=False)
    supporting_direct_records: int | None = Field(default=None, ge=0)
    complementary_sources: list[str] = Field(default_factory=list)
    conflict: bool = False
    qualified: bool = False


class Catalog(StrictModel):
    # Only populated during server-side recomputation. Keep exact Decimals
    # out of the wire schema, model context and historical evidence digests.
    _outcomes: dict[str, scenario.Outcome] = PrivateAttr(default_factory=dict)

    workflow_id: str
    version: int
    evidence: dict[str, Evidence]
    gaps: list[str]
    # Absent from ordinary catalogs so existing saved evidence digests remain stable.
    scenario_support: list[str] | None = Field(default=None, exclude_if=lambda v: v is None)

    def supports(self, key):
        if self.scenario_support is not None:
            return key in self.scenario_support
        return self.evidence[key].qualified

    def for_simulation(self, *, synthesis=False):
        """Opt-in projection of the server catalog. Never mutate truth classifications."""
        allowed = []
        for key, item in self.evidence.items():
            if item.kind != "simulation" or item.conflict or item.value is None:
                continue
            # Only paired, human-confirmed costs have a .build sibling. Catalog
            # construction already checked both original amounts and their units.
            build = item.task_id + ".build"
            launch = item.task_id + ".value"
            if (key.startswith(item.task_id + ".scenario") and 1 <= len(item.sources) <= 2
                    and all(k in self.evidence and self.evidence[k].kind == "simulation"
                            and not self.evidence[k].conflict for k in item.sources)
                    and item.inputs == item.sources and self._packet_cost(item.sources[0], "build")
                    and self._packet_cost(item.sources[0], "launch")):
                allowed.append(key)
            elif key in (build, launch) and build in self.evidence and launch in self.evidence:
                pair = [self.evidence[build], self.evidence[launch]]
                if all(x.metric and x.kind == "simulation" and not x.conflict and
                       len(x.sources) == 1 and self._packet_cost(x.sources[0], label)
                       for x, label in zip(pair, ("build", "launch"))):
                    allowed.append(key)
            elif (len(item.inputs) == 2 and item.inputs == item.sources
                  and all(k in allowed for k in item.inputs)
                  and item.inputs[0].endswith(".build")
                  and item.inputs[1] == item.inputs[0].replace(".build", ".value")):
                allowed.append(key)
        projection = self.model_copy(update={"scenario_support": allowed})
        if synthesis and self._outcomes:
            projection._bind_financial_rows()
        return projection

    def _bind_financial_rows(self):
        """Scope model-selectable rows without changing the original catalog or history digest."""
        evidence = self.evidence.copy()
        rows = {}
        for key in self.scenario_support:
            if key not in self._outcomes:
                continue
            row = self._outcomes[key]
            item = evidence.pop(key)
            token = digest([self.workflow_id, self.version, key, row.model_dump(mode="json"),
                            [self.evidence[k].model_dump() for k in item.sources]])[:16]
            ref = f"{key}_{token}"
            rows[ref] = row
            summary = (f"Simulated · {row.inputs.name} · USD · Expected added ARR two years after launch "
                       f"{row.expected_arr:,f} · Expected cost {row.expected_cost:,f} · "
                       f"Modeled net-ARR proxy {row.net_arr_proxy:,f}")
            evidence[ref] = item.model_copy(update={"financial_summary": summary})
        self.scenario_support = [k for k in self.scenario_support if k not in self._outcomes] + list(rows)
        self.evidence = evidence
        self._outcomes = rows

    def strategy_context(self):
        """Project checked rows for reasoning without changing the evidence used for delivery."""
        catalog = self.model_dump(exclude={"workflow_id"}, exclude_none=True)
        rows = {key: self._outcomes[key] for key in self.scenario_support or []
                if self.evidence[key].financial_summary and not self.evidence[key].conflict}
        if not rows:
            return catalog, {}

        # Group equal values together. An ordering says nothing about the size
        # of a gap, or which option should win on strategic grounds.
        def descending(metric):
            groups = {}
            for row in rows.values():
                groups.setdefault(metric(row), []).append(row.inputs.name)
            return [groups[value] for value in sorted(groups, reverse=True)]

        catalog["simulated_high_to_low"] = {
            "expected_added_arr": descending(lambda row: row.expected_arr),
            "expected_cost": descending(lambda row: row.expected_cost),
            "modeled_net_arr_proxy": descending(lambda row: row.net_arr_proxy),
            "upfront_build_cost": descending(lambda row: row.inputs.build),
            "launch_cost_if_passed": descending(lambda row: row.inputs.launch),
            "pilot_pass_probability": descending(lambda row: row.inputs.pilot),
            "target_hit_probability_given_launch": descending(lambda row: row.inputs.hit),
        }
        evidence = catalog["evidence"]
        table_sources = set()
        for key, row in rows.items():
            item = evidence[key]
            for field in ("financial_summary", "detail", "value", "inputs"):
                item.pop(field, None)
            item["proxy_sign"] = ("negative" if row.net_arr_proxy < 0 else
                                  "positive" if row.net_arr_proxy > 0 else "zero")
            item["has_proxy_crossover"] = bool(row.sensitivity)
            # The first citation is the table. Keep a separate payoff-rule
            # passage and customer context, even when they share a document.
            table_sources.update(evidence[item["sources"][0]]["sources"])
        for item in evidence.values():
            if table_sources.intersection(item["sources"]):
                item["detail"] = "Confirmed simulation inputs. See simulated_high_to_low."
        return catalog, {key: row.inputs.name for key, row in rows.items()}

    def check_financial_support(self, option):
        if self.scenario_support is None or not self._outcomes:
            return
        matches = [key for key, row in self._outcomes.items()
                   if re.search(rf"(?<!\w){re.escape(row.inputs.name)}(?!\w)", option.title, re.I)]
        if (len(matches) != 1 or option.support != matches or self.evidence[matches[0]].conflict
                or matches[0] not in self.scenario_support):
            raise ValueError("Invalid scenario attribution")

    def _packet_cost(self, key, label):
        passage = self.evidence.get(key)
        return (passage and passage.kind == "simulation" and not passage.conflict
                and not re.search(r"\b(?:assum\w*|model.generated|ai.generated|hypothetical|interviews?|testimony)\b", passage.detail, re.I)
                and re.search(rf"\b(?:costs? to {label}|{label} costs?)\b", passage.detail, re.I))


def catalog(workflow_id: str, state: dict) -> Catalog:
    """Only accept server checkpoint state, never a caller's evidence payload."""
    items: dict[str, Evidence] = {}
    gaps = []
    completed = set()
    tables = {}
    verified = {}
    now = datetime.now(timezone.utc)
    for row in state["tasks"]:
        t = Task.model_validate(row)
        tid = t.task_id
        if not t.approved or t.status != "completed" or t.error or t.verification == "declined":
            gaps.append(f"{tid} has no eligible completed output.")
            continue
        if not completed.issuperset(t.dependencies):
            gaps.append(f"{tid} has an unavailable dependency.")
            continue
        if t.document and t.document.arr_alternatives:
            try:
                tables[tid] = (checked_table(t), f"{tid}.source{t.source_index}")
            except ValueError:
                gaps.append(f"{tid} lacks a matching confirmed scenario table.")
                continue
        if t.calculation and t.calculation.operation == "expected_net_arr":
            source = t.dependencies[0]
            if source not in tables or not t.simulated or t.value is not None:
                gaps.append(f"{tid} lacks a confirmed scenario dependency.")
                continue
            table, ref = tables[source]
            outcomes = scenario.compare(table.rows)
            if outcomes != t.comparison or ref not in items:
                gaps.append(f"{tid} failed scenario recomputation.")
                continue
            citations = [ref]
            if table.rules_index is not None:
                citations.append(f"{source}.source{table.rules_index}")
            for i, result in enumerate(outcomes):
                verified[f"{tid}.scenario{i}"] = result
                items[f"{tid}.scenario{i}"] = Evidence(task_id=tid, kind="simulation",
                    inputs=citations, sources=citations, value=float(result.net_arr_proxy),
                    detail="Simulated. " + scenario.explain(result, table.reference))
        elif t.calculation:
            refs = [x.evidence_id for x in t.calculation.inputs if isinstance(x, Reference)]
            if any(ref not in items for ref in refs):
                gaps.append(f"{tid} lacks a valid input.")
                continue
            values = [items[x.evidence_id].value if isinstance(x, Reference) else x
                      for x in t.calculation.inputs]
            try:
                correct = calculate(t.calculation.operation, values) == t.value
            except (ArithmeticError, ValueError):
                correct = False
            if not correct:
                gaps.append(f"{tid} failed arithmetic verification. Check the formula and inputs.")
                continue
            inputs = [x.evidence_id if isinstance(x, Reference) else f"assumed {x}"
                      for x in t.calculation.inputs]
            simulated = t.simulated or any(items[r].kind == "simulation" for r in refs)
            items[tid + ".value"] = Evidence(
                task_id=tid, kind="simulation" if simulated else "calculation", inputs=inputs, value=t.value,
                detail=("Simulated: " if simulated else "") + (f"{t.title} ($) — " if any(ref.endswith(".build") for ref in refs) else "") + f"{t.calculation.operation}({', '.join(inputs)}) = {t.value}",
                sources=refs, qualified=not simulated and bool(refs) and all(items[r].qualified for r in refs))
        elif isinstance(t.result, (ResearchResult, DocumentResult)):
            for i, finding in enumerate(t.result.findings):
                key = f"{tid}.source{i}"
                if isinstance(t.result, ResearchResult):
                    if not finding.retrieved_at.tzinfo or not (
                            timedelta(0) <= now - finding.retrieved_at <= timedelta(hours=24)):
                        gaps.append(f"{key} needs a fresh search.")
                        continue
                    source = f"{finding.title} | {finding.url} | {finding.retrieved_at.isoformat()}"
                    kind = "unverified_search"
                else:
                    page = f" p.{finding.page}" if finding.page else ""
                    source = f"{finding.document}{page} | {finding.chunk_id}"
                    if version := state.get("planning", {}).get("company_document_version"):
                        source += f" | company profile v{version}"
                    kind = "simulation" if finding.simulated or tid in tables else "document"
                speculative = HYPOTHETICAL.search(finding.evidence)
                if speculative:
                    kind = "assumption" if speculative.group().lower().startswith("assum") else "simulation"
                items[key] = Evidence(task_id=tid, kind=kind, detail=finding.evidence,
                                      sources=[source], qualified=kind == "document")
                if t.document and t.document.cost_feature and t.verification == "human_verified":
                    for component, index, value, label in (
                        ("build", t.build.source_index if t.build else None,
                         float(t.build.number) if t.build else None, "build"),
                        ("value", t.source_index, t.value, "launch"),
                    ):
                        if index != i or value not in map(float, dollar_choices(finding.evidence)):
                            continue
                        metric = f"{t.document.cost_feature} {label} cost ($)"
                        simulated = t.simulated or kind != "document"
                        items[f"{tid}.{component}"] = Evidence(
                            task_id=tid, kind="simulation" if simulated else "verified_number",
                            value=value, metric=metric, sources=[key], qualified=not simulated,
                            detail=("Scenario input: " if simulated else "") + f"{metric} = {value}")
                    continue
                if kind in ("simulation", "assumption"):
                    if t.simulated and t.verification == "human_verified" and t.source_index == i:
                        items[tid + ".value"] = Evidence(
                            task_id=tid, kind="simulation", value=t.value, sources=[key],
                            detail=f"Scenario input: {(t.research or t.document).metric} = {t.value}")
                    continue
                if t.verification == "human_verified" and t.source_index == i and t.value is not None:
                    metric = (t.research or t.document).metric
                    items[tid + ".value"] = Evidence(
                        task_id=tid, kind="verified_number", detail=f"{metric} = {t.value}",
                        metric=metric, value=t.value, sources=[key], qualified=True)
        elif isinstance(t.result, InsightResult):
            for i, theme in enumerate(t.result.themes):
                key = f"{tid}.theme{i}"
                direct = {c.reference for c in theme.evidence if c.origin == "direct"
                          and set(c.signals) & {"pain", "request", "need"}}
                sources = list(dict.fromkeys(
                    f"{c.origin} | {c.source} | {c.reference}" for c in theme.evidence
                    if c.origin != "direct" or c.reference in direct or theme.mixed_signals))
                noun = "record" if len(direct) == 1 else "records"
                detail = f"{theme.topic} — {len(direct)} direct {noun} flagged for pain, requests or needs"
                items[key] = Evidence(task_id=tid, kind="feedback" if direct else "note",
                                      detail=detail, sources=sources, conflict=theme.mixed_signals,
                                      supporting_direct_records=len(direct),
                                      qualified=bool(direct))
                if theme.opportunity_hypothesis:
                    items[key + ".idea"] = Evidence(task_id=tid, kind="hypothesis",
                        detail=theme.opportunity_hypothesis, sources=[key])
            if t.result.simulated_themes:
                gaps.append(f"{tid}: Simulated feedback only for exploration. Validate with real customers.")
            for i, theme in enumerate(t.result.simulated_themes):
                items[f"{tid}.simulation{i}"] = Evidence(
                    task_id=tid, kind="simulation", detail=f"Simulated feedback: {theme.topic}",
                    sources=list(dict.fromkeys(f"simulation | {c.source} | {c.reference}" for c in theme.evidence)),
                    conflict=theme.mixed_signals, qualified=False)
            for i, excluded in enumerate(t.result.excluded):
                if excluded.origin in ("simulation", "assumption"):
                    items[f"{tid}.excluded{i}"] = Evidence(task_id=tid, kind=excluded.origin,
                        detail="Excluded from scoring", sources=[excluded.source, excluded.reference])
        completed.add(tid)

    # Equal metric names must not hide incompatible measurements, even if only
    # one of the sources is selected by the reviewer.
    metrics = {}
    for key, item in items.items():
        if item.metric:
            metrics.setdefault(" ".join(item.metric.lower().split()), []).append(key)
    for keys in metrics.values():
        if len({items[k].value for k in keys}) > 1:
            gaps.append(f"Reconcile conflicting values in {', '.join(keys)} before ranking.")
            for k in keys:
                items[k].conflict = True
                for source in items[k].sources:
                    items[source].conflict = True
    for item in items.values():
        if item.kind == "calculation":
            item.conflict = any(items[k].conflict for k in item.sources)
    pool = Catalog(workflow_id=workflow_id, version=state["version"], evidence=items, gaps=gaps)
    pool._outcomes = verified
    return pool


class Option(StrictModel):
    option_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,40}$")
    title: ShortText = Field(max_length=120)
    impact_estimate: int = Field(strict=True, ge=1, le=5)
    feasibility_estimate: int = Field(strict=True, ge=1, le=5)
    support: list[ShortText] = Field(default_factory=list, max_length=12)
    counterevidence: list[ShortText] = Field(default_factory=list, max_length=12)
    trade_off: ShortText

    @model_validator(mode="after")
    def distinct(self) -> Self:
        refs = self.support + self.counterevidence
        if len(set(refs)) != len(refs):
            raise ValueError("Duplicate or contradictory evidence assignment")
        return self


class Comparison(StrictModel):
    case_simulation: bool = Field(default=False, strict=True)
    version: int = Field(strict=True, ge=1)
    options: list[Option] = Field(min_length=1, max_length=5)

    @model_validator(mode="after")
    def unique_options(self) -> Self:
        if (len({o.option_id for o in self.options}) != len(self.options)
                or len({o.title.casefold() for o in self.options}) != len(self.options)):
            raise ValueError("Options must be distinct")
        return self


Outcome = Literal["recommended", "conditional", "insufficient_evidence"]


class Assessment(StrictModel):
    outcome: Outcome
    option: Option
    score: int | None
    confidence: Literal["limited", "moderate", "insufficient"]
    reason: str
    evidence_ids: list[str]


class DecisionBrief(Catalog):
    outcome: Outcome
    consultant_summary: str
    primary_objective: str
    assumptions: list[str]
    risks: list[str]
    recommendations: list[Assessment]
    alternatives: list[Assessment]
    investigations: list[str]
    scoring: str
    text: str
    model_calls: Literal[0] = 0


def uses_assumption(key, evidence):
    item = evidence[key]
    return item.kind == "calculation" and (
        any(x.startswith("assumed ") for x in item.inputs)
        or any(uses_assumption(k, evidence) for k in item.sources))


def assess(option: Option, evidence: dict[str, Evidence], estimator="reviewer", scenario_support=None) -> Assessment:
    refs = option.support + option.counterevidence
    valid = [ref for ref in refs if ref in evidence]
    scenario = scenario_support is not None
    basis = [ref for ref in option.support if ref in evidence and
             (ref in scenario_support if scenario else evidence[ref].qualified)]
    reason = None
    if len(valid) != len(refs):
        reason = "Missing, stale or ineligible reference. Check the source tasks."
    elif any(evidence[r].conflict for r in option.support) or any(
            evidence[r].qualified or (scenario and r in scenario_support) for r in option.counterevidence):
        reason = "Resolve conflicting evidence before prioritizing."
    elif scenario and len(basis) != len(option.support):
        reason = "Use only confirmed case-packet inputs and their checked calculations as scenario support."
    elif not basis:
        reason = "No qualifying evidence. Verify a source or collect direct feedback."
    if reason:
        return Assessment(option=option, outcome="insufficient_evidence", score=None, confidence="insufficient",
                          reason=reason, evidence_ids=[])

    # Trace back to primary sources so reusing a calculation cannot add votes.
    def roots(key):
        item = evidence[key]
        if item.kind in ("verified_number", "calculation") or (scenario and key in scenario_support):
            return set().union(*(roots(k) for k in item.sources))
        if item.kind == "feedback":
            return {s for s in item.sources if s.startswith("direct |")}
        if item.kind == "unverified_search":
            return {item.sources[0].rsplit(" | ", 2)[-2]}
        if scenario and item.kind == "simulation":
            return {s.split(" | ")[1].split(":")[0] for s in item.sources if " | " in s}
        return {s.split(" | ")[-1].split(":")[0] for s in item.sources}

    coverage = min(3, len(set().union(*(roots(k) for k in basis))))
    confidence = "moderate" if any(evidence[k].kind == "verified_number" for k in basis) else "limited"
    score = 3 * option.impact_estimate + 2 * option.feasibility_estimate + coverage
    score += 4 if confidence == "moderate" else 2
    conditions = ["Case simulation only. Validate assumptions and demand before real-world use."] if scenario else []
    if option.counterevidence:
        conditions.append("Check opposing sources before proceeding.")
    if coverage < 2 and confidence == "limited":
        conditions.append("Corroborate the limited source coverage.")
    if any(evidence[k].complementary_sources for k in basis):
        conditions.append("Test whether the design accommodates the complementary needs.")
    if any(uses_assumption(k, evidence) for k in basis):
        conditions.append("Verify assumed calculation inputs.")
    return Assessment(option=option, outcome="conditional" if conditions else "recommended",
                      score=score, confidence=confidence, evidence_ids=basis,
                      reason=f"Impact {option.impact_estimate}/5, feasibility {option.feasibility_estimate}/5 "
                             f"({estimator} estimates), {confidence} confidence, coverage {coverage}/3."
                             + "".join(" " + c for c in conditions))


def synthesize(pool: Catalog, planning: dict, request: Comparison | None,
               estimator="reviewer") -> DecisionBrief:
    if request and request.case_simulation and pool.scenario_support is None:
        pool = pool.for_simulation()
    assessments = [assess(o, pool.evidence, estimator, pool.scenario_support)
                   for o in (request.options if request else [])]
    ranked = sorted((a for a in assessments if a.score is not None),
                    key=lambda a: (a.outcome != "recommended", -a.score, a.option.option_id))
    shortlist = ranked[:3]
    outcome = shortlist[0].outcome if shortlist else "insufficient_evidence"
    alternatives = [a for a in assessments if a not in shortlist]
    gaps = list(pool.gaps)
    followups = []
    for a in alternatives:
        if a.score is None:
            gaps.append(f"{a.option.option_id} — {a.reason}")
            followups.append(f"Check the supporting and opposing sources for {a.option.title}.")
        else:
            a.reason += " Outside the top three by readiness, score and option ID."
    if not shortlist:
        gaps.append("No option has usable, uncontested support.")
        followups.append("Collect direct evidence or resolve the conflicting sources.")
    if planning["assumptions"]:
        followups.append("Test which planning assumptions could reverse the ranking.")
    followups += [f'{n["question"]} {n["verification_method"]}' for n in planning["evidence_needs"]]
    risks = [f'{r["description"]} — {r["mitigation"]}' for r in planning["risks"]]
    risks.append(f"{estimator.capitalize()} estimates and evidence mappings require human judgment. Validate before committing.")
    lines = [f'Consultant framing — {planning["summary"]}', f'Objective — {planning["objectives"][0]}',
             outcome.replace("_", " ").capitalize()]
    if pool.scenario_support is not None:
        lines.insert(0, "CASE SIMULATION — conditional on the supplied packet. No validated real-world outcomes.")
        risks.insert(0, "Build plus launch assumes pilot success. Simulated testimony cannot verify demand.")
    if any(item.kind == "simulation" for item in pool.evidence.values()):
        lines.append("Simulated findings are exploratory only and do not establish customer demand or financial outcomes.")
    comparisons = [(k, v) for k,v in pool.evidence.items() if ".scenario" in k]
    if comparisons:
        risks.append(scenario.ASSUMPTIONS)
        lines.append("Scenario assumptions — " + scenario.ASSUMPTIONS)
        for key, item in comparisons:
            trace = " | ".join(f"{ref} · {pool.evidence[ref].sources[0]}" for ref in item.sources)
            lines.append(f"[{key}] {item.detail} [{trace}]")
    for i, a in enumerate(shortlist, 1):
        lines.append(f"{i}. {a.option.title} ({a.outcome}, priority score {a.score}) [{', '.join(a.evidence_ids)}]. "
                     f"{a.reason} Trade-off to check — {a.option.trade_off}")
        for key in a.evidence_ids[:2]:
            item = pool.evidence[key]
            if ".scenario" in key:
                continue
            trace = " | ".join(item.sources[:3])
            if item.kind == "calculation":
                trace = " | ".join(f"{ref} = {pool.evidence[ref].value}" for ref in item.sources[:3])
            lines.append(f"   [{key}] {item.kind} — {item.detail[:180]} [{trace}]")
    for a in alternatives:
        refs = a.option.support + a.option.counterevidence
        trace = ", ".join(k for k in refs if k in pool.evidence)
        lines.append(f"Hold {a.option.title} — {a.reason}" + (f" [{trace}]" if trace else ""))
    if planning["assumptions"]:
        lines.append("Assumption to test — " + planning["assumptions"][0])
    lines.append("Risk — " + risks[0])
    lines.extend("Next — " + question for question in followups[:2])
    lines.append("The reviewer makes the final decision.")
    return DecisionBrief(
        workflow_id=pool.workflow_id, version=pool.version, evidence=pool.evidence,
        scenario_support=pool.scenario_support,
        gaps=gaps, consultant_summary=planning["summary"], primary_objective=planning["objectives"][0],
        outcome=outcome, assumptions=planning["assumptions"],
        risks=risks, recommendations=shortlist, alternatives=alternatives,
        investigations=followups + planning["clarifying_questions"],
        scoring="Heuristic: 3 × estimated impact + 2 × estimated feasibility + confidence "
                "(limited 2, moderate 4) + distinct source coverage capped at 3. Recommended first, then score and option ID.",
        text="\n".join(lines))


def evidence_summary(pool: Catalog, objective: str) -> DecisionBrief:
    """Report confirmed results and their provenance, without scoring or model prose."""
    selected = {}
    for key, item in pool.evidence.items():
        if item.conflict or not pool.supports(key) or not item.sources:
            continue
        if uses_assumption(key, pool.evidence):
            continue
        if item.kind == "simulation" and pool.scenario_support is None:
            continue
        selected[key] = item
    # Preserve the original source trail. Context-only entries are never votes.
    pending = list(selected)
    while pending:
        for ref in selected[pending.pop()].sources:
            if ref in pool.evidence and ref not in selected:
                selected[ref] = pool.evidence[ref]
                pending.append(ref)
    simulation = pool.scenario_support is not None
    risks = ["No strategic assessment was completed. Review source quality and missing evidence."]
    if simulation:
        risks.append("Simulated inputs do not establish real demand or realized returns.")
    if any(item.financial_summary for item in selected.values()):
        risks.append(scenario.ASSUMPTIONS)
    summary = "Evidence-based fallback summary. Inconclusive. No AI recommendation."
    gaps = [*pool.gaps, "The available results alone cannot establish a preferred option."]
    lines = [summary, objective, *risks]
    for key, item in selected.items():
        if pool.supports(key):
            lines.append(f"[{key}] {item.financial_summary or item.detail} [{', '.join(item.sources)}]")
    followup = "Review the cited results and resolve missing evidence before deciding."
    return DecisionBrief(workflow_id=pool.workflow_id, version=pool.version,
        outcome="insufficient_evidence", consultant_summary=summary, primary_objective=objective,
        evidence=selected, scenario_support=[k for k in pool.scenario_support if k in selected] if simulation else None,
        assumptions=[], risks=risks, recommendations=[], alternatives=[], gaps=gaps,
        investigations=[followup], scoring="No ranking was calculated.",
        text="\n".join([*lines, *gaps, followup]))
