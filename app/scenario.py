"""A bounded two-stage launch scenario. Currency is USD, payoff is a future ARR level."""
import re
from decimal import Decimal, localcontext
from typing import Annotated

from pydantic import Field

from app.schemas import StrictModel, ShortText
from app.preferences import digest

Money = Annotated[Decimal, Field(ge=0, le=10**15, decimal_places=2, allow_inf_nan=False)]
Probability = Annotated[Decimal, Field(ge=0, le=1, decimal_places=10, allow_inf_nan=False)]

ASSUMPTIONS = (
    "USD. Build is paid once regardless of outcome. Pilot failure means zero launch spend and zero added ARR. "
    "Only a pass triggers one launch payment. Target probability is conditional on launch. "
    "Hit and miss are exhaustive. Payoff is added annual recurring revenue two years after launch. "
    "The net proxy subtracts one-time costs from that ARR level. It is not realized profit, cash flow, ROI or NPV."
)


class Inputs(StrictModel):
    name: ShortText
    build: Money
    pilot: Probability
    launch: Money
    hit: Probability
    hit_arr: Money
    miss_arr: Money


class ReviewedTable(StrictModel):
    rows: list[Inputs] = Field(min_length=2, max_length=6)
    rules_index: int | None = Field(default=None, ge=0)
    reference: ShortText
    fingerprint: str


class Outcome(StrictModel):
    inputs: Inputs
    pass_spend: Decimal
    hit_probability: Decimal
    miss_probability: Decimal
    conditional_arr: Decimal
    expected_arr: Decimal
    expected_launch: Decimal
    expected_cost: Decimal
    net_arr_proxy: Decimal
    sensitivity: list[str] = Field(default_factory=list)


def compare(rows: list[Inputs]) -> list[Outcome]:
    """Retain source order. Vary one probability at a time against the best other proxy."""
    if not 2 <= len(rows) <= 6 or len({r.name.casefold() for r in rows}) != len(rows):
        raise ValueError("Expected distinct alternatives")
    results = []
    with localcontext() as ctx:
        ctx.prec = 50
        for r in rows:
            hit = r.pilot * r.hit
            miss = r.pilot * (1 - r.hit)
            conditional = r.hit * r.hit_arr + (1 - r.hit) * r.miss_arr
            payoff = r.pilot * conditional
            launch = r.pilot * r.launch
            cost = r.build + launch
            results.append(Outcome(inputs=r, pass_spend=r.build+r.launch, hit_probability=hit,
                miss_probability=miss, conditional_arr=conditional, expected_arr=payoff,
                expected_launch=launch, expected_cost=cost, net_arr_proxy=payoff-cost))
        for item in results:
            r = item.inputs
            other = max((x for x in results if x is not item), key=lambda x: x.net_arr_proxy)
            for label, slope, at_zero in (
                ("Pilot pass", item.conditional_arr-r.launch, -r.build),
                ("Target hit given launch", r.pilot*(r.hit_arr-r.miss_arr), r.pilot*r.miss_arr-item.expected_cost),
            ):
                if not slope:
                    continue
                tie = (other.net_arr_proxy-at_zero)/slope
                if 0 < tie < 1:
                    direction = "above" if slope > 0 else "below"
                    item.sensitivity.append(
                        f"{label} ties {other.inputs.name} at approximately {tie:.4%}. "
                        f"{r.name} leads on the proxy {direction} that threshold, other inputs fixed.")
    return results


# Accept only a complete, clearly labelled matrix in a single cited chunk.
# Display the original excerpt for human confirmation of column alignment.
LABELS = ("Cost to build", "Probability the feature passes its pilot", "Cost to launch if it passes",
          "Probability the launch hits its target", "Added ARR if the launch hits its target",
          "Added ARR if the launch misses")
TOKEN = r"(?:\$\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[KMB]?|\d+(?:\.\d+)?%?)"
SCALE = {"K": 1000, "M": 1000000, "B": 1000000000}


def number(token, money):
    if len(token) > 26:
        raise ValueError("Excessive precision")
    token = token.upper().replace(",", "").replace(" ", "")
    if money != token.startswith("$"):
        raise ValueError("Wrong units")
    if money:
        return Decimal(token[1:-1]) * SCALE[token[-1]] if token[-1] in SCALE else Decimal(token[1:])
    return Decimal(token[:-1])/100 if token.endswith("%") else Decimal(token)


def extract(findings, names):
    """Map the exact header to the named choices. Never take model-supplied values."""
    if not 2 <= len(names) <= 6 or len({n.casefold() for n in names}) != len(names):
        raise ValueError("Missing or duplicate alternatives")
    choices = {n.casefold() for n in names}
    matches = []
    for i, f in enumerate(findings):
        text = " ".join(f.evidence.split())
        if not re.search(r"\b(?:added )?ARR is measured (?:two|2) years after launch\b", text, re.I):
            continue
        header = re.search(r"\bItem (.{1,500}?) Cost to build\b", text, re.I)
        if not header or len(re.findall(r"\bCost to build\s+\$", text, re.I)) != 1:
            continue
        columns = header[1]
        order = []
        while columns:
            options = [n for n in choices if (columns.casefold()+" ").startswith(n+" ")]
            if len(options) != 1:
                raise ValueError("Ambiguous feature column")
            name = columns[:len(options[0])]
            order.append(name)
            columns = columns[len(name):].strip()
        if len(order) != len(names) or set(n.casefold() for n in order) != choices:
            raise ValueError("Column mismatch")
        data = text[header.end()-len(LABELS[0]):]
        fields = {}
        for key, label in zip(("build","pilot","launch","hit","hit_arr","miss_arr"), LABELS):
            row = re.match(re.escape(label) + (f" ({TOKEN})" * len(names)) + r"(?= |$)", data, re.I)
            if not row:
                raise ValueError("Incomplete financial matrix")
            fields[key] = [number(t, key not in ("pilot","hit")) for t in row.groups()]
            data = data[row.end():].strip()
        if not re.match(r"(?:Added )?ARR\b", data, re.I):
            raise ValueError("Unexpected trailing values")
        rows = [Inputs(name=n, **{k: v[j] for k,v in fields.items()}) for j,n in enumerate(order)]
        tables = re.findall(r"\bTable [A-Z]\d+\b", text[:header.start()], re.I)
        ref = tables[-1] if tables else "Financial matrix"
        # Cite a matching payoff rule only from the same indexed document.
        rules = next((j for j, other in enumerate(findings)
                      if other.sha256 == f.sha256 and j != i and re.search(
                          r"fails its pilot.{0,80}does not pay its launch cost and does not earn a payoff\. "
                          r"Payoffs are added ARR measured two years after launch, and costs are paid once\.",
                          " ".join(other.evidence.split()), re.I)), None)
        fingerprint = digest([f.model_dump(mode="json"), ASSUMPTIONS,
                              findings[rules].model_dump(mode="json") if rules is not None else None,
                              [r.model_dump(mode="json") for r in rows]])
        matches.append((i, ReviewedTable(rows=rows, rules_index=rules, reference=ref, fingerprint=fingerprint)))
    if len(matches) != 1:
        raise ValueError("Need one complete source table")
    return matches[0]


def explain(o: Outcome, reference: str) -> str:
    r = o.inputs
    return (f"{reference}, {r.name} column (USD). Build + launch if passed: {r.build} + {r.launch} = {o.pass_spend}. "
            f"P(pass)={r.pilot}, P(hit | launch)={r.hit}. Joint hit/miss: {o.hit_probability}/{o.miss_probability}. "
            f"ARR given launch: {r.hit} × {r.hit_arr} + (1 − {r.hit}) × {r.miss_arr} = {o.conditional_arr}. "
            f"Expected ARR: {r.pilot} × {o.conditional_arr} = {o.expected_arr}. "
            f"Expected launch: {r.pilot} × {r.launch} = {o.expected_launch}. "
            f"Expected cost: {r.build} + {o.expected_launch} = {o.expected_cost}. "
            f"Modeled net-ARR proxy: {o.expected_arr} − {o.expected_cost} = {o.net_arr_proxy}. "
            + " ".join(o.sensitivity))
