# Sift AI implementation notes

This reference preserves earlier milestone notes, example requests and operating limits.
Run commands from the repository root. Use the [project overview](../README.md)
for current setup and verification status. Earlier examples may use the advanced
API directly or omit fields introduced in later milestones.

## Local request rules

Run the API over HTTP on loopback. It accepts only `127.0.0.1`, `localhost`
and `[::1]` hosts. Vite preserves the browser host and port. Browser writes
must have a matching HTTP origin. A missing origin requires an explicit
`X-Sift-Local: 1` header on writes from non-browser clients, including the
API examples below. An invalid or null origin is rejected even with that header.

These checks limit unwanted browser requests. They do not authenticate
local processes or isolate users on a shared machine. Keep the API private.

## Decision delivery in V1

The Consultant and advanced review screen both send `allow_evidence_summary: true`
with the authorized synthesis request. The default for older API clients is false.
This flag never grants approval to run a task, share feedback or use simulation mode.

1. The server checks workflow version, completion, model and transfer consent.
   It rebuilds the evidence catalog from approved results and checks source freshness.
2. The Consultant supplies eligible references in the request context. Gemini
   receives a shallow strategy schema with required fields, scalar types and
   arrays. Optional deferred themes appear only when eligible. The schema omits
   catalog enums, references to definitions and length, count and numeric bounds.
   Strict Pydantic validation still enforces the original bounds. The server checks
   citations against the current catalog, assigns IDs, checks financial attribution
   and renders amounts from deterministic calculations. Offline tests intercept
   the installed Google SDK after serialization. This verifies the request format
   but cannot establish acceptance by the live model or its decoder limits.
3. A provider or validation failure in the final Consultant call triggers a fresh
   evidence check. The local summary excludes rejected prose, conflicting findings
   and calculations that depend on assumed inputs. It retains source links and
   the original sanitized event. It never ranks options or retries the model.
   Failed approvals, stale evidence, storage failures and errors in separately
   requested specialist calls still require review.
4. SQLite stores both forms of delivery in decision history. A repeat request with
   the same workflow, evidence and authorization can recover a saved result without
   generating again. Inspect the original history entry for usage and failure metadata.

For confirmed simulated ARR comparisons, the Consultant receives a separate
view of the catalog. It lists alternatives from high to low for each metric,
groups ties and includes the proxy sign and whether a tested probability can
change the proxy leader. This ordering does not measure gap size. The request
links each label to a scoped row key and leaves exact financial rows, table
excerpts and formulas in the local evidence record. Separate rules, customer
passages and planning text may still contain numbers. All generated judgments
must remain qualitative. The application rejects invalid output without editing
the model's claims. The saved brief uses the original, full catalog.

For the financial comparison, expected added ARR equals the pilot pass probability
times the weighted hit and miss ARR conditional on launch. Expected cost equals
build cost plus the pass probability times launch cost. Pilot failure contributes
no launch cost or added ARR. The proxy subtracts expected one-time costs from
expected annual recurring revenue at the specified horizon. It cannot establish
realized profit, cash flow, ROI or a preferred option.

## Reusable company context (Milestone 6B)

1. Open **Knowledge Base → Companies → New company**. Enter the name and
   any industry, product, customer, business model, priority or other notes.
   Saving is local. Prefer a new dedicated workspace. Only select an existing
   one if every linked case can share its documents, including future uploads.
2. Open **Manage documents** and upload a fictional text file. Keyword
   indexing works offline. Semantic indexing requires separate authorization.
3. Start a case. Select the company, create one or leave it blank. Review
   the background before authorizing Gemini discovery. The full snapshot
   may be shared for discovery, clarification, planning and synthesis.
   Avoid secrets. The Consultant is instructed to flag conflicts and favor
   case details. Review the brief yourself as models can miss contradictions.
4. Approve the brief separately and choose whether to link the snapshot's
   document workspace. Approve individual tasks before execution. A second
   case can reuse the same valid index, embeddings and cached queries.
   Company notes cannot serve as evidence IDs. Retrieved passages retain
   their source, chunk, available page and company profile version.
5. Edit the profile and reopen the first case. Its original snapshot stays
   fixed, including through clarification. New cases use the current version.
   Document contents remain revision-controlled separately. Changing a
   document can stale a workflow even when the profile stays unchanged.

FastAPI provides `GET` and `POST /api/companies`, plus `GET`, full `PUT`
and `DELETE /api/companies/{company_id}`. Send the current version in the
update body or deletion query. Optional `company` on `POST /api/cases`
takes `company_id`, `version` and `approve_background_transfer: true`.
Reload on stale versions (409) or missing profiles (404).

Profile deletion removes the current listing. It retains local case snapshots,
decisions, indexes and workspace reservations for historical access. Bookmark
the workspace link before deletion. A reserved workspace cannot be reassigned
to another company. Previously linked cases keep access. These checks assume
one trusted local reviewer with access to all workspaces. They provide no
multi-user authentication or secure erasure.

## Living Agent Office (Milestones 7B–7C)

Select a saved case on Home. Only its ID is remembered in session storage.
The office reads the same cases, activity, workflows and decision history as
Workspace. It never approves work, starts investigations or requests synthesis.
Open an agent for saved tasks and findings. Use Workspace for review and actions.

| Recorded condition | Office |
| --- | --- |
| Discovery or approved brief only | Consultant attentive |
| Proposed assignment or approved assignment awaiting execution | Briefing or waiting |
| Current review with an execution start, or an agent-specific pending reasoning call | Working |
| Completed, skipped, rejected, failed or interrupted | Corresponding status |
| Consultant reasoning pending | Synthesis |
| Current saved decision with a non-stale result | Decision Brief Ready |

While visible, Home polls serially every 4.5 seconds, or 1.2 seconds during
active specialist work or review. Short operations may finish between reads.
During review, the office reads SQLite activity events for the current review.
Waiting tasks stay at the table. Each started specialist works until its own
terminal event, even if another is still active. Unknown states remain neutral.
Reopening reconstructs the current pose without replaying earlier work.
A saved brief can conclude that evidence is insufficient.

Choose **Demo Mode** for a fictional, local ten-scene walkthrough. Pause, play,
restart or exit at any time. It suspends case polling and never writes results.
Specialists take assigned seats for the briefing and stand on approval.
In the demo, Research and Documents start together. Customer Insights waits for
Documents and Data waits for Research. At most two specialists work at once.
Each returns independently before the Consultant presents the fictional decision.
Pausing preserves the time left in the scene. Reduced motion uses static poses.
The demo never supplies activity for a real case. The local backend may run
two independent specialists at once. Actual timing depends on the case.

Follow camera is optional. Manual control cancels it. For a fully isolated
showcase use the offline preview below.


Home lazy-loads a procedural Three.js room using React Three Fiber. Idle poses,
blinks and abstract screens are decorative. Open Agents or Workspace to see
saved activity. Selecting a robot or its keyboard-accessible role button opens
its responsibility panel. The meeting table opens the selected case or Cases.
The sidebar and recent case list remain available.

Drag to orbit, scroll or pinch to zoom and Shift-drag or move two fingers
to pan. Gestures inside the canvas control the camera. Scroll outside it to
move the page. The camera menu offers the overview, meeting area, workstations
and lounge. Select a robot or role to focus it. Escape or Close returns to
the overview. Reduced motion skips transitions. Pause stops decorative motion.
An offscreen office or hidden tab also suspends the animation timer.
If WebGL 2 fails, the illustration, case link and role buttons remain usable.

For an isolated preview with installed packages, run `npm run build` and
`node tests/preview.mjs` from `frontend/`. Visit http://127.0.0.1:5184/
for Home, `/sizes` for desktop and mobile or `/no-webgl` to test fallback.
The preview uses fictional data and has no upstream proxy. Stop with Ctrl+C.

## React workspace (Milestone 5B)

Run FastAPI on loopback as described in [setup](#setup-and-run). In a second
terminal from the repository root, run these commands with Node.js and npm
(tested on Node 26.11.1). The install step is only needed on a fresh checkout.

```sh
cd frontend
npm ci --ignore-scripts --cache .npm
npm run dev
```

Open the loopback address Vite prints, normally http://127.0.0.1:5173.
The development proxy sends relative `/api` requests to 127.0.0.1:8000.
Keep credentials in the backend only. Vite environment file loading is disabled.
A shared deployment would also need authentication, access controls and user isolation.

- Home shows the interactive office and recent cases. Cases supports title search
  and reopening. Workspace creates a case or resumes `/workspace/:id`.
  Agents links to case activity. Settings saves per-agent preferences for
  future cases. Resetting a preference leaves existing snapshots intact.
- Cases open in the Consultant conversation. The local Discovery checkpoint
  saves successful messages, questions, correction events and approvals.
  Older cases show only available history. The transcript stays out of
  activity logs and planning input. Protect the SQLite directory as case data.
- The composer keeps unsent text, a draft ID and failed filenames in this
  tab's session storage. Closing the tab can lose the draft. Retry a failed
  attachment in place or reselect it after refreshing. Identical files reuse
  the index. Rename a changed file to avoid overwriting a source.
- **Start discovery** and **Send reply** require external authorization.
  Gemini may receive up to three local excerpts with source metadata when
  attachments are present. A short document can fit in full. Uploading
  alone does not call Gemini or generate embeddings.

### Customer evidence and case simulations

Customer retrieval ranks interview sections, continued appendix pages, survey
responses and dedicated feedback files before theme extraction. It skips
competition rules, financial instructions and engineering statistics. The
original document, page and chunk stay linked. Extraction is heuristic and the
five-passage limit can omit relevant context. Check the cited excerpts.

For an older completed case, open **Evidence → Refresh customer evidence locally**
and confirm. This applies only to a dedicated, approved local retrieval and its
Customer Insights task on the same index revision. The server appends a workflow
checkpoint and marks earlier decisions stale. It retains the original checkpoint,
confirmed numbers and calculations. Opening a case never refreshes it.

**Decision brief → Case simulation** is optional for simulated build and launch
cases. Confirm that the reviewed costs come from the supplied packet. The choice
applies to one comparison or synthesis request. Only confirmed, source-linked
paired costs, their checked sums and recomputed launch scenarios can support
a conditional scenario ranking.
A sum assumes the pilot passes. It does not predict returns. Simulated testimony
can inform qualitative trade-offs only. No simulation is upgraded to verified
evidence. Ordinary mode retains strict scoring. Gemini synthesis and feedback
transfer always need separate authorization.

### From case approval to a decision

1. Attach PDF, TXT or Markdown files in the conversation before brief approval.
   The private case index takes priority over a selected company's workspace.
   Without attachments, a linked case uses the company snapshot's workspace.
   The Knowledge Base remains available for inspection. Changing indexed
   content can invalidate linked workflows.
2. Review or edit the brief inline. **Approve and authorize planning** locks
   the brief and requests a plan with the saved preferences and any company
   background. **Approve brief only** saves locally and defers planning.
   No specialist executes at this stage. Reopening never triggers paid work.
3. Review the proposed investigation in the conversation. The approval card
   discloses external queries and lists unsupported branches. Approving a reduced
   plan explicitly rejects the listed exclusions in the same versioned review.
   If nothing is executable, review the missing inputs before proceeding.
   Investigation plan retains advanced revision and local rebuild controls.
   Confirm cited figures against the excerpt and units or decline them.
   For build and launch comparisons, one retrieval per feature supplies both
   costs. Check the feature, column and dollars for each separately. For
   example, $2.4M expands to $2,400,000. Decline if either is unclear.
   Data sums the two cited amounts. Projections remain scenario inputs.
   A shared customer retrieval supplies interviews and demand signals to
   Customer Insights. Final synthesis stays separate from the eight tasks.
4. Inspect progress, gaps and evidence inline. Authorize Consultant synthesis
   separately. Feedback transfer and scenario comparisons require their own
   acknowledgments when applicable. The conversation shows the current saved
   Consultant decision with expandable references. The Decision brief view
   also offers local comparisons, history and optional specialist interpretation.
5. If a review conflicts or a request is interrupted, reload saved progress.
   Check the activity log before taking another action. Interrupted operations
   require human reconciliation. An expired evidence snapshot cannot be reused.

Run `npm run typecheck`, `npm test` and `npm run build` from `frontend/`.
The Node tests mock fetch. Run `node tests/contract.mjs` from the same folder
to exercise the TypeScript client against FastAPI TestClient with disposable
SQLite data, a fake provider and outbound connections blocked. This requires
the repo's existing Python test environment. After building, run
`node tests/preview.mjs` for a discovery-only browser fixture with fictional
data on port 5184. Visit `/sizes` to compare desktop and phone layouts.
Stop the fixture with Ctrl+C. The fixture has no upstream API connection.

For a full offline walkthrough after building, run
`.venv/bin/python -B -m tests.preview_discovery` in the repository root.
Open http://127.0.0.1:5199/workspace and attach Handover.pdf from the
temporary fixture directory printed by the command. The provider is mocked.
Document extraction, local retrieval, source review, calculations and storage
use the application code. The fixture delays retrieval for progress inspection
and fails the first Notes.txt upload to exercise retry. Stop with Ctrl+C.

## Dashboard integration and restart recovery

Use a single server process. The synchronous LangGraph saver in
`app/storage.py` uses Python SQLite, LangGraph's typed serializer, distinct
discovery and workflow namespaces, full checkpoints and pending writes.
It supports the operations these graphs use. No additional package is needed.
State shares the ignored `.sift-data/preferences.sqlite3` database with
configuration snapshots. Workspace documents stay in separate SQLite files.
Treat these local files as private, trusted application data.

| Dashboard operation | Read-only request | Important fields |
| --- | --- | --- |
| Previous cases | `GET /api/cases` | Array ordered by update time with case ID, title, status, version, workspace, linked workflow ID/status/version, latest decision ID, timestamps and recovery flags |
| Open discovery | `GET /api/cases/{id}` | Brief, outstanding questions, effective preferences and case version |
| Reopen proposal | `GET /api/cases/{id}/plan` | Original validated proposal, request ID and historical usage. Returns 404 before planning |
| Agent timeline | `GET /api/cases/{id}/activity` | Ordered events with IDs and timestamps, plus pending or interrupted operations |
| Resume task review | `GET /api/workflows/{id}` | Current task assignments, approvals, results, status and workflow version |
| View decisions | `GET /api/workflows/{id}/decisions` | Newest first. Each has decision ID, kind, creation time, stale flag and result. Local results are briefs. Reasoning results contain a brief and interpretations |

The proposal request ID becomes the workflow ID at workflow creation.
Decision IDs identify distinct saved results. Repeated cache hits leave the
original decision metadata intact. Use the activity timeline for later usage.
Workspace revision changes block access with HTTP 409. An expired research
source changes the evidence fingerprint, so history returns a stale marker
and null result. The case list contains navigation metadata only.

Send a unique UUID as the optional `Idempotency-Key` header on `POST /api/cases`.
Reuse that key and identical input only for recovery of the same submission.
Without a key, another POST creates another case. On reload, read saved
state before taking any action. Versioned answers, reviews, validated plans
and reasoning outputs are persisted. The service reserves operations before
external calls and review execution. Ambiguous in-flight operations after
a crash are flagged as interrupted and blocked from automatic replay. They
need human reconciliation. This does not guarantee exactly-once execution
by a remote provider. No automatic recovery worker or retry loop runs.

The workspace checks activity on open and after updates. Approved cases
poll while workflow requests are pending. Activity displays recorded
agent, task, stage, outcome, elapsed time, token usage, cache and tool data
where available. The server exposes start events for specialist execution,
review actions and final outcomes. A pending operation can be interrupted,
so check its status before displaying an active agent. The 3D office uses saved activity to display agent states.
Movement is illustrative. V1 polls for updates rather than streaming events.

## Start here — Case Discovery and approval

This replaces raw case submission to the two planning endpoints. Use one
trusted local reviewer and a single server process. See `/docs` for the
request schemas. Each response returns the current version. Case versions
and workflow task versions are separate.

1. Send the description to `POST /api/cases`. Include strategy instructions
   in the same input. The Consultant returns a draft without proposing tasks.

   ```json
   {
     "case": "Help rotating shift workers avoid missed starts. Prioritize retention, use RICE and keep the brief concise.",
     "constraints": ["Preserve urgent alerts"]
   }
   ```

2. Read `case_id`, `version`, `status`, `brief`, `questions` and
   `effective_preferences`. Use `GET /api/cases/{case_id}` to resume.
   A `clarifying` case offers up to three questions and provisional fallback
   assumptions. A `review` case is ready for inspection. Check the problem,
   primary and secondary objectives, constraints, success criteria, evidence
   inventory, gaps, assumptions and strategy. Reported evidence is context
   only. Users must still approve retrieval or analysis to establish support.
3. Send a conversational reply to `POST /api/cases/{case_id}/answers`, e.g.
   `{"version":1,"answer":"Focus on night staff. We have a survey but no attendance history."}`.
   Each description or reply uses one structured Consultant generation.
   The graph carries the current brief and question history, excluding raw chat.
   Exact repeated questions become assumptions for review. A paraphrase can
   still recur. To correct locally, send `PUT /api/cases/{case_id}/brief` with
   the latest `version` and the entire corrected `brief`. This replaces the
   draft and clears outstanding questions. It grants no approval.
4. Send `POST /api/cases/{case_id}/approve` with
   `{"version":2,"approve":true,"accept_assumptions":true}` only after reviewing
   the displayed assumptions and fallbacks. Omit `accept_assumptions` when
   there are none. If `requires_numerical_review` is true, display the
   `review_flags` and require explicit acknowledgement before including
   `"confirm_numerical_review":true`. Otherwise approval returns HTTP 409
   with `error: numerical_review_required`. Approval freezes the brief.
   Start a new case to change it.
5. Send the approved reference to `POST /api/workflows` (optionally with
   `?workspace_id={workspace_id}`). Use the actual ID and approved version.

   ```json
   {"case_id":"02cc04b9-59ec-46ec-b60d-cf80c2ceb2f7","version":3}
   ```

   Optionally preview the plan first at `POST /api/consultant/plan` using the
   same body. Both routes reuse the first valid proposal for this case.
   Proposal usage describes its original generation. Reopening a workflow
   returns its current task state. It cannot reset approvals or change its
   workspace. A stale version or missing approval returns 409. The workflow
   pauses for **separate task review**. See the review examples below.
6. Review workflow tasks, then read the evidence and generate a local
   comparison or explicitly authorize optional reasoning. Render all user,
   document and model strings as untrusted plain text.

### Agent settings and reproducibility

Read `GET /api/preferences`. Replace a single agent's preferences using
`PUT /api/preferences/{agent}`. Supported names are `consultant`, `research`,
`customer_insights`, `document` and `data`. Send `{}` to reset that agent.

```json
{
  "methodology": "RICE",
  "response_style": "Concise",
  "strategic_priority": "Retention",
  "instructions": "Challenge assumptions about switching costs."
}
```

Core safeguards always apply. Under `brief.strategy`, agent-specific fields
override `general` fields, followed by saved settings and then default
behavior. The resolver snapshots saved preferences at case creation so
later edits affect new cases. Inspect and correct extracted instructions
before approval. Free-text interpretation remains model-dependent.

Planning receives relevant guidance for workstreams. Specialists receive
only their resolved preferences. Data and Document preferences guide task
design only. Python still owns arithmetic, retrieval bounds, scoring and
permissions. Methodology preferences guide analysis and cannot enable a
new scoring formula, tool, automatic execution or unsupported numerical data.
Uploaded evidence never enters the preference resolver.

SQLite stores preferences and frozen workflow configurations under
`.sift-data/preferences.sqlite3`. `GET /api/workflows/{workflow_id}/configuration`
returns the model, defaults version, effective settings, hashes and timestamp.
Per-agent hashes participate in reasoning cache keys. Avoid storing sensitive
content in preferences. They persist locally in plaintext and relevant
guidance is sent to the configured provider. Settings, snapshots and document
indexes survive restart, as do active cases, proposals, workflow checkpoints,
decision history and validated reasoning outputs. No server-side authentication or tenant isolation is
provided for this single-reviewer MVP.

## Milestone 4B — approved reasoning after investigations

The original review, local analysis and `/brief` paths remain independent.
To retain feedback outside the local topic list, set `retain_unmatched` to
true on the Customer Insights assignment before approving it. This only
preserves eligible inputs for later interpretation.

After reviews and verification finish, inspect the workflow and evidence.
Only with authorization to transmit the planning context and eligible
evidence to Gemini, submit `POST /api/workflows/{workflow_id}/reason`.
Example for version 9, with completed Research and Customer Insights tasks

```json
{
  "version": 9,
  "approve_evidence_synthesis": true,
  "specialist_tasks": ["t1", "t3"],
  "allow_feedback_transfer": true
}
```

- The Consultant receives the planning summary, evidence catalog (including
  excerpts and source identifiers) and specialist interpretations. An empty
  task list requests Consultant synthesis alone. Any completed Customer
  Insights task requires explicit feedback consent. Selected feedback tasks
  send eligible text, including notes and linked passages. Review and redact
  private inputs before authorizing. The flags are for a trusted local user.
- `app/reasoning.py` checks the finished LangGraph checkpoint, version and
  workspace revision. Its continuation runs up to three selected specialist
  calls and one Consultant call, sequentially, with no automatic retries.
  Only validated interpretations enter the next node. No search is repeated.
  With no uncontested qualifying evidence, Python skips the Consultant call.
- Research rates relevance and credibility and links conflicting snippets.
  A conflict also puts dependent measurements and calculations on hold.
  Customer Insights groups related statements, cites both sides and suggests
  hypotheses. Follow `feedback_references` to the input record or passage.
  Python counts unique supporting direct records, never individual people.
  For example, chimes waking a baby and bells interrupting naps might suggest
  quiet hours. That interpretation does not establish demand. Compatible
  requirements such as preserving urgent calls appear in `complementary_sources`
  and do not increase support counts. Genuine opposition remains a conflict.
  Inspect `strategy.deferred` for reasons to hold other themes. A feedback
  theme left unexplained appears in the brief's gaps.
- `strategy.options` contains proposals. Only `brief.recommendations` passed
  the local shortlist rules below. The Consultant estimates impact and
  feasibility. Python resolves references and calculates scores. Read
  `brief.text` alongside the evidence. Reviewers must still check relevance,
  omitted conflicts and interpretation. Judgments can mention dates, versions
  and planning labels. Numbered source labels such as “source zero” must
  match a unique structured citation ending in `.source0`. The workflow
  checks those citations against eligible evidence. Measurements and record
  counts still come from structured evidence. English text checks reject
  common quantitative claims but cannot prove a date or interpretation.
- `app/reasoning_contracts.py` defines the instructions and Pydantic contracts.
  Invalid output or provider failure stops the run with sanitized events.
  An in-memory cache holds up to 128 validated outputs, backed by SQLite.
  Keys include workflow, version, task, model, agent configuration, instructions
  and context digest. Freshness and references are checked on reuse.
- The workflow task view reports tool invocations and applicable local cache
  hits. Reasoning `events` report agent, task, outcome, duration, model calls,
  token metadata, cache hit and estimated cost. The outer `model_calls` counts
  this request. The nested brief reports zero for its local scoring step.
  The initial plan is logged separately. Optional `GEMINI_INPUT_USD_PER_MILLION`
  and `GEMINI_OUTPUT_USD_PER_MILLION` set flat token rates for the configured
  model. Estimates include reported thinking tokens. Missing rates or input
  and output counts yield null. Local hits cost zero. Estimates exclude
  external search fees, discounts and tiered pricing.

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
  qualifying counterevidence and unknown references put an option on hold.
  Set `counterevidence` to a list of opposing evidence IDs. The local rules
  cannot identify all semantic contradictions or verify a reviewer’s mapping.
- Scores use 3 × impact + 2 × feasibility (each estimated 1–5), plus 2 for
  limited or 4 for moderate confidence (directly cited human-verified number),
  plus up to 3 distinct sources. This fixed heuristic favors expected impact.
  It does not measure probability or expected revenue. Up to three options
  advance, ordered by readiness, descending score and then option ID.
- One option is enough. Each assessment has an outcome. The overall brief
  takes the leading option's outcome. `recommended` means the evidence supports
  proceeding to human review of the proposed action. A directly verified
  number or at least two distinct supporting sources can qualify.
  `conditional` flags limited corroboration, assumed calculation inputs,
  complementary requirements or unresolved secondary counterevidence.
  `insufficient_evidence` means no defensible option passed. These are
  heuristics. Check source independence and relevance before acting.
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
  `direct`, `note`, `assumption` or `simulation`. Assumptions and simulated
  records remain excluded from observed counts and scoring. New analyses
  group simulation excerpts in `simulated_themes`. A simulation label in a
  filename or chunk can flag the whole source, including derived calculations.
  Separate simulated interviews from factual financial files when possible.
  Existing completed tasks are never automatically reprocessed. Input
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
  Workflow checkpoints retain submitted records on disk. The local plaintext
  workspace cache retains source-linked excerpts, including excluded material.
  The cache key covers the full assignment, passages and analysis version.
  Workspace document changes clear cached findings. Changed JSON datasets
  get a new key. Old entries have no automatic expiry.
- Classification is heuristic. Negation, sarcasm, multi-topic sentences and
  missing context can produce errors. Review original sources. Unmatched text
  yields no theme. By default no supported theme returns `no_evidence`. This local step has no
  statistical sentiment estimate, LLM analysis, external feedback transfer,
  customer-count inference or autonomous decision-making.

## Milestone 3A — persistent local document evidence

Use a separate workspace for each private company or case. Only reuse a workspace
ID when the cases are allowed to share the entire corpus. IDs are randomly
generated. Keep them private. This is a trusted single-user local application,
with no login or multi-user access controls. Bind it to localhost only.

### Optional hybrid retrieval (Milestone 6A)

Upload stays local. In Knowledge Base, **Index next batch** authorizes one
Gemini request for up to 32 unique pending passages. The endpoint is
`POST /api/workspaces/{workspace_id}/embeddings` with the displayed integer
`revision` and `approve_document_transfer: true`. Repeat explicitly for large
indexes. Only authorize a workspace whose entire contents can be shared.
The server uses the existing Gemini key and the [Gemini Embedding 2
search prefixes](https://ai.google.dev/gemini-api/docs/embeddings#task-types).
Document and query vectors occupy separate namespaces in workspace SQLite.
The profile in `app/embeddings.py` pins the model, 768 dimensions and prefix
version. Changing it requires explicit reindexing. No vectors are shared
across workspaces. The original FTS5 tables and passage IDs remain intact.

Enable `hybrid: true` on a document assignment to authorize embedding
its query on execution. A complete index is required. The local scan keeps
up to 50 cosine neighbors at or above 0.55, a heuristic relevance filter.
Reciprocal rank fusion adds 1/(60 + rank) across BM25 and semantic lists,
prioritizing exact phrases and breaking ties in keyword order. Identical
passage text is returned once. Semantic similarity does not verify claims.
A cached query vector survives a result-limit change. Changing documents
clears query and result caches and prunes unused passage vectors.
The scan is linear and intended for modest local collections.

The UI reports the actual search mode, incomplete indexing and sanitized
failure reasons. Incomplete or failed semantic retrieval uses keywords.
No paid operation retries automatically. Usage tracks attempts, input counts
and failures separately for documents and queries. Token totals are unknown
when the SDK supplies no counts. Embeddings and cached content are sensitive
local data. Verification used mocked vectors and intercepted SDK transport,
so the threshold and provider behavior still need live evaluation.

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
`.sift-data/`. Keyword retrieval requires no separate server or cloud index.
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
verification decisions. Local upload and keyword retrieval make no model calls.
The original Consultant call is still required to start a workflow.

Adding, replacing or removing a name clears the workspace retrieval cache
transactionally and advances the revision. An identical same-name upload leaves
the revision unchanged. Workflows bound to an older revision return HTTP 409
on inspection or resume to prevent stale evidence reuse. Recreate them only
with authorization for any new planning calls. If index settings change,
create a new workspace and upload the originals. Document storage persists
across restarts, including the associated review checkpoints.

### Approved document to calculation example

Upload a fictional report containing “Annual benefit USD 150.” Start a case
using `POST /api/workflows?workspace_id={workspace_id}` with the approved case
reference. Planning does not read workspace documents. The workflow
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
  or table reconstruction. Keyword-only retrieval may miss synonyms.
- File contents and excerpts are untrusted data. No embedded instructions,
  links or scripts are run. Parsing is local and not isolated in a separate
  security sandbox. File limits do not guarantee a bound on PDF decompression.
- Databases and cached excerpts are plaintext. Deletion invalidates application
  access. Old checkpoints, decisions and cached results can retain copies
  on disk indefinitely. There is no automatic purge, backup or cross-workspace reuse.

## Milestone 2B — research and calculations

The [V1.1 PRD](Multi_Agent_Decision_Platform_PRD_v1.md) separates planning,
human approval and specialist execution. The original planning endpoint remains
available. Use the workflow endpoint instead of calling both for the same case.

1. `POST /api/workflows` accepts the same approved reference as the planning
   endpoint. On a cache miss it makes one Consultant call, validates the plan and records usage
   through the existing handler. A provider or validation failure creates no
   workflow. Live planning requires approval.
2. `app/workflow.py` turns each workstream into a numbered proposal (`t1`–`t8`).
   LangGraph pauses at a human review interrupt using a SQLite checkpoint
   keyed by the returned workflow ID. Keep the initial proposal for its full
   context. `GET /api/workflows/{workflow_id}` returns the current version,
   review status and tasks without calling Gemini.
3. `POST /api/workflows/{workflow_id}/review` accepts one decision at the
   current version. A revision remains pending and requires a separate approval.
   Approval and rejection are final for that task. Stale or conflicting reviews
   return 409, malformed assignments 422 and unknown workflows 404.
4. After all reviews, a single LangGraph node dispatches up to two approved
   tasks at a time. Independent work can finish in any order. Each worker owns
   a private task copy. The coordinator merges by ID in proposal order and
   checkpoints the batch. Only one search runs at once within the shared budget.
   Gemini generation is separately serialized across provider instances.
5. A failed prerequisite skips dependent work. Calculations using a document
   or search measurement wait for human verification. After verification only
   outstanding calculations run. Other completed work is never dispatched again.
   No review, calculation or status lookup calls an LLM.

Run one backend process. The workflow lock serializes reviews and the SQLite
reservation is committed before dispatch. Task events persist individually,
but a crash before the batch checkpoint can leave events without usable results.
An interrupted review remains reserved. Reopening or repeating a request
does not replay uncertain work. Inspect saved activity before starting anew.

**Assignment boundary.** The Consultant proposes structured operations.
Python maps those operations to constrained assignments using earlier task IDs.
Legacy plans and unsupported assignments remain `review_only`. The review
endpoint accepts `approve_plan` with the exact version, ordered `task_ids`
of all proposed and approved tasks, and explicit `search_ids` and
`embedding_ids` lists. The server validates the entire batch before execution.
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
Multiply and subtract take two inputs in order. Scalar results are stored as
floating-point values. Calculations consume zero model tokens.

#### Probability-weighted launch comparison

For two to six alternatives, the Consultant can propose one assignment such as
`{"operation":"expected_net_arr","alternatives":["Option A","Option B"]}`.
This compiles to one local document retrieval and one Data task. The source
must contain a complete Table C1-style USD matrix in one passage, with matching
names, build and launch costs, pilot and conditional target probabilities,
hit and miss ARR, and the two-year horizon. Missing or ambiguous figures block
the result. A reviewer checks the table, units and assumptions in the conversation.
The versioned `confirm_scenario` action binds approval to the displayed evidence
fingerprint. Declining skips the comparison. Each result links to the original
column and passage, plus matching payoff terms when retrieved from the same file.

For build B, conditional launch cost L, pilot pass probability p, target hit
probability q given launch, and hit and miss added ARR H and M, the model uses
decimal arithmetic. A failed pilot incurs B alone and earns zero. After a pass,
launch occurs once and the hit and miss outcomes are exhaustive.

- Expected added ARR two years after launch is `p × (q × H + (1 − q) × M)`.
- Expected cost is `B + p × L`. Spend on the success branch is `B + L`.
- Modeled net-ARR proxy is expected added ARR less expected cost.

The proxy compares an annual revenue level with one-time spending. It cannot
establish profit, cumulative cash flow, ROI or NPV. Thresholds vary one probability
at a time against the highest other proxy, holding other inputs fixed. Strategic
priorities, timing and downside risk require separate judgment. Scenario evidence
stays unverified in ordinary mode. Other table layouts and payoff conventions need
independent review.

Run locally with one process and a trusted reviewer. There is no identity or
multi-user authorization layer. Keep workflow IDs private. Checkpoints retain
task data across restarts without automatic expiry.
Tracing is disabled for graph calls. The workspace preserves separate
brief approval, specialist reviews, measurement checks and synthesis consent.
There is no A2A protocol. Offline tests use fake providers.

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

1. A client submits a case and optional constraints to `POST /api/cases`.
2. FastAPI validates the request. Cases must contain 20–20,000 characters after
   trimming whitespace. Up to 20 constraints are allowed, each 1–1,000 characters.
   Unknown fields are rejected.
3. After discovery and explicit approval, `POST /api/consultant/plan` sends
   the reviewed brief and resolved planning guidance to Gemini on a cache miss.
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
| `app/discovery.py` | Versioned brief review and clarification checkpoints |
| `app/preferences.py` | Preference resolution, local settings and workflow snapshots |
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

The application loads Gemini settings for discovery, planning and reasoning routes. `/health` does
not read configuration or contact Gemini. No actual key is required by the tests.

### Installation and compatibility status

Development uses Python 3.12.16 with SQLite FTS5. See
[requirements.txt](../requirements.txt) for direct dependency versions.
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
Dependency changes and live requests need separate approval. See [AGENTS.md](../AGENTS.md)
for development boundaries. The frontend uses package-lock.json. Python dependencies use requirements files.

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

Example request body for `POST /api/cases`:

```json
{
  "case": "A regional retailer wants to assess whether to expand local delivery. Demand and unit economics are currently uncertain.",
  "constraints": ["Propose a four-week assessment", "Use existing internal data where possible"]
}
```

Submitting a valid discovery request sends the case and constraints to Gemini and
may incur charges. It requires separate permission during assisted development.
Avoid submitting confidential data without authorization.

The discovery response contains the draft for review. A subsequent approved
planning response contains `request_id`, `status: "proposed"`, `plan` and
`usage`. Neither endpoint executes investigations.

### Numerical review and diagnostics

Discovery screens generated brief statements and clarification fallbacks.
For example, a suggested 10% attendance baseline without user support becomes
an evidence gap. Flags identify the original field, reason and action.
`removed` means the figure was withheld. `review` means the user supplied
or edited a statement that needs confirmation. Neither action establishes
verified evidence. Check the revised draft before approval. The check uses
text patterns and exact statement matching, so even a paraphrased target
can require manual correction.

### Errors and usage tracking

| HTTP status | Meaning |
| --- | --- |
| 422 | Invalid request; input values are not echoed |
| 503 | Missing/invalid server configuration or unavailable usage log |
| 502 | Provider failure or invalid structured output |

For invalid reasoning output, use the failing event's `validation_path`
and `validation_reason` when present. For example, `options[0].risk` with
`percentage` indicates a percentage in qualitative risk text. These
diagnostics omit the rejected text. Keep measurements in validated evidence
fields and use linked source IDs for qualitative claims.

The provider has a 30-second HTTP timeout, one attempt, and an 8,192 output-token
limit. The application does not retry provider failures or invalid plans.
Truncated or blocked responses are rejected if they do not form a valid plan.
These limits are not a monetary budget or a total-request deadline.

New usage is appended to `.sift-data/logs/usage.jsonl`. Earlier logs are left
untouched. Each entry contains timestamp, request
ID, agent, provider, model, outcome, elapsed milliseconds, and input, output,
thought, and total token counts when supplied by the provider. Missing metadata
is `null`, never an invented zero. Token categories may not sum to the reported
total. Optional flat-rate estimates do not enforce a monetary spending budget.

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

Tests include discovery through a single supported recommendation using the
installed Gemini SDK with intercepted HTTP responses. They also cover the
brief approval gate, assumption acceptance, case overrides, persistent
snapshots, cache reuse, complementary and conflicting feedback, deferred
themes, input bounds, proposed plans, invalid output, safe provider errors,
missing configuration, explicit model selection, retry settings, unknown token
counts, log failures, and exclusion of sensitive payloads from responses/logs.
They mock providers or intercept the SDK transport, use fake settings, and do
not contact Gemini. Temporary test logs are created and removed inside this
repository. Python may also create ignored bytecode caches inside the project.

Offline tests cannot establish live Gemini compatibility, model availability,
credentials, actual billing, or plan quality. Any further live check requires
explicit approval and a non-sensitive case.
