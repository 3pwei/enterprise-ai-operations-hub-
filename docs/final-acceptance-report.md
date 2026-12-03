# Phase 08B final acceptance report

**Release gate: blocked.** Evidence reviewed and collected on 2026-12-03 (Asia/Taipei). GitHub baseline: `e47f87f53b0c2642599d29368c3b2532f33d2661` (`master`, [PR #17](https://github.com/3pwei/enterprise-ai-operations-hub-/pull/17)). No existing tags or GitHub Releases were returned at the start of review. The deployed OCI revision remains unverified from the host. The evidence below covers simulated enterprise data.

## Phase status

| Phase | Merged scope | Acceptance evidence and gap |
| --- | --- | --- |
| 00–03 | PR #1: API, dashboard, data model, MCP and demo | Local backend and browser regression passed. |
| 04 | PR #2: durable workflow with human confirmation | Sandbox tests passed for authorization, retries, stale state and duplicate submission. |
| 05 | PRs #4 and #6: public workspaces, versioned rules, SOP retrieval and citations | Tests covered isolation, citations and filtering. Public API refused restricted documents. |
| 06 | PR #7: real LLM orchestration and authorized MCP dispatch | Scripted regression passed. Real LLM evidence is from the historical Phase 06B run. |
| 06B | PRs #8–10: Live Evals, approval routing RBAC and documentation | Historical after-fix result 20/20; fresh fixed and holdout Live Evals unavailable. |
| 07 | PR #11: public deployment and PostgreSQL migration; PRs #12–14: retrieval fixes | Live public routes passed. Current internal Docker, host capacity and recovery evidence pending. |
| 08 / 08A | PRs #15–17: hybrid pgvector retrieval, public embedding opt-in and private E5 provider | Live `hybrid+pgvector` confirmed. Current image revision, model files and DB dimension verification on the host pending. Holdout answer relevance gate open. |
| 08B | Holdout evaluation, dependency remediation and release documentation | Keep the release pending until the open gates below are resolved. |

## Tests by environment

| Evidence | Result | Scope |
| --- | --- | --- |
| Local backend | 138 passed, 2 skipped, 0 failed | SQLite and SDK test doubles where applicable. Includes real local stdio MCP, invalid inputs, ERP/EIP/Data/Knowledge tool boundaries, workflow recovery and controlled embedding timeout/fallback. Two PostgreSQL-parametrized cases require a dedicated pgvector DSN. |
| Baseline GitHub Actions | 4/4 jobs passed | Backend with PostgreSQL+pgvector and a controlled embedding service, frontend, developer Compose and public-demo Compose. These checks belong to [`e47f87f`](https://github.com/3pwei/enterprise-ai-operations-hub-/actions/runs/47036905917). |
| Local HTTP regression | 37/37 fixed knowledge cases and procurement smoke passed | Actual FastAPI and stdio MCP backed by temporary SQLite, including draft, analyst denial, manager submit, idempotency and EIP pending. |
| Local frontend | Build passed and 3/3 Playwright cases passed after Vite upgrade | Browser with intercepted API responses; covers login/chat UI, manager confirmation and authorized Agent draft display. |
| Live LLM, historical | 20/20 cases and 100% tool selection, `gpt-4o-mini` | Real OpenAI API + temporary SQLite + actual stdio MCP. P50 4.002 s, P95 8.394 s, estimated US$0.0035388. Earlier run 19/20 due to `approval-rbac`. After the fix that case denied access with zero tool calls. |
| Live LLM, current | Fixed suite 0/20 executed; holdout 0/4 executed | Both preflights returned `not_verified` (exit 77) without a credential and made zero billable calls. Current model accuracy, tool selection, ground truth markers and latency await a real run. The public site reports `agent_mode: mock`; private Live Eval is required for the LLM. |
| Production HTTPS and API | Landing, UI route and public config HTTP 200; HTTP → HTTPS and `/operations` redirects 308; unauthenticated knowledge 401 | TLS validation succeeded. Root and prefixed health/OpenAPI/docs routes and `/manufacturing/` returned the expected 404. New workspace cookie was Secure, HttpOnly, SameSite=Strict, path `/operations/`, with 86,400-second lifetime. |
| Production browser and RBAC | Knowledge citations and hybrid trace visible; P-300 draft of 16, manager confirmation and EIP `pending` passed | Independently, an analyst submit returned 403 and a second HTTPS workspace had an empty task list and received 404 reading the first workspace's draft. These exercises used synthetic data. The complete automated browser replay remains unverified. |

### Production retrieval and grounding

The Phase 08A cutover materials target `e47f87f`, `intfloat/multilingual-e5-small` and 384 dimensions. The cutover configuration sets minimum cosine similarity 0.836, a six-second provider timeout, and a limit of 0.75 vCPU and 768 MiB for the provider container. These are recorded settings. A supplied cutover log excerpt recorded nine existing 384-dimensional semantic vectors and a healthy Embedding container before the temporary API check. It also showed a successful hybrid probe on the candidate. The current public API provides independent evidence of pgvector hybrid queries. Internal image labels, weights checksum, vector table inventory, extension version and query/document dimensions require host access. The repository uses exact cosine scoring with 384-dimensional pgvector columns for the small corpus. There is no ANN HNSW or IVFFlat requirement.

A live replay of the [original 15 hybrid cases](../tests/fixtures/hybrid_knowledge_cases.json) returned HTTP success on all 15 queries. It had 6/10 correct first sources, 8/10 complete positives, 9/11 required passages, 9/22 correct citations and 5/5 correct abstentions. `approval-limit` and `physical-isolation` did not return their expected passages. Client round-trip P95 was 4,792 ms over these 15 cases. This live PostgreSQL run uses the deployed configuration. The historical SQLite benchmark used different similarity settings and is a separate reference.

The six questions in [the closure fixture](../tests/fixtures/closure_knowledge_cases.json) were scored against predefined expected paragraph IDs. Local legacy evaluation used SQLite. Public hybrid evaluation used one synthetic workspace and the existing Knowledge API. Public role policy was included in the expectations for the restricted case.

| Metric | Local legacy | Live public hybrid |
| --- | ---: | ---: |
| Correct first source on evidence-bearing questions | 1/3 | 3/3 |
| All required paragraphs in top four | 0/3 | 3/3 |
| Required paragraphs retrieved | 1/4 | 4/4 |
| Correct citations across all questions | 1/1 | 4/17 |
| Correct abstentions | 3/3 | 1/3 |
| HTTP results returned successfully | — | 6/6 |
| Answers reproduced their cited excerpts or the standard abstention | — | 6/6 |

| Holdout case | Observable result | Round trip |
| --- | --- | ---: |
| Payment mismatch | Found the payment pause rule, plus 3 unrelated paragraphs | 2,811 ms |
| Single vendor | Found the single-source documentation rule | 2,786 ms |
| Cross-document | Found both FEFO and defective-material isolation, plus 2 unrelated paragraphs | 2,867 ms |
| Ambiguous process | Returned 4 purchasing/quality paragraphs with no identified process | 2,818 ms |
| Unsupported credit-card reimbursement | Returned 4 unrelated paragraphs and marked the query answered | 2,705 ms |
| Restricted supplier procedure as public manager | No evidence; expected `keyword+pgvector` path with no eligible sources | 2,660 ms |

Twenty-four-hour workspace setup and role switch time are outside the query measurements. The observed query P95 was 2,867 ms by nearest rank over six samples. This is a client round trip. Source fidelity passed, but relevance and abstention failed for two questions. The [historical retrieval evaluation](rag.md#held-out-retrieval-evaluation) similarly reported one unsupported-query false positive. The two fixed-suite misses also need to be included in the regression gate. Keep both fixtures unchanged and validate any general improvement separately. No production fault was induced. Controlled timeout/fallback tests and the public filtered result cover different paths.

## Security and recovery

- Gitleaks scanned 50 reachable commits and the tracked tree. Four history detections and one tree detection matched loopback CI demo credentials. This scan did not cover Lightsail files or private logs.
- Python dependency scan found no known advisories among the resolved API runtime dependencies. This resolution represents the local environment. A separate scan of the E5 pins and their resolved dependency tree also returned no known advisories. Both scans cover local resolutions. The deployed image inventories and OS/runtime advisories remain unverified.
- Frontend `npm audit` found one high Vite entry and one moderate esbuild entry on the baseline. A targeted Vite upgrade to 7.x remediated both in the candidate dependency tree. The candidate audited at 0 known issues. The high advisory affected development tooling. The public deployment is built static files behind Caddy.
- Lightsail CPU, RAM, Swap, disk usage and internal Docker service health are pending. PR #17 recorded **567.5 MiB** peak memory for an earlier model-load and three-embedding probe. Capture current limits and usage from the host before using that observation for sizing.
- The migration runbook and cutover rollback procedure exist. A previous log excerpt verified an image-archive checksum. Recoverability of the current backup, a complete isolated restore and a rollback drill still need matching revision/volume IDs and timestamped checks. Use the [deployment runbook](deployment.md) and preserve the original production volumes.

## Open release gates

| Gate | Impact | Required evidence |
| --- | --- | --- |
| Current Live LLM fixed and holdout runs | Current autonomous selection, execution and RBAC metrics are unknown | Run the budgeted verifier against synthetic data in a private environment and record case results with latency. |
| Public RAG relevance and abstention | Users can receive irrelevant excerpts presented as a solved question | Correct the general retrieval/answer acceptance behavior and rerun fixed, holdout and role-scope cases without training against the holdout. |
| Host identity, resources, recovery and runtime dependency inventory | Current deployment and recovery cannot be traced to an inspected image and restorable database | Verify OCI revisions, container health, E5 model checksum, vector dimensions, Lightsail CPU/RAM/Swap/disk, image advisories and available backup/restore/rollback evidence. |
| Final Closure PR and checks | GitHub baseline checks do not validate this branch | Run the four required CI jobs on the candidate. Merge and publish only after the user's approval and all release gates are satisfied. |

## Reproduction

Run from the repository root and use the existing [budget and pricing procedure](live-agent-verification.md) for the live opt-in flags.

```bash
python -m pytest -q -rs
python -m scripts.evaluate_hybrid_knowledge --baseline-only
python -m scripts.evaluate_hybrid_knowledge --baseline-only --cases tests/fixtures/closure_knowledge_cases.json
python scripts/smoke_live_agent.py
python scripts/smoke_live_agent.py --cases scripts/closure_live_agent_cases.json
```

For a full production browser replay, set `PUBLIC_DEMO_URL=https://ai.milespapa.com` and `PUBLIC_DEMO_RETRIEVAL_STRATEGY=hybrid+pgvector` before running `npx playwright test -c playwright.public.config.ts` from `frontend`. The replay creates isolated synthetic test workspaces and confirms one simulated purchase. Use local Compose for fault and recovery tests.
