# RAG and Knowledge Agent

The knowledge corpus is bundled with the API image. It contains synthetic purchasing, approval, inventory and quality policies, two restricted policies and one expired notice. The fixture policies illustrate document Q&A. They do not change the procurement console's executable rules or approve any workflow.

## Publish and reindex documents

Store a matched `<id>.json` and `<id>.md` under [documents](../backend/knowledge/documents). JSON records the stable document ID, title, integer version, owning department, allowed role, update timestamp with offset and optional expiry date. The expiry date is exclusive and interpreted in UTC. The Markdown starts with a `##` heading and a `關鍵詞：` line of pipe-delimited search phrases per section. Blank lines divide citable paragraphs. Authors should use specific phrases to limit off-topic matches.

API startup loads the bundled corpus. An operator can also publish reviewed files into an initialized database:

```bash
docker compose exec -T api python -m backend.knowledge.index
docker compose exec -T api python -m backend.knowledge.index --reindex
```

For a separate reviewed corpus, make the directory available to the API container and pass its path to the same module. Keep released Markdown sources under version control. A citation is identified by `document-id@version#section.paragraph`. The database serves the latest version per document ID. A newer version replaces metadata and chunks in one transaction. A replay is a no-op, a lower version cannot roll back the index, and edits to an existing version are rejected. `--reindex` rebuilds the current, unchanged source and stays safe to retry. Retire an existing policy by publishing a new version with an expiry date. Removing a file from the seed bundle alone leaves the indexed policy in place.

## Retrieval and answer construction

1. FastAPI authenticates the developer bearer identity or public visitor cookie. The dedicated Knowledge Agent handles `/api/knowledge/query` and policy questions from developer Mock Mode chat. Developer LLM chat uses the [Operations Agent](agent.md), which can select the same Knowledge MCP tool from its authorized plan. The public console uses the explicit endpoint and disables operational chat.
2. The agent sends a signed, short-lived capability and a correlation ID to the read-only `knowledge_search` MCP tool. The server loads the active user and intersects role and department permissions with optional `department`, `document_id` and `version` filters. It excludes expired versions. If the question specifies a version such as `v2`, that version also restricts retrieval.
3. In the default retrieval mode, PostgreSQL materializes eligible rows before computing exact pgvector cosine distance. The score combines keyword matches (65%) and cosine similarity (35%). When no exact keyword matches, reviewed Chinese query patterns can match an existing section keyword. Each pattern requires clues for both the policy topic and the detail covered in the source. Embeddings are deterministic 384-dimensional hashes of English term/character features and Chinese characters and bigrams. SQLite uses the same score with a local vector calculation. The small corpus uses exact scoring without an ANN index. Coverage depends on the authored keywords and reviewed paraphrase patterns.
4. The server emits up to four authorized source passages. Mock Mode quotes them directly. With an API key, the optional Agents SDK step may select or reorder their indices. It receives only the question and authorized passages. It has no tools, and only its validated indices reach the answer renderer. All displayed statements are excerpts with citations. The `inference` field is null because this release does not infer policies. With no evidence, the service returns an explicit refusal to answer.

## Optional semantic retrieval

Developer and public mode can add a semantic candidate list to the existing keyword and paraphrase candidates. Both lists use the same authorized, current, unexpired passages and explicit query filters. PostgreSQL scores authorized vectors via pgvector cosine distance. The semantic lane applies a minimum similarity even when the keyword lane is empty. Reciprocal rank fusion combines the two ranked lists, removes duplicates by citation reference, and returns at most four original passages. The trace reports `hybrid+pgvector` or `hybrid+sqlite-vector` when both lanes ran.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `KNOWLEDGE_SEMANTIC_ENABLED` | `false` | Opt in to the semantic retrieval lane |
| `KNOWLEDGE_EMBEDDING_MODEL` | `text-embedding-3-small` | Model to use for both passages and queries |
| `KNOWLEDGE_EMBEDDING_DIMENSIONS` | `512` | Vector length stored and checked for both inputs |
| `KNOWLEDGE_EMBEDDING_API_KEY` | empty | Embeddings-only credential. In developer mode the official OpenAI endpoint can also use the existing `OPENAI_API_KEY` |
| `KNOWLEDGE_EMBEDDING_BASE_URL` | empty | Optional OpenAI-compatible embeddings endpoint including its `/v1` path. Custom endpoints use only the dedicated embedding credential |
| `KNOWLEDGE_EMBEDDING_TIMEOUT` | `3` | Provider timeout in seconds, with SDK retries disabled |
| `KNOWLEDGE_SEMANTIC_MIN_SIMILARITY` | `0.65` | Inclusive cosine threshold. Evaluate the setting for the specific model |

For example, a private OpenAI-compatible service running [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) can use the exact model ID `intfloat/multilingual-e5-small` and 384 dimensions. The Hub adds the E5 retrieval prefixes before embedding. Keep the endpoint's own prefixing disabled. Use the same weights and settings for indexing and serving. Use a fresh model identity when changing weights behind an endpoint. Enable remote embedding only for simulated corpora reviewed for the configured provider. The index command sends passage text and the retrieval worker sends authorized users' questions to that provider.

Start the updated API with the flag off so startup can create the additive table. Supply the model settings, then build vectors from the current database:

```bash
docker compose exec -T api python -m backend.knowledge.semantic_index
```

The command can be repeated after publishing documents or changing models. It generates vectors before opening the write transaction and replaces one model/dimension set atomically. Readers can continue using committed vectors or legacy search during the build. A concurrent document change aborts the build if the snapshot changed. Publishing a new revision invalidates the replaced chunks' vectors. If eligible passages have missing vectors for the configured model and dimension, retrieval falls back until a rebuild completes.

Set `KNOWLEDGE_SEMANTIC_ENABLED=true` in developer `.env` and recreate the API with `docker compose up -d --no-deps --force-recreate api`. The same action with the flag set to `false` restores legacy retrieval while retaining the corpus and vectors. Provider timeouts and errors automatically fall back per request. Public Demo searches use the default retrieval path until explicitly enabled.

### Enable on the public Demo

The public API still renders original excerpts in Mock Mode. When embedding is enabled, the index
command sends only current, unexpired, shared documents with role `all` to the configured provider.
Public retrieval sends the visitor's query to that provider and only ranks passages in the same public
scope. Inform visitors of this data flow before enabling a remote provider. The provider key belongs in
the host-only Compose environment file under `KNOWLEDGE_EMBEDDING_API_KEY`. Keep the general
`OPENAI_API_KEY` empty. A private E5 endpoint can instead use `KNOWLEDGE_EMBEDDING_BASE_URL`.

1. Use the existing production Compose project, environment file and all volume/image overrides.
   Update its Compose definition and API image to this release with semantic retrieval disabled.
2. Configure model, dimensions, provider and the evaluated cosine threshold. Recreate only the API
   to apply the settings. Run `python -m backend.knowledge.semantic_index` inside that container.
   The semantic table is created at API startup and the command is safe to rerun.
3. Set `KNOWLEDGE_SEMANTIC_ENABLED=true` and recreate only the API. Confirm an authenticated public
   demo lookup shows `hybrid+pgvector`, checking colloquial questions, unsupported questions and
   document permissions. Monitor provider usage and apply edge throttling to session creation and
   knowledge queries before exposing a metered endpoint to anonymous traffic.
4. To revert retrieval, set the flag to `false` and recreate only the API. The database and vectors
   stay in place. Requests also fall back individually on provider failures or an incomplete index.

### Held-out retrieval evaluation

```bash
python -m scripts.evaluate_hybrid_knowledge --baseline-only
python -m scripts.evaluate_hybrid_knowledge
```

The second command uses the configured embeddings endpoint and an isolated SQLite corpus. It prints expected passages, returned references, retrieval strategy, and aggregate metrics. There are ten evidence-bearing Traditional Chinese questions, including one requiring two passages, and five cases expected to return no passages. The benchmark targets colloquial wording absent from the existing rules, so the baseline here measures this particular gap.

| Metric | Legacy | E5 hybrid, cosine ≥ 0.82 | E5 hybrid, cosine ≥ 0.86 (exploratory) |
| --- | ---: | ---: | ---: |
| Correct first passage | 0/10 | 7/10 | 1/10 |
| All expected passages in top four | 0/10 | 10/10 | 2/10 |
| Correct passages retrieved | 0/11 | 11/11 | 2/11 |
| Correct passages among returned passages | N/A | 11/44 | 2/4 |
| Correct empty results | 5/5 | 4/5 | 5/5 |

The E5 run used quantized ONNX weights from [Xenova/multilingual-e5-small](https://huggingface.co/Xenova/multilingual-e5-small) behind a local OpenAI-compatible endpoint. At 0.82, the corpus had no rule about writing a form in pencil, but the retriever returned related purchasing passages. Cross-passage evidence, restricted, expired, and superseded documents behaved as expected. The comparison measures passage retrieval on the simulated corpus. It does not estimate answer correctness or the quality of the OpenAI configuration.

CI exercises the PostgreSQL/pgvector path with a controlled embeddings response, including replay, timeout, fallback, filters, deduplication, and document replacement during indexing.

## Authorization and audit

| Resolved identity | Departments | Roles on documents |
| --- | --- | --- |
| Developer analyst (seed user 1) | shared, operations, quality | all or analyst |
| Developer manager (seed user 2) | shared, procurement | all or manager |
| Active public simulation visitor | shared | all |

Public visitors can switch simulated roles within a workspace. Knowledge permissions remain limited to the shared, role-neutral corpus. The server derives permissions from the verified identity, never from the question, filters or model. The public API uses Mock Mode even if an API key is accidentally configured. An operator setting an API key in developer mode enables disclosure of authorized passages and the question to the configured model provider. SDK tracing is disabled for this step.

`audit_events` records the MCP tool call; `knowledge_lookups` records the same execution's correlation ID, actor, outcome, requested filters and authorized references. It omits raw questions, excerpts and credentials. Public lookup records are removed along with their expired workspace. The client sees the correlation ID, result count and strategy in the RAG / MCP trace.

## Reproduce the demo

1. In developer Compose, sign in as analyst. Ask `請購單需要填哪些欄位？` in **企業知識問答**. Expand **採購作業 SOP · v2 · §1.1** and **RAG / MCP 執行追蹤**.
2. Ask `供應商黑名單如何解除？` as analyst and then as the developer manager. The analyst gets no evidence. The developer manager gets the restricted procurement policy. Both public visitor roles get no evidence for the same question.
3. Ask `採購 SOP v1 詢價如何處理？` or `可以先買後報嗎？` to verify superseded or expired policy does not become current evidence.

Run the fixed HTTP cases against a running developer-mode Compose deployment with `OPENAI_API_KEY` empty:

```bash
set -a
. ./.env
set +a
python3 scripts/evaluate_knowledge.py
```

The cases cover answer text and citation identity, colloquial Chinese questions, department and version filters, expired and unknown queries, and prompt injection across the authorization boundary. The pytest suite additionally checks parsing, index replay and atomicity, MCP capability validation, the simulated public boundary and model input with a stub. A stub and Mock Mode do not validate live model behavior.

## Phase 08B verification

The public API returned `hybrid+pgvector` for new phrasing and a question requiring evidence from two policies. Restricted content returned no evidence even when the public visitor switched to manager. Two holdout questions without usable evidence received tangential excerpts. See the [final acceptance report](final-acceptance-report.md#production-retrieval-and-grounding) for per-case results. Run `python -m scripts.evaluate_hybrid_knowledge --cases tests/fixtures/closure_knowledge_cases.json` with the reviewed E5 endpoint for an isolated semantic replay.
