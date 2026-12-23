"""Compile new proposals only. Never rewrite stored or approved work."""
import re

from app.schemas import Assignment, Workstream

FEEDBACK = re.compile(r"\b(interviews?|surveys?|feedback|reviews?|complaints?|tickets?|demand|testimonials?)\b", re.I)
SYNTHESIS = re.compile(r"\b(synthesis|synthesize|final recommendations?|final decision brief|strategic recommendations?|trade[- ]off analysis|recommend (?:the )?(?:best|winning) (?:option|feature))\b", re.I)
COMPARISON = re.compile(r"\b(financial feasibility|total investment|build and launch costs?|total costs?)\b", re.I)
COST_QUERY = re.compile(r"^(.{1,80}?)\s+build\s+costs?\b", re.I)
CUSTOMER_QUERY = "interview interviews survey surveys feedback complaints tickets requests demand"


def step(title, purpose, op, **kwargs):
    return Workstream(title=title, purpose=purpose, proposed_steps=[purpose], expected_deliverable=purpose,
                      assignment=Assignment(operation=op, **kwargs))


def normalize(plan, brief):
    """Expand cost pairs and share feedback retrieval within the eight-task budget."""
    original = {f"t{i}": w for i, w in enumerate(plan.workstreams, 1)}
    comparison = any(COMPARISON.search(w.title) for w in original.values())
    context = " ".join([brief["problem"], brief["primary_objective"], *brief["constraints"],
                        *brief["secondary_objectives"]])
    paired = comparison or bool(re.search(r"\bbuild\b.{0,35}\blaunch\b.{0,30}\bcosts?\b", context, re.I))
    output = []
    ids = {}
    costs = {}
    totaled = {}
    feedback_id = None
    analyzed = {}

    def add(work):
        output.append(work)
        return f"t{len(output)}"

    for old, work in original.items():
        a = work.assignment
        title = re.sub(r"^t[1-8]\s*[:.-]\s*", "", work.title, flags=re.I)
        if SYNTHESIS.search(title) and not re.search(r"\b(interviews?|feedback|survey)\b", title, re.I):
            continue
        if not a:
            ids[old] = add(work)
            continue
        if any(ref not in ids for ref in a.sources) or len(set(a.sources)) != len(a.sources):
            ids[old] = add(work.model_copy(update={"assignment": Assignment(operation="unsupported")}))
            continue
        refs = [ids[r] for r in a.sources]
        op = a.operation
        if op == "expected_net_arr" and not refs:
            names = a.alternatives
            if len({n.casefold() for n in names}) != len(names) or len(names) < 2 or any(len(n)>80 for n in names):
                ids[old] = add(step("Missing comparison columns", "Identify distinct alternative names.", "unsupported"))
                continue
            ref = add(step("Review the launch scenario inputs",
                "Confirm the packet's USD costs, probabilities and added ARR for " + ", ".join(names) + ".",
                "document", query="pilot target launch misses ARR build", alternatives=names))
            ids[old] = add(step("Compare modeled net-ARR scenarios",
                "Compare two-year added ARR, conditional costs and probability sensitivity. No profit forecast.",
                "expected_net_arr", sources=[ref]))
            continue
        feature = None
        if op == "build_launch_costs" and not refs:
            feature = a.metric
        elif op == "document" and paired and not refs and (a.metric or "").lower() in (
                "build_cost", "build cost", "build cost usd"):
            match = COST_QUERY.match(a.query or "")
            feature = match[1] if match else None
        if feature and len(feature) <= 80 and re.search(r"\w", feature):
            ids[old] = add(step(f"{feature} · costs and timing",
                f"Find the {feature} build cost, launch cost and time to launch. Confirm each amount in dollars.",
                "build_launch_costs", query=f"{feature} build launch cost costs months", metric=feature))
            costs[old] = feature
            continue
        if op == "customer_insights" and len(refs) <= 1:
            source = output[int(refs[0][1:])-1].assignment if refs else None
            if source and source.operation not in ("document", "build_launch_costs"):
                ids[old] = add(work.model_copy(update={"assignment": Assignment(operation="unsupported")}))
                continue
            if (not source or source.operation != "document" or source.metric
                    or not FEEDBACK.search(source.query or "")
                    or re.search(r"\b(costs?|financial|revenue|margin)\b", source.query or "", re.I)):
                if not feedback_id:
                    feedback_id = add(step("Retrieve customer evidence",
                        "Find interviews, survey responses and demand signals in the linked documents.",
                        "document", query=CUSTOMER_QUERY))
                ref = feedback_id
            else:
                ref = refs[0]
                feedback_id = feedback_id or ref
            # Customer Insights processes all passages of a source once. A second
            # assignment pointing to that same source cannot change its analysis.
            if ref not in analyzed:
                analyzed[ref] = add(step("Compare customer needs across options",
                    "Group related feedback, cite passages and separate simulations from observed feedback.",
                    "customer_insights", sources=[ref]))
            ids[old] = analyzed[ref]
            continue
        if op == "sum" and len(a.sources) == 1 and a.sources[0] in costs:
            if a.sources[0] in totaled:
                ids[old] = totaled[a.sources[0]]
                continue
            totaled[a.sources[0]] = f"t{len(output)+1}"
        if op == "unsupported" and COMPARISON.search(title) and costs and set(a.sources) == set(costs):
            # The per-feature sums below supply the comparison, not a forecast.
            if not re.search(r"\b(roi|forecast|npv|profit|payback|irr)\b", title, re.I):
                continue
        ids[old] = add(work.model_copy(update={"title": title or work.title,
            "assignment": a.model_copy(update={"sources": refs})}))

    for old, name in costs.items():
        if old in totaled:
            continue
        add(step(f"{name} · total investment",
                 f"Add confirmed build and launch costs for {name} in dollars. Keep estimates conditional.",
                 "sum", sources=[ids[old]]))
    if not output or len(output) > 8:
        # Never silently truncate work or remap dangling dependencies.
        output = [step("Investigation scope needs review",
                       "Request a narrower investigation with at most eight tasks including prerequisites."
                       if output else "No investigation was proposed before decision synthesis.", "unsupported")]
    return plan.model_copy(update={"workstreams": output})
