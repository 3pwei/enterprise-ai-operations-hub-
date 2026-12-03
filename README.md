# Enterprise AI Operations Hub

A simulated manufacturing operations dashboard, procurement workflow, and knowledge assistant. Data, ERP, EIP, and Knowledge MCP tools run as stdio subprocesses; FastAPI checks credentials, mints short-lived signed MCP capabilities, and records tool calls in PostgreSQL. Mock Mode is deterministic and requires no paid LLM. With an API key, the Agents SDK identifies the requested operations and selects MCP tools from the plan authorized by the backend. The agent can request a user-authorized procurement draft. The workflow calculates the gap and a manager confirms submission. All ERP and EIP records are simulated.

## Run locally (developer setup)

The developer and public simulation configurations run separately. These steps start the developer demo on your computer.

1. `cp .env.example .env`. Replace all three `replace-with-...` secrets with independent random strings (minimum 24 characters for demo tokens; 32 for the signing key). Leave `OPENAI_API_KEY=` blank for Mock Mode.
2. Run `docker compose up --build --wait` to start the database, API, and UI locally.
3. Paste the `DEMO_ANALYST_TOKEN` or `DEMO_MANAGER_TOKEN` value from `.env` into the UI login field. Try “本月生產良率與品質異常”, “查詢 P-100 庫存”, “銷售營收”, or “簽核 1” with the manager token. Mock chat shows the selected tools and synthetic outputs.
4. In Workflow Console, enter “請評估採購 P-300”. Inventory 4, reorder point 20, and no unfulfilled orders yield a draft for 16 units. Sign in with the manager token, refresh, inspect the draft, click **人工確認並提交**, then **查詢 EIP 簽核**. The simulated EIP status is `pending`, not an approval. P-100 has an existing pending purchase of 50, so its calculated gap is zero.
   As manager, edit P-300 inventory to 10 in **模擬資料與採購規則**. The old 16-unit draft becomes stale; a new draft calculates 10. Preview the safety-stock template with 5 units, publish a new rule version, and create a new draft for 15. The original snapshot and rule ID remain in its event history.
5. Open **企業知識問答**, choose **請購單需要填哪些欄位？**, and expand the SOP citation and MCP trace. The developer analyst and manager can compare department access using the [RAG demo](docs/rag.md#reproduce-the-demo).
6. `docker compose down` when done. Add `-v` only if you intend to remove the database volume.

For a local development run, use Python 3.12 and Node 22.12 or a newer Node 22 release: `python -m venv .venv && .venv/bin/pip install -e '.[dev]'`, export the variables from `.env`, set `DATABASE_URL=sqlite:///./hub.db` for a local demo, run `.venv/bin/uvicorn backend.api:app --reload`; then `cd frontend && npm ci && npm run dev`. Docker Compose uses PostgreSQL. SQLite is supported for isolated local tests.

## Logical architecture

```mermaid
flowchart TD
  UI[React console] --> API[FastAPI and role checks]
  API --> Agent[Agents SDK or labelled Mock Mode]
  Agent --> Data[Data MCP]
  Agent --> ERP[ERP MCP]
  Agent --> EIP[EIP MCP]
  Agent --> KMCP[Knowledge MCP]
  Agent --> WF
  Data & ERP & EIP --> DB[(PostgreSQL: simulated records and audit)]
  API --> Knowledge[Knowledge Agent]
  Knowledge --> KMCP
  KMCP --> DB
  API --> WF[Durable procurement workflow]
  WF --> ERP
  WF --> EIP
  WF --> DB
  API --> Catalog[Versioned rule and mock ERP edits]
  Catalog --> DB
```

Each MCP server runs as a stdio subprocess (`python -m backend.mcp_servers.data`, `.erp`, `.eip`, `.knowledge`). The API calls them through the official MCP client. A single backend function computes the procurement gap for both draft and confirmation. Every draft stores a product revision and immutable rule ID; changes reject stale confirmations. The seeded enterprise records are synthetic.

## Security boundaries and limitations

- The bearer tokens are demo credentials configured by the operator. UI keeps the token only in React memory and sends it to the API; server signs a 120-second capability for MCP calls. MCP tools verify signature, active user, role, inputs, and log calls. Approval status is manager-only. Purchase submission is a separate, manager-only API transaction after explicit human confirmation; the LLM can queue a scoped draft for the server workflow through a bounded tool.
- The developer Compose setup uses shared demo bearer tokens; **do not publish its ports**. The separate `deploy/compose.yaml` uses cookie-bound 24-hour visitor workspaces, isolated products/orders/rules/workflows, disabled shared tokens and operational chat, shared-document knowledge Q&A, bounded per-workspace operations, and only exposes HTTPS through Caddy. Visitors can switch simulated roles in their own workspace; this is not enterprise authentication. Public operation still requires origin-side protection against session creation floods, external backups, monitoring, and a hosting/security review.
- See the [Operations Agent demo](docs/agent.md) for authorized drafts, execution records and the 30-case offline evaluation.

See [workflow design and demo](docs/workflow.md), [architecture](docs/architecture.md), [RAG design and fixed evaluation](docs/rag.md), and [deployment plan](docs/deployment.md).

## Verification

- **Live LLM.** The post-PR #9 Lightsail run passed 20 of 20 fixed cases with 100% tool accuracy using `gpt-4o-mini` and the real OpenAI API. It used isolated SQLite, synthetic ERP/EIP records and real stdio MCP subprocesses. The [Phase 06B verification report](docs/live-agent-verification.md) records the metrics, scope and pending production deployment checks.
- **Offline tests.** Run `pytest -q && ruff check backend tests && mypy backend --follow-imports=silent` for backend checks. Run `cd frontend && npm run build && npx playwright install chromium && npm run test:e2e` for the frontend. Scripted model and Mock Mode tests require no paid LLM. Local Playwright needs a browser installation and a compatible desktop environment.
- **CI.** GitHub Actions runs the developer Compose browser workflow, the isolated public Compose flow with two browser visitors, and the knowledge evaluation suite against PostgreSQL/pgvector.

To try the [public demo](https://ai.milespapa.com/operations/), choose **開始模擬**, create a P-300 draft, and switch to the simulated manager to confirm it. Choose **知識問答** for cited SOP excerpts and expand the RAG/MCP trace to see the retrieval strategy.

The [deployment topology](docs/architecture.md#deployment-topology) shows where the public gateway, API, database and private Embedding provider run. The [Phase 08B acceptance report](docs/final-acceptance-report.md), [changelog](CHANGELOG.md) and [v1.0.0 release notes draft](docs/release-notes-v1.0.0.md) track the release gates. See [API and MCP contracts](docs/contracts.md) for the developer interfaces.
