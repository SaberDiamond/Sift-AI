# Sift-AI
A local decision-support backend for comparing business options against source-linked
evidence. The human approves tasks and makes the final decision.

## Current scope and verification

- **Live-verified once:** Gemini returned a validated Consultant plan for a
  fictional case before the Consultant instructions were revised.
- **Offline tested:** LangGraph approval and execution, local document indexing,
  mocked search, feedback analysis, calculation, evidence checks and decision
  briefs. The current end-to-end workflow and Brave Search have no live verification.
- **Current reasoning boundary:** Gemini proposes the initial plan. Research
  retrieves excerpts, Customer Insights uses English-language rules, and
  Python ranks reviewer-supplied options and evidence links. The backend
  does not yet propose final candidates or interpret specialist results with an LLM.
- **Local MVP:** One trusted reviewer, in-memory workflow checkpoints and
  workspace-scoped SQLite indexes. No dashboard or multi-user access controls.

See [setup](#setup-and-run), [offline checks](#offline-checks) and the
[V1 PRD](docs/Multi_Agent_Decision_Platform_PRD_v1.md). The PRD describes
the target product, including features beyond this implementation.

## Milestone 4A — compare options after execution

1. Complete a workflow, including all required number verifications.
2. Read `GET /api/workflows/{workflow_id}/evidence`. Keep its version and
   inspect the task-linked evidence IDs. Only use IDs from this workflow.
3. Send one to five candidate options to `POST /api/workflows/{workflow_id}/brief`.
   The reviewer supplies the option titles, trade-offs, estimates and links
   to supporting or opposing evidence. No submitted results or quotes are accepted.
   The reviewer must check relevance, units, omitted counterexamples and assumptions.
4. Read the structured `recommendations`, `alternatives`, `evidence`, `gaps`,
   `risks`, `assumptions` and `investigations`, or display `text` as plain text.
   The human chooses whether to proceed. No task is scheduled by this endpoint.

### Fictional example

The offline case in `tests/test_decision.py` uses four proposals. A verified
document value of USD 150 feeds an ROI calculation with an assumed USD 100 cost.
Customer Insights includes conflicting export feedback. The fourth task was
rejected. Use the returned version and evidence IDs for your actual workflow.

```json
{
  "version": 9,
  "options": [
    {"option_id":"Notification","title":"Notification controls","impact_estimate":4,
     "feasibility_estimate":5,"support":["t3.theme1"],"trade_off":"More settings to maintain"},
    {"option_id":"Delivery","title":"Delivery pilot","impact_estimate":5,
     "feasibility_estimate":3,"support":["t2.value"],"trade_off":"Pilot cost is still an estimate"},
    {"option_id":"Export","title":"Export redesign","impact_estimate":5,
     "feasibility_estimate":5,"support":["t3.theme0"],"trade_off":"May disrupt satisfied users"}
  ]
}
```

**Example brief.** Choose two retail app pilots to investigate. First, test
notification controls (25 points). Survey S5 requests them. Interview note N4
is secondary context. Second, examine the delivery pilot (24 points). The
50% scenario ROI is (150 − 100) / 100 × 100. Check the assumed cost before
committing. Hold export redesign until the team reconciles negative records
R1 and T2 with positive record S3. Both shortlisted options have limited
confidence. Test the assumption that reliable order data is available.

### Evidence policy

- `app/decision.py` reads the saved Consultant framing and current LangGraph
  checkpoint. The framing and planning risks are context, never scoring evidence.
  Task approval is recorded separately from completion. An unfinished workflow,
  stale version or changed workspace blocks the comparison (409).
- Follow `evidence_ids` into the catalog. A calculation lists its input IDs,
  operation and assumed literals. Follow each verified value to a passage
  (filename, page when available and chunk ID) or URL with retrieval time.
  A verified number does not verify its entire source. Feedback links resolve
  via task, dataset and record ID. Excluded simulations and assumptions cannot
  qualify. Never render excerpts as executable HTML.
- Rejected, unapproved, failed, skipped, declined or stale outputs are excluded.
  Research expires after 24 hours. The system recomputes arithmetic and drops
  mismatches. Unverified search snippets, hypotheses, indirect notes and
  calculations using only assumed inputs cannot independently support a choice.
  A document excerpt is source material, not an independently checked fact.
- Known mixed feedback, conflicting verified values for an identical metric,
  explicit counterevidence and unknown references put an option on hold.
  Set `counterevidence` to a list of opposing evidence IDs. The local rules
  cannot identify all semantic contradictions or verify a reviewer’s mapping.
- Scores use 3 × impact + 2 × feasibility (each estimated 1–5), plus 2 for
  limited or 4 for moderate confidence (directly cited human-verified number),
  plus up to 3 distinct sources. This fixed heuristic favors expected impact.
  It does not measure probability or expected revenue. Ties use option ID.
  The best two or three qualifying options advance. With fewer than two,
  the outcome is `insufficient_evidence` and the shortlist is empty.
- Briefs reuse existing results without rerunning specialists. Each request
  rechecks freshness and scores locally. It makes zero model calls. Complex
  disagreements are referred for investigation rather than sent to Gemini.

## Milestone 3B — Customer Insights

Use a workspace-bound workflow. The Consultant proposes a workstream, then
the reviewer assigns feedback through the existing review endpoint. Send a
named JSON dataset, an earlier approved Document task, or both. No separate
upload service or customer-analysis model is required.

For a one-task workflow, submit this fictional example to
`POST /api/workflows/{workflow_id}/review` and approve it separately.

```json
{
  "version": 1, "task_id": "t1", "action": "revise",
  "insights": {
    "capability": "customer_insights",
    "dataset": "fictional-feedback",
    "records": [
      {"record_id":"R1","kind":"review","origin":"direct","text":"CSV export is slow. Export fails."},
      {"record_id":"T2","kind":"ticket","origin":"direct","text":"Export fails on large files."},
      {"record_id":"S3","kind":"survey","origin":"direct","text":"CSV export works well."},
      {"record_id":"N4","kind":"interview","origin":"note","text":"We need configurable alerts."},
      {"record_id":"X5","kind":"survey","origin":"simulation","text":"Users would buy the export upgrade."}
    ]
  }
}
```

```json
{"version":2,"task_id":"t1","action":"approve"}
```

For document input, approve a Document task such as t1 retrieving relevant
interview passages. Assign t2 with
`"insights":{"capability":"customer_insights","document_task":"t1"}`.
Use current review versions. Approve dependencies before consumers. Rejected
tasks do not run. Missing document evidence skips the dependent analysis.

### Evidence and reuse

- After all reviews, LangGraph runs Documents → Customer Insights → Research
  → numerical verification when required → Data. Approval never permits the
  Consultant to delegate additional tasks on its own.
- `app/insights.py` groups English feedback using eight topic templates
  and sentence-level cues for pain, requests, needs, positive reactions and
  opposition. Repeated mentions in one record count once per theme or signal.
  Counts can overlap. They count records, never distinct people or market demand.
- Each theme retains excerpts, dataset name, original ID, type and origin,
  or document name, page and chunk ID. Document text is normalized during
  indexing. Overlapping passages cannot establish record counts. Document-only
  themes report null counts. Mixed inputs count only identified dataset records.
- Label records as direct feedback, notes, assumptions or simulations using
  `direct`, `note`, `assumption` or `simulation`. The last two are excluded from
  evidence. Explicit hypothetical cues are also filtered conservatively. Input
  labels must be accurate. Notes and document excerpts are not verbatim customer
  quotes. Do not mix unlabeled hypothetical reactions into real feedback.
- `ConsultantAgent.feedback_context` projects results into shared
  `feedback_context` with task ID, topic, counts, conflicting signals, a
  potential investigation and up to three evidence references. Resolve these
  against the task's `result.themes[].evidence`. In the example, Export has
  three records, two problem signals and one positive signal. Opportunities
  are hypotheses. The projection makes no final recommendation or Gemini call.
- Analysis accepts up to 100 uniquely identified records of 1,000 characters
  each and up to five retrieved passages per task. Use de-identified data.
  Workflow checkpoints hold submitted records in memory. The local plaintext
  workspace cache retains source-linked excerpts, including excluded material.
  The cache key covers the full assignment, passages and analysis version.
  Workspace document changes clear cached findings. Changed JSON datasets
  get a new key. Old entries have no automatic expiry.
- Classification is heuristic. Negation, sarcasm, multi-topic sentences and
  missing context can produce errors. Review original sources. Unmatched text
  yields no theme. No supported theme returns `no_evidence`. There is no
  statistical sentiment estimate, LLM analysis, external feedback transfer,
  customer-count inference or autonomous decision-making.

## Milestone 3A — persistent local document evidence

Use a separate workspace for each private company or case. Only reuse a workspace
ID when the cases are allowed to share the entire corpus. IDs are randomly
generated. Keep them private. This is a trusted single-user local application,
with no login or multi-user access controls. Bind it to localhost only.

### Upload and reuse

1. `POST /api/workspaces` returns a new `workspace_id`. No Gemini call is involved.
2. `PUT /api/workspaces/{workspace_id}/documents/report.md` accepts raw file
   bytes as the request body, not a multipart form. Use a plain filename.
   Send updated bytes under the same name to replace the document.
3. `GET /api/workspaces/{workspace_id}` lists filenames, hashes and processing
   times plus cumulative counts for indexed documents, duplicates, retrieval
   hits, misses, elapsed retrieval milliseconds and embedding usage.
4. `DELETE /api/workspaces/{workspace_id}/documents/report.md` removes that
   name. Chunks are removed once the last same-content alias is gone.

`app/documents.py` uses a Git-ignored SQLite database per workspace in
`.sift-data/`. No separate server, embedding model or cloud index is needed.
The installed Python must support FTS5. PDF extraction uses pypdf 7.4.2.
Each upload is SHA-256 checked before
extraction. The index stores normalized text, not original file bytes. Text is
split into 900-character passages with up to 100 characters of overlap, never
across PDF pages. Stable citations include the content hash, one-based PDF page
(null for text), and offset in normalized text. Identical bytes under different
names share chunks and cite the alphabetically first remaining name.

The Document Agent uses quoted keyword terms and SQLite BM25 ranking.
It returns one to five passages (default three). Normalized terms, index version
and result limit identify a cached set of source-linked findings. Reordered terms
are equivalent under this OR search. Set `refresh: true` in a document task to
rerun retrieval. The cache stores excerpts, not generated conclusions or human
verification decisions. Indexing and retrieval use zero embeddings and LLM calls.
The original Consultant call is still required to start a workflow.

Adding, replacing or removing a name clears the workspace retrieval cache
transactionally and advances the revision. An identical same-name upload leaves
the revision unchanged. Workflows bound to an older revision return HTTP 409
on inspection or resume to prevent stale evidence reuse. Recreate them only
with authorization for any new planning calls. If index settings change,
create a new workspace and upload the originals. Document storage persists
across restarts. LangGraph review checkpoints remain process-local.

### Approved document to calculation example

Upload a fictional report containing “Annual benefit USD 150.” Start a case
using `POST /api/workflows?workspace_id={workspace_id}` with the normal planning
body. Only the submitted case and constraints go to the Consultant. The workflow
binds its workspace at creation. A task cannot override that workspace.

For two proposed tasks use these separate review bodies at the current version.

```json
{"version":1,"task_id":"t1","action":"revise","document":{"capability":"document","query":"annual benefit","metric":"Annual benefit USD","limit":3}}
```
```json
{"version":2,"task_id":"t2","action":"revise","calculation":{"capability":"data","operation":"roi_percent","inputs":[{"task_id":"t1"},100]}}
```

Approve t1 then t2 as in the review examples below. The Document node runs
only after review. Inspect `tasks[0].result.findings`, the document name,
page, excerpt and units. If the first finding supports the value, submit
`{"version":5,"task_id":"t1","action":"verify","source_index":0,"number":"150"}`.
The calculation produces 50% ROI. Decline unsupported numbers. Missing evidence
blocks dependent work. Each approval is specific to the current workflow.

A Research assignment can set `document_task` to an earlier approved Document
task ID. It records local `supporting_chunks` alongside search results. Only the
approved public query goes to search. Future consumers can resolve chunk IDs
against the original task's findings without adding an agent conversation.

### Limits and privacy

- UTF-8 TXT, MD and Markdown, and text-bearing PDFs. Maximum 5 MiB, 100 PDF
  pages and one million normalized characters per file. No OCR, encrypted PDFs,
  table reconstruction or semantic matching. A missing keyword can miss a synonym.
- File contents and excerpts are untrusted data. No embedded instructions,
  links or scripts are run. Parsing is local and not isolated in a separate
  security sandbox. File limits do not guarantee a bound on PDF decompression.
- Databases and cached excerpts are plaintext. Deletion invalidates application
  access, not forensic recovery. Old in-memory checkpoints can retain copies
  until restart. No automatic expiry, backup or cross-workspace reuse.

## Milestone 2B — research and calculations

The [V1.1 PRD](docs/Multi_Agent_Decision_Platform_PRD_v1.md) separates planning,
human approval and specialist execution. The original planning endpoint remains
available. Use the workflow endpoint instead of calling both for the same case.

1. `POST /api/workflows` accepts the same case and constraints as the planning
   endpoint. It makes one Consultant call, validates the plan and records usage
   through the existing handler. A provider or validation failure creates no
   workflow. Live planning requires approval.
2. `app/workflow.py` turns each workstream into a numbered proposal (`t1`–`t8`).
   LangGraph pauses at a human review interrupt using an in-memory checkpoint
   keyed by the returned workflow ID. Keep the initial proposal for its full
   context. `GET /api/workflows/{workflow_id}` returns the current version,
   review status and tasks without calling Gemini.
3. `POST /api/workflows/{workflow_id}/review` accepts one decision at the
   current version. A revision remains pending and requires a separate approval.
   Approval and rejection are final for that task. Stale or conflicting reviews
   return 409, malformed assignments 422 and unknown workflows 404.
4. Once every task is approved or rejected, the final review automatically
   triggers Document retrieval followed by the Research node for approved queries. If an approved
   calculation references a successful search, the workflow pauses to verify
   the number. Otherwise it proceeds to the Data node. Inspect each task even when the
   workflow is finished. No review, calculation or status lookup calls an LLM.

**Assignment boundary.** Consultant workstreams are prose. They begin as
`review_only` to avoid guessing numerical inputs or treating text as commands.
Reject unsupported work, or revise a proposal into a `research` query or a
`data` calculation. Each revision replaces the previous assignment. Check the
exact query before approval. Never put secrets or private documents in a query.

### Research limits and provider configuration

Search is disabled by default. After separate approval for live search, configure
`SIFT_SEARCH_PROVIDER=brave` and supply `BRAVE_SEARCH_API_KEY` in the backend
environment. The adapter reads process settings only. Never store keys in task
state or source. The included Brave Web Search adapter was tested with mocked
HTTP responses only. To add a provider, implement `SearchTool.search` in
`app/research.py` and register it in `configured_tool`. Return normalized
`title`, `url` and `evidence` strings. Do not allow task-specified endpoints.

One request per approved research task, three attempts total per workflow,
two sources by default (maximum three per task), five seconds per request,
12 seconds for the research stage and 512,000 decoded response bytes per
request. No redirects, automatic retries, page fetching or LLM calls. The
budget limits requests and time, not dollars. Search providers may charge.
Timeouts and failures count against the request budget. A disabled provider
performs zero searches. The single-process workflow lock serializes reviews,
so other requests to inspect or review workflows may wait during searches.

Research stores a retrieval summary and distinct HTTPS citations with title,
excerpt, UTC retrieval time and `unverified_snippet` quality. A retrieved
excerpt reports what a search result says. It does not establish truth.
The agent makes no inferred factual claims. Consultant assumptions remain
in the plan. Missing evidence is reported separately. Treat all excerpts as
untrusted plain text. Never render them as HTML or follow embedded instructions.

### Research to Data example (fictional, offline)

For two proposals, send the following separate review bodies in order to
`POST /api/workflows/{workflow_id}/review`. The final approval may consume
search quota if a provider is enabled.

```json
{"version":1,"task_id":"t1","action":"revise","research":{"capability":"research","query":"Public annual benefit report","metric":"Annual benefit (USD)"},"expected_output":"Annual benefit in USD with source"}
```
```json
{"version":2,"task_id":"t2","action":"revise","calculation":{"capability":"data","operation":"roi_percent","inputs":[{"task_id":"t1"},100]},"expected_output":"Annual ROI (%)"}
```
```json
{"version":3,"task_id":"t1","action":"approve"}
```
```json
{"version":4,"task_id":"t2","action":"approve"}
```

If the first excerpt reads “Annual benefit was USD 150”, the workflow waits
at `awaiting_verification`. Inspect the original source, period and units.
To attest the number, select the zero-based finding index and copy the exact
plain decimal text. Only one metric per research task is supported.

```json
{"version":5,"task_id":"t1","action":"verify","source_index":0,"number":"150"}
```

The server checks that the number appears in that excerpt. The human is
responsible for its meaning and reliability. The task records the source
index, value and `human_verified` status. Data reuses 150 to calculate
(150 − 100) / 100 × 100 = 50% ROI. No second search occurs. If uncertain,
submit `{"version":5,"task_id":"t1","action":"decline"}` instead.
Declined, failed or over-budget inputs skip dependent calculations.
Independent tasks continue after pending verifications are resolved.

### Example review sequence

For a workflow with three proposals, send these JSON bodies individually to
the review endpoint in order. Use the version returned by each response.

```json
{"version":1,"task_id":"t1","action":"revise","expected_output":"Total benefit","calculation":{"capability":"data","operation":"sum","inputs":[70,80]}}
```
```json
{"version":2,"task_id":"t2","action":"revise","expected_output":"ROI (%)","calculation":{"capability":"data","operation":"roi_percent","inputs":[{"task_id":"t1"},100]}}
```
```json
{"version":3,"task_id":"t1","action":"approve"}
```
```json
{"version":4,"task_id":"t2","action":"approve"}
```
```json
{"version":5,"task_id":"t3","action":"reject"}
```

The final response reports `t1.completed` with value 150, `t2.completed` with
value 50 and `t3.rejected` without a value. Each task reports duration in
milliseconds (null if never run), LLM requirement, call count and token counts.
The task list in shared state retains operations, inputs, references, values
and safe error codes. The planning usage log remains separate.

### Data Agent and limits

`app/tasks.py` validates assignments and performs deterministic Python arithmetic.
Sum and mean accept 1–100 inputs. Ratio divides the first input by the second.
ROI uses `(benefit - cost) / cost * 100` with a positive cost. Supply consistent
units. Inputs are finite numbers of magnitude at most 10¹⁵ or references to
earlier tasks in this workflow. Dependencies must be approved first. A failed
calculation skips dependents and leaves unrelated approved work runnable.
Results use floating-point arithmetic and consume zero model tokens.

Run locally with one process and a trusted reviewer. There is no identity or
multi-user authorization layer. Keep workflow IDs private. Checkpoints retain
task data in process memory until restart, with no cross-process recovery or
expiry. Tracing is disabled for graph calls. No dashboard or A2A protocol
is included. Offline tests use fake providers.

## Milestone 1 — propose a plan

This milestone implements one Consultant Agent. It analyzes a business case and
returns a structured execution plan for human review. It does **not** execute the
plan, delegate to other agents, browse for evidence, or run model-generated code.
Suggested evidence sources still need to be researched and verified by a human.

The Consultant frames the decision and attributes supported facts in the summary.
It separates assumptions from missing evidence and proposes the smallest set of
checks that could change the choice. Each workstream explains its purpose, steps
and expected output. The closing question invites the user to approve, revise or
decline tasks. The standalone planning endpoint stops at the proposal.

### How it works

1. A client submits a case and optional constraints to `POST /api/consultant/plan`.
2. FastAPI validates the request. Cases must contain 20–20,000 characters after
   trimming whitespace. Up to 20 constraints are allowed, each 1–1,000 characters.
   Unknown fields are rejected.
3. The Consultant Agent sends a planning instruction and the case to Gemini.
4. Gemini is asked for JSON matching the plan schema. The backend independently
   validates the returned JSON before returning it to the client.
5. A local usage record captures the outcome, elapsed time, and available token
   counts. The response always labels a successful plan as `proposed`.

Plans include a summary, objectives, assumptions, clarifying questions,
workstreams with proposed steps and deliverables, evidence needs, risks with
mitigations, and next steps. Schema validation checks structure and bounds; it
does not establish factual accuracy or guarantee sound business advice.

### Main components

| File | Responsibility |
| --- | --- |
| `app/main.py` | HTTP routes, dependencies, safe error responses, and usage recording |
| `app/config.py` | Explicit repository-local configuration loading |
| `app/schemas.py` | Request, plan, response, and token-usage contracts |
| `app/consultant_instructions.py` | Strategy, evidence and human review guidance |
| `app/consultant.py` | Planning request and independent output validation |
| `app/providers.py` | Small provider interface and Gemini implementation |
| `app/usage.py` | Metadata-only JSONL usage records |
| `tests/test_milestone1.py` | Offline tests with fake providers and mocked SDK calls |

The consultant depends on the small `PlanProvider` interface, not Gemini's SDK.
A future provider can implement that interface and be selected in `get_runtime`.
The workflow consumes the validated proposal separately so that resuming a
checkpoint never repeats the planning request.

### Configuration and secrets

Use the existing repository `.venv` with Python 3.12. Do not change the global
Python installation. Manually create a repository-local `.env` using the field
names in `.env.example`, then enter your credentials locally:

- `GEMINI_API_KEY`: your Gemini API key, used only by the backend.
- `GEMINI_MODEL`: an available Gemini model identifier supporting structured
  output. This setting is required; there is no hardcoded default model.

Existing process environment variables take precedence over `.env`. Loading is
restricted to this repository's `.env`; parent directories are not searched.
Symlinked `.env` files are rejected. Never paste keys into chats, source files,
request bodies, or command-line arguments. Never commit `.env`.

Git ignores `.env`, `.env.*` (except the blank `.env.example`), `.venv`, and `logs/`.
Ignore rules do not protect files that someone has already tracked or force-added.

The application reads `.env` only when serving a planning request. `/health` does
not read configuration or contact Gemini. No actual key is required by the tests.

### Installation and compatibility status

Development uses Python 3.12.16 with SQLite FTS5. See
[requirements.txt](requirements.txt) for direct dependency versions.
Direct pins are not a complete transitive dependency lockfile.

Review of the installed Google SDK source confirmed the client context manager,
Pydantic response schema, usage fields, timeout in milliseconds, and
`HttpRetryOptions(attempts=1)` (one total attempt, no retries). Official
[Google SDK documentation](https://googleapis.github.io/python-genai/) and
[structured-output documentation](https://ai.google.dev/gemini-api/docs/structured-output)
describe the approach. The latest documentation may describe later SDK major
versions; this project deliberately retains the installed 1.x API.

Milestone 2A adds LangGraph 1.3.5 and its dependencies. The workflow uses
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
and explicitly disables LangSmith tracing.

Before the strategy instruction update, one authorized generation using the fictional
Sprout case returned HTTP 200 and a validated proposed plan. The in-process
route handler recorded matching usage metadata (223 input and 549 output
tokens, 772 total). This verified the JSON Schema request with the configured
model. Standalone server startup was not part of the check.

### Setup and run

Run commands from the repository root using a local Python 3.12 virtual
environment. For a fresh checkout, create it with `python3.12 -m venv .venv`.
Dependency changes and live requests need separate approval. See [AGENTS.md](AGENTS.md)
for development boundaries. There is no tested lockfile yet.

Install into the existing local virtual environment:

```sh
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
```

For runtime dependencies alone, use `requirements.txt`. Start a local-only server:

```sh
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Use a single server process for this MVP. Its usage-log lock coordinates threads,
not multiple server processes. Do not enable SDK debug logging or publish this
server: authentication, rate limiting, and deployment hardening are outside this
milestone. There is no CORS allowance configured.

`GET /health` reports process liveness only; it does not verify a key, model,
provider connection, or log-directory permissions. `/docs` provides the API schema.

Example request body for `POST /api/consultant/plan`:

```json
{
  "case": "A regional retailer wants to assess whether to expand local delivery. Demand and unit economics are currently uncertain.",
  "constraints": ["Propose a four-week assessment", "Use existing internal data where possible"]
}
```

Submitting a valid planning request sends the case and constraints to Gemini and
may incur charges. It requires separate permission during assisted development.
Avoid submitting confidential data without authorization.

A successful response contains `request_id`, `status: "proposed"`, `plan`, and
`usage`. No tasks are scheduled or executed by this endpoint.

### Errors and usage tracking

| HTTP status | Meaning |
| --- | --- |
| 422 | Invalid request; input values are not echoed |
| 503 | Missing/invalid server configuration or unavailable usage log |
| 502 | Provider failure or output that fails plan validation |

The provider has a 30-second HTTP timeout, one attempt, and an 8,192 output-token
limit. The application does not retry provider failures or invalid plans.
Truncated or blocked responses are rejected if they do not form a valid plan.
These limits are not a monetary budget or a total-request deadline.

Usage is appended to `logs/usage.jsonl`. Each entry contains timestamp, request
ID, agent, provider, model, outcome, elapsed milliseconds, and input, output,
thought, and total token counts when supplied by the provider. Missing metadata
is `null`, never an invented zero. Token categories may not sum to the reported
total. This milestone does not estimate prices or enforce a spending budget.

Logs contain no case text, constraints, generated plans, keys, or upstream error
messages. Usage records are written for completed provider attempts, including
invalid output. Request-validation and configuration failures do not make model
calls and do not receive usage entries. A failed SDK call may have consumed
tokens without returning usage metadata. If log writing fails after a model
call, the endpoint returns 503 and warns that usage may already have occurred;
do not automatically resubmit. Process crashes can also lose a usage record.

### Offline checks

```sh
.venv/bin/python -m unittest discover -s tests -v
```

Tests cover input bounds, proposed plans, invalid output, safe provider errors,
missing configuration, explicit model selection, retry settings, unknown token
counts, log failures, and exclusion of sensitive payloads from responses/logs.
They mock providers or intercept the SDK transport, use fake settings, and do
not contact Gemini. Temporary test logs are created and removed inside this
repository. Python may also create ignored bytecode caches inside the project.

Offline tests cannot establish live Gemini compatibility, model availability,
credentials, actual billing, or plan quality. Any further live check requires
explicit approval and a non-sensitive case.
