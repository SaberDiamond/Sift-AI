# Sift AI

**[Visit the website](https://saberdiamond.github.io/Sift-AI/) · [Try the interactive demo](https://saberdiamond.github.io/Sift-AI/demo/) · [Run locally](#run-locally)**

Sift AI helps a product manager decide which initiative to investigate or pilot. A persistent Consultant conversation brings together customer feedback, company documents and financial assumptions. The reviewer can trace a recommendation back to the passages and calculations behind it.

**V1 is a working local prototype for one reviewer.** One controlled Gemini synthesis produced a validated Decision Brief that persisted in an isolated copy of a completed investigation. This verifies one case, with broader model reliability still unproven.

![Agent Office with the Consultant at the meeting table and four specialist stations](pages/assets/01-agent-office.jpg)

The images and [74-second video](pages/assets/demo.mp4) use a fictional pilot decision and scripted AI responses. The application renders actual workflow state. The public demo runs in the browser with scripted responses and local scenario arithmetic. It does not call Gemini or run the specialist workflow.

## From a question to a decision

1. **Describe the decision.** Attach a PDF, Markdown or text file. The Consultant asks focused questions and drafts a Case Brief for review.
2. **Approve the investigation.** Review the proposed work, missing inputs and external processing. Documents, Customer Insights, Research and Data run only when authorized.
3. **Check the evidence.** Open source passages, confirm financial inputs and follow actual task progress in the workspace or 3D office.
4. **Review the Decision Brief.** Compare trade-offs, risks, assumptions and next steps. Return to the saved conversation to inspect the evidence again.

![The Consultant asks whether to prioritize growth or limit upfront spending](pages/assets/03-consultant.jpg)

For example, a pilot may have a low build cost but an expensive launch. The Data Agent weights conditional launch spending by the probability of passing the pilot. The Consultant can weigh that exposure against customer needs and strategic fit. A modeled net-ARR proxy is a scenario comparison only. It cannot establish profitability.

![Data Agent comparing modeled net ARR, costs and sensitivity across three simulated pilots](pages/assets/06-financial-comparison.jpg)

![Saved conditional Decision Brief with a source-linked calculation and execution risk](pages/assets/07-decision-brief.jpg)

If Gemini is unavailable or the Consultant response fails validation, the authorized workflow saves an **inconclusive local evidence summary** with checked results and citations. It makes no recommendation and performs no automatic retry. The reviewer retains the final decision.

## Architecture

| Component | Responsibility |
| --- | --- |
| React, TypeScript, Vite and Tailwind CSS | Consultant conversation, approval cards, evidence and decision history |
| Three.js and React Three Fiber | Interactive office reflecting workflow activity |
| FastAPI, Pydantic and LangGraph | Validated requests, human checkpoints and up to two independent specialists at once |
| SQLite, FTS5 and pypdf | Case recovery, document extraction, scoped retrieval and caches |
| Gemini and optional Brave Search | Strategic reasoning, optional semantic retrieval and external research |
| Python Data Agent | Deterministic calculations and source-linked scenario comparisons |

See the [implementation notes](docs/implementation.md) for API examples and safeguards. The [product brief](docs/Multi_Agent_Decision_Platform_PRD_v1.md) includes longer-term goals.

## Run locally

**Website only.** Serve the self-contained `pages/` directory with `python3 -m http.server 8080 --bind 127.0.0.1 --directory pages`. Open the [local site](http://127.0.0.1:8080/) or [guided demo](http://127.0.0.1:8080/demo/). No build, backend or key is required. GitHub Actions publishes only this directory to GitHub Pages.

**Full application.** Use Python 3.12 with SQLite FTS5, Node.js and npm. The frontend was tested with Node 26.11.1. From a fresh checkout, install the pinned project dependencies.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --no-cache-dir -r requirements-dev.txt
(cd frontend && npm ci --ignore-scripts --cache .npm)
```

### Try the offline demo first

No API key is needed for this preview. It uses isolated temporary storage and blocks outbound provider connections.

```sh
(cd frontend && npm run build)
.venv/bin/python -m tests.preview_release
```

Open the two local links printed in the terminal. Both fictional investigations are complete. Select **Case simulation**, authorize synthesis and refresh each case.

| Demo | What to inspect |
| --- | --- |
| Atlas, Beacon and Cedar Lane | A scripted conditional comparison with cited financial results |
| Willow, Birch and Elm | A simulated 503 outage and a saved local summary without a winner |

Stop the preview with Ctrl+C to discard its temporary cases.

### Run the regular application

Create a root `.env` from `.env.example` only if you have no existing configuration. Keep secrets out of the frontend and Git.

| Backend variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Credentials and a model supporting structured output |
| `GEMINI_INPUT_USD_PER_MILLION`, `GEMINI_OUTPUT_USD_PER_MILLION` | Optional token cost estimates |
| `SIFT_SEARCH_PROVIDER=brave`, `BRAVE_SEARCH_API_KEY` | Optional authorized web research |

Start one backend process and run Vite in a second terminal.

```sh
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```sh
cd frontend
npm run dev
```

Open the address Vite prints, normally [localhost](http://127.0.0.1:5173). Keep both servers on loopback. The local API checks the host and browser origin but has no user authentication. Do not expose it to a network. See the [local request rules](docs/implementation.md#local-request-rules) for API clients. Keep `.sift-data/`, logs, uploads and unreviewed screenshots private. Authorized external calls may transmit excerpts and consume quota.

## Offline checks

```sh
.venv/bin/python -B -m unittest discover -s tests
cd frontend
npm test
node tests/contract.mjs
npm run typecheck
npm run build
```

The [release tests](tests/test_release.py) exercise intake, clarification, approvals, retrieval, arithmetic, rejected responses, persistence and replay using the real application with a scripted provider.

## Verification and limits

- Discovery, planning and individual specialist reasoning have passed live checks. Previous live synthesis attempts encountered provider unavailability and rejected responses. The current contract succeeded once live. The fallback has offline coverage. Live Brave Search remains unverified.
- Source links establish provenance. Reviewers still need to judge relevance, assumptions and the quality of model reasoning. Simulations cannot validate real customer demand.
- Future work includes more live evaluations, additional document layouts and smaller frontend bundles. Shared deployment would need authentication and stronger isolation.
