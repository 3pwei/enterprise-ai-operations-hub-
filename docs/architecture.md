# Enterprise AI Operations Hub architecture

## Logical architecture

```mermaid
flowchart TD
  Browser[Browser] --> API[FastAPI and role checks]
  API --> Agent[Developer Operations Agent]
  Agent --> Tools[Data, ERP, EIP and Knowledge MCP]
  Tools --> DB
  API --> Knowledge[Knowledge Agent]
  Knowledge --> KMCP[Knowledge MCP over stdio]
  KMCP --> Retrieval[Keyword and vector retrieval]
  Retrieval --> DB
  API --> Workflow[Durable workflow and rule service]
  Workflow --> MCP[ERP and EIP MCP over stdio]
  Workflow --> DB[(Private PostgreSQL volume)]
  MCP --> DB
```

- The public gateway exposes only HTTP/HTTPS for TLS and redirects. The API, database, and MCP subprocesses stay on the Docker private network. The frontend is built once and served as static files; the developer-only Vite server is not used in deployment.
- Knowledge documents, vector chunks and lookup audit records, synthetic ERP product/order records, visitor workspaces, versioned rules, before/after change history, task states, tool events, and pending EIP approvals are stored in PostgreSQL on the server volume, never on a visitor's computer or in GitHub. Back up the volume to separate storage before running a public instance.
- The API holds the signed HttpOnly SameSite cookie and maps it to one isolated workspace. The public mode never accepts the developer bearer tokens. The browser can switch between simulated analyst and manager in *its own* workspace. This is an educational role simulation, not proof of an enterprise identity provider.
- MCP tools verify a signed 120-second capability and resolve a public SKU inside that workspace. They cannot read another workspace's orders or EIP approvals. Chat and aggregate dashboard endpoints are disabled in public mode so global seeded analytics cannot leak between workspaces.
- A rule is an immutable published version selecting one of two bounded, audited templates. Admins cannot submit arbitrary Python or SQL. Each draft records the product revision and rule version; confirmation rechecks both and calculates the quantity again inside a transaction. Duplicate confirmation returns the same submitted identifiers.
- Expired 24-hour sessions are removed in bounded batches when new sessions start. Quotas limit products, orders, rules and workflows per workspace; the server also caps active workspaces. Add edge request throttling and monitoring before inviting broad public traffic.

The deterministic procurement path calls real MCP tools but the Data/Procurement labels are workflow stages rather than separately executing LLM agents. Independent long-running HTTP MCP containers from PR #3 remain optional and are not required for this deployment.

## Knowledge route

The dedicated Knowledge Agent handles Mock Mode policy questions and explicit knowledge requests through a read-only Knowledge MCP subprocess. Developer LLM chat can call the same MCP tool through the Operations Agent. Knowledge MCP verifies the capability and filters current, authorized corpus rows before scoring. PostgreSQL uses pgvector and isolated SQLite runs score vectors locally. The dedicated route can use OpenAI to select eligible passages in developer mode. The server builds that route's answer and citations from the same excerpts. Public sessions can search the shared synthetic corpus in Mock Mode. See the [RAG design](rag.md) for versioning, retrieval scoring, and the permissions matrix.

## Developer LLM orchestration

Developer chat uses the Agents SDK with the real OpenAI API when configured with an API key. A tool-free model turn identifies the requested operations. The backend authorizes the plan using the authenticated role, offers only its approved tools for multi-step execution, and checks the plan again at dispatch. A restricted EIP approval plan for an analyst returns `access_denied` before any tool call. The MCP handlers independently verify the signed capability against the active database user and enforce tool permissions. ERP and EIP records are synthetic. An explicitly authorized draft request passes to the deterministic workflow after inventory and SOP evidence are present. The workflow calculates the quantity and a manager separately confirms submission. The server persists a bounded, owner-scoped execution summary and returns a run ID, citations, and any draft result. See the [Operations Agent demo](agent.md).

The Phase 06B Lightsail evaluator passed 20 of 20 cases against the real OpenAI API with `gpt-4o-mini`. It enters orchestration through `respond()`, seeds a temporary SQLite database, and uses actual stdio MCP subprocesses and the draft workflow. It reserves a worst-case charge and token count before each request and reconciles provider-reported usage. Offline tests exercise the budget gate with a test transport. CI separately checks developer and public Compose with PostgreSQL/pgvector. The public deployment uses Caddy, PostgreSQL and cookie-bound visitor workspaces in Mock Mode and disables operational chat. See [Live Agent verification](live-agent-verification.md) for the run results and outstanding deployment checks.

## Deployment topology

```mermaid
flowchart TD
  Visitor[Visitor browser] --> Caddy
  subgraph Lightsail[AWS Lightsail host]
    Caddy[Caddy web container] --> API[FastAPI container]
    Caddy --> Assets[Built React assets served by Caddy]
    API --> MCP[MCP subprocesses inside API container]
    MCP --> DB[(PostgreSQL 16 and pgvector)]
    MCP --> E5[Private E5 container]
    DB --> Volume[(Persistent Docker volume)]
    E5 --> Model[Read-only ONNX model files]
  end
```

Public HTTP/HTTPS terminates at Caddy. Caddy serves static files under `/operations/` and proxies its API requests. Docker networking connects the API, database and optional E5 service. Each MCP tool runs in the API container as a stdio subprocess. PostgreSQL stores the synthetic records, workspace state, lookups, citations' source paragraphs and vectors. The optional E5 service accepts OpenAI-compatible embedding requests on the private network. The repository ships its Dockerfile and a separate smoke probe. The operator applies the provider and model paths in a host-local Compose configuration. See the [acceptance report](final-acceptance-report.md) for the observed public behavior and remaining host checks.

## Future roadmap

Close the current retrieval, Live Eval and recovery gates before publishing v1.0.0. If the demo later becomes an internal application, plan integration with enterprise systems and identity, review tenant boundaries and retention, and benchmark corpus scale and availability requirements separately.
