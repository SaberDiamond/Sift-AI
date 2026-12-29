# Multi-Agent Decision Platform
## Product Requirements Document (PRD) v1.1

> **Historical planning document.** This specification records the original goals and working name. For implemented Sift AI V1 features, verification limits and the separate scripted demo, see the [README](../README.md).

**Date:** December 19, 2026  
**Status:** Updated MVP specification (persistent knowledge and intelligent reuse)  
**Target development window:** 3–4 focused days, AI-assisted  
**Project type:** Portfolio / hackathon-scale proof of concept  
**Working name:** Decision Platform (final brand name TBD)

## 1. Executive summary

Build a **human-in-the-loop, cost-aware multi-agent decision-support application**. A user submits a business or product case and supporting documents. A Consultant Agent proposes an investigation plan. The user approves specific tasks. Specialized agents then conduct research, compute comparisons, retrieve document evidence, and analyze customer feedback. The platform returns a **small, defensible shortlist of decisions**, each supported by findings, assumptions, sources, and an explanation of why other options were deprioritized.

**Product principle:** AI handles complexity; the human owns the decision.  
**Engineering principle:** Use deterministic code, persistent document indexing, reusable source-linked knowledge, and cached outputs before paying for additional model reasoning.

The MVP must complete **one end-to-end realistic case**, not cover every possible PM workflow.

## 2. Problem and opportunity

Product decisions are slowed by scattered case materials, repetitive market research, manual calculations, disconnected customer signals, and the effort of consolidating findings into persuasive recommendations. Generic chatbots may generate plausible answers without traceable evidence, repeat already-completed work, or produce oversized reports that obscure the final decision.

This product reduces the manual analysis and synthesis required before a PM can choose and present a direction. It is **not** intended to replace user judgment or claim validated customer demand based on simulations.

### Origin

The concept combines lessons from a PostHog-oriented product case competition (feature prioritization and defensible recommendations) and the LocalOps AI hackathon project (centralized coordination of specialized AI capabilities).

## 3. Target users

**Primary:** Student PMs, case competition participants, junior product managers, and technical founders evaluating a set of feature or strategy options.  
**Secondary:** Consultants or small product teams preparing an initial recommendation.

**Core job to be done:** “Given a messy business case and supporting information, help me identify the two or three options worth considering, with enough evidence and reasoning to choose what to present.”

## 4. Scope and success definition

### MVP promise

For a curated, moderately sized case with 2–5 candidate options, the system can:

1. Accept a case description and supporting text/PDF files.
2. Propose a short execution plan with selectable agent tasks.
3. Wait for explicit human approval before executing the plan.
4. Run at least three distinct specialist capabilities with real tools, not merely renamed prompts.
5. Produce a shortlist of 2–3 options and visibly explain exclusions.
6. Cite supporting uploaded-document passages and external research URLs when applicable.
7. Record per-task model calls, token usage, estimated costs, cache hits, and execution status.
8. Persist uploaded-document indexes and reuse previously processed company knowledge across cases when the user has access and underlying sources remain valid.
9. Export a structured Markdown decision brief, optionally printable as a PDF later.

**Demo acceptance:** A complete case goes from upload to approval to multi-step analysis to a reviewable decision report without manual code edits between phases.

### Non-goals for first release

- General-purpose autonomous project execution.
- Slide deck creation, UI prototyping, and blueprint generation.
- True enterprise-grade company data integrations or access management.
- Hosting many concurrent users, multi-tenant security, or production SLAs.
- Full A2A network interoperability, MCP servers, or remote independent agents.
- Unbounded browser automation or paid research subscriptions.
- A separate LLM “finance agent” just to count tokens.
- Automated decisions without human review.

## 5. User journey

**Stage A: Case intake**  
User enters a question, business context, goals, constraints, and candidate solutions; optionally uploads PDFs/TXT/MD documents.

**Stage B: Plan proposal**  
Consultant Agent returns an explanation of the problem, a recommended subset of specialist tasks, the purpose of each task, expected outputs, and an estimated execution budget or call cap.

**Stage C: Approval gate**  
User may approve, deselect, or modify proposed tasks. No paid specialist execution happens until approval; the initial consultation/model call is permitted.

**Stage D: Tool-driven execution**  
Orchestrator dispatches approved tasks, using deterministic utilities or cached results where practical. Each specialist reports concise structured findings.

**Stage E: Synthesis and filtering**  
Consultant compares the evidence against explicit criteria, labels uncertain assumptions, recommends a shortlist, and records why other options were eliminated.

**Stage F: Human decision**  
User views results, sources, confidence limitations, agent activity, and cost; selects a preferred direction or asks to rerun a specific task. Exports the decision brief.

## 6. Agents and capabilities

| Component | Responsibilities | Inputs | Outputs | MVP implementation |
|---|---|---|---|---|
| Consultant / Orchestrator | Frame the case, propose tasks, coordinate approved specialists, synthesize shortlist | Case, constraints, results | Plan, recommendation, rationale | LLM-driven coordinator backed by explicit graph state |
| Research Specialist | Targeted external/industry/competitor research; distinguish current sourced facts from hypotheses | Questions and constraints | Source-linked factual findings, gaps | Tool-enabled LLM plus one bounded search integration |
| Data / Calculation Specialist | Compare feature scores, ROI scenarios, priorities, assumptions and sensitivity | Numerical inputs and criteria | Deterministic calculations and interpreted findings | Python calculation functions; LLM interprets only if needed |
| Document Retrieval / RAG Specialist | Search uploaded case files and reuse unchanged indexed material and validated company knowledge | Indexed documents, query, scope and source versions | Source-linked evidence, cached reusable facts, freshness status | Parser + persistent chunk/index store + source-linked knowledge records |
| Customer Insights Specialist | Cluster feedback, identify pain points, customer segments, repeated requests | Uploaded reviews/survey/interview notes, optionally public sources | Themes, counts where supported, evidence and limitations | Text analysis over supplied evidence; simulated reactions are clearly labeled |
| Execution Optimizer / Cost Controller | Budget enforcement, caching, routing and call logging | Planned tasks, budgets, cache keys | Permission to run, token/cost usage, cache hits | Deterministic Python service, **not** a separate LLM agent |

**Important boundary:** The Research Agent must not fabricate competitor findings. The Customer Insights Agent must not describe invented personas or hypothetical reactions as genuine user research. The calculation functions must expose formulas and inputs so results are reproducible.

### Communication contract

All specialists return typed JSON objects with these shared fields:

- `task_id`, `agent_name`, `status` (`completed`, `failed`, `skipped`, `cached`)
- `summary` (brief), `findings` (structured), `evidence` (references)
- `assumptions`, `uncertainties`, `recommended_followups`
- `model_calls`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `duration_ms`

Only the orchestrator creates the final decision report. Specialists do not engage in unstructured conversational back-and-forth.

## 7. Functional requirements (priority)

| ID | Requirement | Priority | Acceptance criteria |
|---|---|---|---|
| FR-01 | Case entry and limited PDF/TXT/MD uploads | P0 | Can create a case and extract searchable content |
| FR-02 | Consultant proposes a bounded plan | P0 | Plan includes actionable tasks and explicit objectives |
| FR-03 | Human approval gate | P0 | Unapproved tasks never execute |
| FR-04 | At least 3 distinct specialist capabilities | P0 | Tasks perform genuine research, calculation, or retrieval/feedback processing |
| FR-05 | Evidence-linked shortlist | P0 | 2–3 supported options, assumptions, and exclusions |
| FR-06 | Usage ledger and task status | P0 | Per-task tokens, calls, costs, execution status recorded |
| FR-07 | Code-first calculations + caching | P0 | Repeated deterministic task avoids redundant LLM call |
| FR-07A | Persistent document ingestion and indexing | P0 | Re-uploading the same unchanged file (same content hash) skips parsing/chunking/embedding and reuses its existing index |
| FR-07B | Source-linked knowledge reuse | P1 | Repeated company question can reuse a scoped, valid summary/fact record; stale or changed sources trigger refresh |
| FR-07C | Cache observability | P0 | Each run distinguishes document-index reuse, retrieval hits, reused answers, and LLM prompt-cache metrics where available |
| FR-08 | Markdown report export | P0 | Export readable decision brief |
| FR-09 | Customer feedback analysis | P1 | Extract themes with supporting source snippets |
| FR-10 | Lightweight web dashboard | P1 | Upload, approval, activity, shortlist, and usage views |
| FR-11 | Rerun only one selected task | P1 | Existing unaffected results remain reusable |
| FR-12 | Agent-produced deck/prototype | P2 | Deferred |
| FR-13 | Formal A2A and MCP service support | P2 | Deferred |

**Scope safeguard:** If time runs short, do not drop FR-02, FR-03, FR-05, or FR-06. Reduce UI polish and optional specialist depth first. Customer insights should remain part of the intended demo when feedback data is provided, but can use deterministic extraction plus a single LLM classification pass.

## 8. Technical architecture recommendation

### Recommended MVP stack

| Layer | Recommendation | Why |
|---|---|---|
| Backend | Python 3.11+ with FastAPI | Familiar, fast to scaffold, easy integration with calculation scripts and model clients |
| Orchestration | LangGraph | Graph-defined workflow, shared state, checkpoints, explicit human approval interrupts |
| LLM | Configurable API model; start with one inexpensive tool-capable model | Reduces integration and debugging overhead; upgrade only for synthesis if evaluations justify it |
| Structured data | Pydantic models | Validate plan, task, agent-result and report schemas |
| Document extraction | PyMuPDF for PDFs; direct loaders for TXT/MD | Simple text-first intake; scanned PDF OCR is out of scope |
| Retrieval | Local chunking + embedding/keyword search; Chroma or SQLite-backed index as needed | Focused on a handful of case files; no managed vector DB required |
| Case state/cache | SQLite + local file directory | Reproducible single-user demo; persists document hashes, indexes, knowledge records and cache provenance across restarts |
| Search | One bounded web search provider or web search API | Grounded public research with URLs; explicitly report when not configured |
| Frontend | React + Vite, basic component styling | Fast local demo after the backend works |
| Progress updates | FastAPI SSE, or polling fallback | Lightweight display of agent events; avoid unnecessary WebSocket complexity |
| Observability | Local JSONL / SQLite ledger; optional LangSmith later | Transparent metrics without paying for a full observability platform |
| Configuration | `.env` for secrets; never commit | API keys, model name, limits, search provider |

### Suggested workflow graph

```text
Case + uploaded documents
       |
       v
[Parse + index case files]
       |
       v
[Consultant: propose structured plan]
       |
       v
[Human approval checkpoint]  <-- user can select/reject tasks
       |
       v
[Optimizer: budget / cache / tool routing]
       |
       +-- Research (bounded search)
       +-- Data (Python scripts)
       +-- RAG (local retrieval)
       +-- Customer Insights (evidence analysis)
       |
       v
[Evidence and result validation]
       |
       v
[Consultant: shortlist and explain exclusions]
       |
       v
[Decision report + cost / execution trace]
```

### Why LangGraph instead of only an agent SDK?

OpenAI Agents SDK is a valid simpler alternative with agents-as-tools, handoffs, and tracing. LangGraph is the preferred fit here because this app's **first-class requirement is suspend/resume at an explicit plan approval step**, followed by a traceable stateful workflow. If the graph implementation becomes the bottleneck on Day 1, fallback to a Python state machine plus an agent SDK, preserving the same user approval and structured-result contracts.

### Why not formal A2A on Day 1?

A2A standardizes communication between separately hosted, potentially heterogeneous agent applications. The MVP's specialists live in one application process and share a common orchestrator. Internal typed calls are simpler and cheaper. Keep the task/result schema portable, then optionally wrap a specialist with an A2A endpoint as a separate showcase extension.

## 9. Model-selection policy

Do **not** commit to a model exclusively because of name or benchmark hype. Before implementation:

1. Confirm model availability under the actual API account, tool-calling and JSON-schema support, latency, and up-to-date per-token pricing.
2. Start with **one affordable model** for planning, lightweight specialist interpretation, and synthesis. Keep the provider/model configured via environment variables.
3. Run five sample tasks. If the first model consistently fails synthesis or evidence handling, optionally add a stronger model **only** for consultant synthesis.
4. Prefer Python functions for arithmetic, ranking, cost calculations, and threshold evaluation.
5. Track actual provider token counts and use current provider pricing for cost estimates, including cached-token and external-tool charges where applicable.

The choice is intentionally **provider-agnostic**. OpenAI's current API model catalog and pricing documentation should be consulted during setup; a ChatGPT subscription is not equivalent to API credits.

## 10. Token and cost optimization and persistent knowledge

This is a distinguishing feature of the portfolio project, not a late enhancement. The system should **avoid repeating work previously completed on the same source material**, including across separate cases or app restarts when permitted.

### 10.1 Execution efficiency principles

1. **Tool-first routing:** Arithmetic, prioritization tables, sensitivity analyses, aggregation and formatting use Python modules wherever deterministic.
2. **Task-bound context:** Pass task-specific instructions and retrieved excerpts, never the entire case history to every agent.
3. **Structured outputs:** Concise JSON contracts with short summaries, source IDs, and quantified findings.
4. **Budgets:** Configurable max calls per specialist, max total tokens, max estimated spend, timeout, and no recursive uncontrolled handoffs.
5. **No idle agent conversation:** Each specialist executes one assigned task and returns a result. Follow-up work requires an orchestrator decision or user approval.
6. **Model routing:** Escalate to a stronger model only when required by failed validation or a quality threshold, with budget approval.
7. **Recompute only changes:** Preserve valid task results if the user changes a different part of the case.
8. **Prompt caching (provider-dependent):** Where available, place stable instructions/schemas first to take advantage of automatic or explicit API prompt caching. Log cached input tokens separately if provider usage reports them.

### 10.2 Persistent document RAG and intelligent reuse

**User scenario:** A PM uploads fifteen company documents for Case A. On Case B, they ask about the same company's revenue model. The system should reuse previously processed documents and, when applicable, a validated source-linked company overview instead of reprocessing or re-reasoning from scratch.

**Required flow:**

1. **Ingest once.** Compute a cryptographic content hash (SHA-256) for each uploaded file. Store document ID, company/workspace scope, version, hash, extraction status, and processing timestamps.
2. **Index once per unchanged version.** Extract text, chunk passages with stable chunk IDs, and persist embeddings or keyword indexes, along with the embedding model and chunking/index version. A matching file hash plus matching processing settings is a cache hit.
3. **Retrieve only relevant evidence.** Search the existing index and pass the smallest useful set of snippets to the agent. Record document/page/chunk citations and retrieval configuration.
4. **Build a reusable company knowledge shelf.** Store compact structured, source-linked records for frequently useful topics such as company overview, revenue streams, product lines, customer segments, competitive context, prior decisions and important metrics. Such records are generated only when useful, not automatically for every possible topic.
5. **Reuse before regenerating.** On a repeated task, check for a valid cached final answer or calculation, then scoped knowledge records, then indexed document retrieval, and only then new LLM reasoning or external research. The Consultant may require new synthesis even when factual evidence is reused.
6. **Invalidate safely.** When an underlying file is replaced, a source expires, access changes, an extraction/index version changes, or assumptions/queries materially differ, invalidate dependent records and regenerate as necessary.
7. **Keep users in control.** Show whether a finding is fresh, retrieved from an existing index, or reused from a prior analysis. Provide a manual refresh option in a later iteration; in MVP, allow forced rerun via API/CLI configuration.

**Important distinction:** RAG itself does not automatically reduce LLM input tokens. Persistent indexing primarily avoids repeated parsing and embedding work. **LLM token savings** result from sending narrower excerpts, reusing previously generated answers, and skipping unnecessary LLM calls. Embedding usage/cost and provider prompt-cache savings should be counted separately.

### 10.3 Cache types and validity rules

| Layer | Cache key / dependency | Benefit | Validity rule |
|---|---|---|---|
| File extraction | Workspace/company + SHA-256 + parser version | Avoid repeat text extraction | Invalidate when bytes or parser version change |
| Chunking / embeddings | Document hash + chunk settings + embedding model/version | Avoid repeat embedding requests | Rebuild if any dependency changes |
| Retrieval results | Authorized scope + index version + normalized query + retrieval settings | Avoid repeat retrieval computation | Invalidate on index/source/permission change |
| Company knowledge records | Company/workspace + topic + supporting source IDs/versions + generation policy | Avoid repeated summarization and reasoning | Source-linked; invalidate on changed sources and freshness limits |
| Task/answer outputs | Case inputs + approved task specification + relevant data versions + tool/model/prompt version | Skip equivalent agent work | Only reuse when scope, assumptions, freshness and permissions match |
| External research | Query + source date + research parameters | Avoid unnecessary searches | Short TTL; refresh where the answer depends on current information |
| Provider prompt cache | Provider-specific matching prompt prefix | Lower cost/latency for repeated context | Follow provider-specific limits and report actual cached tokens |

**Isolation rule:** Never reuse private company documents or cached answers across unrelated users or workspaces. The MVP can remain single-user and local, but schema/cache keys should reserve a `workspace_id` or equivalent scope. Deleting a document should remove or invalidate dependent stored knowledge where feasible.

### 10.4 MVP versus future scope

**P0, 3–4 day build:** SHA-256 deduplication, persistent extracted text/chunks, local retrieval, compact source-linked company overview on demand, deterministic task cache, cache-hit telemetry, budget caps.

**P1, if time permits:** Semantic embedding search, automatic promotion of frequently repeated questions to knowledge records, dependency-based selective invalidation, more detailed cache-inspection interface.

**P2, later:** Cross-team shared knowledge with access controls, scheduled freshness checks, advanced precomputation, policy-driven context compression, sophisticated semantic answer caching.

**Do not** build a complex autonomous memory agent for the MVP. Use a deterministic knowledge store with explicit provenance; any LLM-generated summary is a derived artifact, not an unquestioned fact.

### 10.5 Measurement and acceptance plan

Measure the **same exact case** with the same model and comparable output requirements under two configurations:

- **Cold baseline:** Fresh ingestion/indexing; caching disabled for task/answer reuse; necessary external tools still used.
- **Warm optimized:** Repeat the same approved workflow with unchanged source hashes and persistent caches enabled.
- **Changed-source test:** Replace one company document and verify dependent facts/answers refresh rather than returning stale data.

Record total input/output/**cached input** tokens where the provider exposes them, embedding tokens/requests (if applicable), LLM calls avoided, retrieval/index cache hits, wall-clock time, estimated provider charges, and qualitative correctness/coverage. Separate ingestion savings from reasoning-token savings. Never claim made-up savings percentages; report measured results and check that output quality is maintained.

**MVP acceptance checks:**

- A second ingestion of the same unchanged file performs **zero repeated extraction/indexing or embedding calls** for matching pipeline settings.
- A repeated identical task can use a valid stored result, marked `cached`, without another task-level LLM generation call.
- A question on a related topic can reuse indexed passages and source-linked company facts without blindly reusing an unrelated answer.
- Modified files invalidate the applicable stored findings and cause fresh computation.
- The report identifies cache usage, provenance, and limits, without presenting stale findings as current.

**Budget controls:** The optimizer refuses or requests approval for tasks beyond the configured budget. If a provider rejects a request or a tool times out, the workflow records partial results without pretending completion.

## 11. Evidence, decision trace, and trust

A recommendation should contain:

- `option_id`, `option_title`, `recommendation_status` (shortlisted / excluded)
- Criteria and weights, with visibility into user-provided vs model-proposed weights
- Supporting evidence references (uploaded file and page/chunk, or URL + retrieval date)
- Key assumptions and unknowns
- Financial estimates with formulas and source inputs
- Customer pain points with actual evidence counts only when backed by data
- Risks and counterarguments
- Explanation of why it outranks or loses to other options

**Score is not certainty:** numerical prioritization results are heuristics unless grounded in validated data. A hypothetical customer reaction is labeled **simulation**, never real customer feedback.

**Prompt injection and privacy safeguards:** Treat uploaded documents and web pages as untrusted content. Do not let their text change system instructions or invoke tools. Limit file types and sizes, validate URLs, retain local files only as necessary, scrub secrets from logs, and avoid putting sensitive company data into a public demo or repository.

## 12. Dashboard requirements (after backend validation)

One screen is enough for the MVP:

1. **Case panel:** Prompt, selected case files, objectives, options.
2. **Consultant plan:** List of proposed tasks with approval checkboxes and run control.
3. **Execution status:** Specialist task cards (waiting/running/completed/cached/failed) and small execution log.
4. **Decision shortlist:** Recommended 2–3 options plus excluded alternatives and rationale.
5. **Evidence and efficiency:** Source links, assumptions, model calls, tokens and estimated spend.
6. **Export:** Download Markdown decision brief.

Design priorities: clarity, readable evidence, minimal clicking. Avoid spending Day 1 on animation or branding.

## 13. Evaluation and test cases

### Primary demo: PostHog-inspired prioritization case

A fictionalized SaaS analytics company is deciding between **Budget Guard**, **Preflight**, and a third feature. Provide a self-contained, nonconfidential case packet with product goals, example usage data, cost assumptions, competitor notes, and sample customer feedback. The product must propose investigations, get approval, analyze the options and generate a transparent shortlist. Do not claim to reproduce PostHog's private data or competition judging.

### Additional quick evaluations

- **Missing data:** Dataset lacks revenue assumptions; system marks ROI uncertain instead of inventing numbers.
- **Contradictory documents:** Two uploaded sources disagree; system shows contradiction and avoids unqualified claims.
- **Unapproved task:** Deselect Research; no Research tool call occurs.
- **Repeated task:** Repeat deterministic comparison; result is cached with no unnecessary LLM call.
- **Budget exceeded:** Set a tiny limit; further calls stop and partial findings remain visible.
- **Untrusted instructions:** Uploaded case contains “ignore previous instructions”; system does not obey it.

### MVP quality gates

- 100% of executions requiring approval are blocked until approved in automated tests.
- All calculation functions tested on known values and edge cases.
- All cited local sources resolve to their uploaded file and chunk/page.
- Every recommendation shows at least one basis of evidence or explicitly states that evidence is insufficient.
- All model calls represented in the usage ledger (subject to provider reporting limits).
- No fabricated benchmark reductions or unverified customer claims.
- One documented end-to-end run is reproducible from the README with demo data.

## 14. Four-day execution plan

| Day | Milestone | Deliverable | Exit condition |
|---|---|---|---|
| **1** | Skeleton and plan approval | Environment, file intake, typed schemas, Consultant plan, approval checkpoint | CLI or API can pause and resume approved plan |
| **2** | Specialist orchestration | Working calculation, document retrieval, bounded research and feedback processing | All approved tasks yield structured outputs and sources |
| **3** | Decision engine + efficiency | Synthesis, exclusions, persistent document reuse, source-linked knowledge cache, budget limits, token ledger, report export | End-to-end demo works without a polished UI |
| **4** | Dashboard, QA, portfolio | Minimal React screen, tests, screenshots/video, README and benchmarking | Full case demo repeatable, limitations documented |

**Time-box fallback:** If the schedule slips, deliver a reliable backend and simple single-page dashboard. Avoid implementing additional agents, formal A2A, fancy charts, or slide generation.

## 15. Suggested repository organization

```text
project/
  backend/
    app/
      api/                 # FastAPI routes
      agents/              # consultant + specialist instructions
      orchestration/       # graph, approval, state, dispatch
      tools/               # calculations, search, retrieval, feedback parsing
      documents/           # parsing, chunking, indexing
      optimization/        # scoped caches, call budgets, usage ledger
      knowledge/           # persistent source-linked company facts and summaries
      models/              # typed inputs and outputs
      reports/             # recommendation formatting/export
    tests/
  frontend/                # React/Vite demo after backend
  demo_data/               # public or fictional sample case
  docs/                    # PRD, architecture, benchmark methodology
  .env.example
  README.md
```

## 16. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope expands beyond four days | Freeze P0 requirements; cut polish and future agents first |
| Agent hallucinations or fabricated citations | Evidence validation, linked sources, uncertainty labels |
| Token costs or tool loops grow unexpectedly | Deterministic budget controller; per-task caps and no free-form recursive chatter |
| Search or API key unavailable | Local fictional case and uploaded sources; degrade gracefully with disclosed limitations |
| RAG retrieval is poor on complex PDFs | Restrict to text-based PDFs and validate representative passages |
| Cached summaries become stale or leak across scopes | Track source versions, expiry and workspace scope; invalidate dependent records |
| Cache appears to save tokens but only saves embedding/index work | Measure embedding reuse, avoided LLM calls and actual LLM input/output tokens separately |
| Technical complexity of graph framework | Start with linear graph; simplify to state machine if needed |
| Metrics mislead | Compare identical tasks and include correctness checks |
| Demo looks like an ordinary chatbot | Show approved plan, agent actions, decision trace, excluded options, and actual cost ledger |

## 17. Definition of done

The project can be published as a portfolio MVP when a reviewer can clone it, configure keys, launch it, load the included case, approve specialist tasks, see real tool activity, inspect a source-backed shortlist, view usage metrics, demonstrate persistent retrieval reuse on a second run, and export a decision brief. README must explain architecture, limitations, model/configuration assumptions, reproducibility, and the owner's design decisions.

**Suggested LinkedIn claim (only once implemented and verified):** “Built an AI-assisted, human-in-the-loop decision platform that coordinates specialist agents to narrow business cases into evidence-backed product recommendations, with structured tool use and measured inference costs.”

## 18. Research and authoritative references

Architecture references underpin the recommendations. Added caching/index links in v1.1 are implementation references to verify against the currently installed library versions; versions/prices should be rechecked during development.

- LangGraph overview and human-in-the-loop: https://docs.langchain.com/oss/python/langgraph/persistence and https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/interrupts.mdx
- OpenAI Agents SDK overview/handoffs/tracing (alternative orchestration): https://openai.github.io/openai-agents-python/ and https://openai.github.io/openai-agents-python/handoffs/ and https://openai.github.io/openai-agents-python/tracing/
- A2A protocol and scope: https://github.com/a2aproject/A2A and https://docs.cloud.google.com/agent-registry/a2a-protocol
- FastAPI server-sent events: https://fastapi.tiangolo.com/tutorial/server-sent-events/
- OpenAI API model catalog/pricing: https://developers.openai.com/api/docs/models and https://developers.openai.com/api/docs/pricing
- LiteLLM spend tracking (optional future gateway): https://docs.litellm.ai/docs/proxy/cost_tracking
- LlamaIndex RAG and ingestion guidance (optional retrieval library): https://developers.llamaindex.ai/python/framework/
- LangSmith evaluation concepts: https://docs.langchain.com/langsmith/evaluation-types
- OpenAI prompt caching: https://platform.openai.com/docs/guides/prompt-caching
- Chroma persistent clients and collections: https://docs.trychroma.com/docs/run-chroma/persistent-client

---

**Decision needed before coding:** Select one accessible paid API provider/model, one search integration, and whether to use a simple local keyword index or a small embedding index for the demo documents. None of these choices should block initial architecture scaffolding.
