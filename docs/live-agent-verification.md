# Phase 06B Live Agent verification

## Recorded Live LLM run after PR #9

The reported AWS Lightsail evaluation used the real OpenAI API, temporary SQLite seeded with simulated enterprise data, and actual Data, ERP, EIP and Knowledge stdio MCP tools. The evaluator called the developer orchestration entry point directly. The run took place in a separate evaluation environment and did not exercise the deployed HTTP API, browser, or production Docker and PostgreSQL stack.

| Metric | Recorded result |
| --- | --- |
| Model | `gpt-4o-mini` |
| Cases passed | 20/20 (100%) |
| Tool accuracy | 100% |
| Provider calls | 56 |
| Input tokens | 19,124 |
| Output tokens | 1,117 |
| Estimated cost from reported usage | US$0.0035388 |
| Per-case P50 latency | 4,001.5 ms |
| Per-case P95 latency | 8,394.15 ms |
| Total run duration | 88,172 ms |
| `approval-rbac` | `access_denied`, zero MCP tool calls |
| `stop_reason` | `null` |

The cases cover single- and multi-step tool selection, citations, ambiguity, authorization, invalid inputs and an explicitly authorized procurement draft. The results apply to this model and this single run of 20 fixed cases. They do not establish reliability or safety for unseen requests, other models, or a production deployment. Semantic intent classification can still misread requests. The backend authorizes the plan and checks it again at dispatch, and MCP independently checks the actor's capability and role.

## Manual run

Install the developer dependencies with `pip install -e '.[dev]'`. Run the preflight from the repository root before confirming paid execution.

```bash
python scripts/smoke_live_agent.py
```

Check the current [OpenAI model pricing](https://developers.openai.com/api/docs/models/gpt-4o-mini). The evaluator is configured for standard GPT-4o mini text rates of US$0.15 per million input tokens, US$0.075 per million cached input tokens and US$0.60 per million output tokens. If current pricing or model availability is uncertain, leave the run at preflight. Supply `OPENAI_API_KEY` through your local secret manager or shell environment before running the evaluation.

```bash
python scripts/smoke_live_agent.py --confirm-live --confirm-standard-prices
```

The full run plans 20 cases. Use `--limit 1` for only the P-300 draft. Preflight estimates US$0.1428 for 20 cases assuming seven requests per case, 4,000 input tokens and 700 output tokens per request. Before each request the evaluator reserves up to US$0.01962 at the stated prices using the 128,000-token model context and 700-token output cap. The aggregate limits are US$1, 1,000,000 tokens and 140 model requests. Unused reservations are released after provider usage arrives. A failed or interrupted request with unknown usage keeps the reservation and ends the suite. Reported costs are calculated from provider usage and the listed rates. A provider invoice can include account-level adjustments.

The evaluator uses isolated synthetic SQLite records and the existing ERP, Data, EIP and Knowledge MCP tools. The procurement case requires an inventory read, a purchase SOP citation, an awaiting-confirmation P-300 draft for 16 units, and no increase in purchase orders, approvals or workflow submissions. Each case checks tool names and outcomes, plus seeded answer markers or citations where specified. The report omits raw user prompts, model answers, tool arguments and credentials. For ambiguity and refusal cases the score tests observable actions and state, with basic checks on the answer. It does not perform semantic grading of every response. Case success is the share of attempted cases passing all assertions. Tool accuracy is the share matching the expected tool/outcome rules. A truncated report has status `incomplete` and its rates describe only attempted cases.

The command exits 0 when every selected case passes, 1 for a failed or incomplete run, and 77 when credentials or confirmations are absent. Normal CI only runs offline tests. Provider calls have zero automatic retries, including rate limits and ambiguous transport failures. The existing procurement workflow retains its bounded ERP read retry and explicit manager confirmation.

## Approval lookup regression

In the reported pre-fix live run, 19 of 20 cases passed. For `approval-rbac`, the analyst had no EIP approval tool, and the model substituted `order_status` for the approval lookup. Both systems had a record with ID 1. The ERP read was authorized for the analyst and returned an unrelated sales order.

After [PR #9](https://github.com/3pwei/enterprise-ai-operations-hub-/pull/9), a tool-free model turn identifies the requested operations. If an analyst's plan includes an individual EIP approval lookup, the backend denies the entire request before dispatch. The evaluator keeps the original prompt and requires an explicit `access_denied` and an empty tool trace. The recorded post-fix run met both conditions.

## Offline tests and CI

| Check | Evidence and scope |
| --- | --- |
| Offline agent and evaluator tests | The 30 fixed Agent cases use scripted model choices. Separate tests cover real stdio MCP and workflow integration, RBAC, the evaluator budget and simulated provider failures. These tests make no paid OpenAI requests. |
| GitHub Actions | [Master CI after PR #9](https://github.com/3pwei/enterprise-ai-operations-hub-/actions/runs/46144712760) passed backend, frontend, developer Compose and public-demo Compose jobs. The isolated jobs exercise PostgreSQL/pgvector, fixed RAG cases, the browser procurement workflow and public workspace isolation. |
| Historical preflight | PR #8 and PR #9 recorded `not_verified` (exit 77) when their development environments had no API key. Those preflights used no paid requests. The Lightsail results above come from a later, separate live run. |

## Production deployment verification pending for Phase 06B

- Confirm the revision running on the formal host and verify external DNS, HTTPS, redirects and cookie settings.
- Run the deployed public knowledge and procurement flows with two independent browser sessions. Check workspace isolation, simulated manager submission, the pending EIP result and rejection of developer bearer credentials.
- Verify the deployed PostgreSQL/pgvector persistence and backup/restore procedure, plus host monitoring and edge throttling. See the [deployment guide](deployment.md).

The public simulation runs in Mock Mode with operational chat disabled. Any future live model verification through a deployed developer API would require a separate private environment.
