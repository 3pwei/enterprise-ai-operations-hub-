# Enterprise AI Operations Hub v1.0.0 — release notes draft

**Release pending approval and verification.**

- Run a simulated procurement request from inventory check and policy lookup through a calculated draft and human-approved submission. Inspect the simulated EIP approval and audit trail.
- Use the private developer configuration to evaluate real OpenAI tool selection and multi-step conversations over the Data, ERP, EIP and Knowledge MCP tools. The backend authorizes tool dispatch and MCP enforces role and scope.
- Try [the public demo](https://ai.milespapa.com/operations/) for isolated workspaces and cited policy excerpts. PostgreSQL/pgvector hybrid search combines keywords with multilingual E5 vectors. Configured provider failures fall back to the existing keyword retrieval path. The public demo uses excerpt-based answers and a simulated role switch.
- Use the [architecture](architecture.md), [deployment and recovery guide](deployment.md), and [evaluation report](final-acceptance-report.md) to reproduce the checks.

All enterprise records, policies and approvals are synthetic. Public retrieval can return tangential excerpts for ambiguous or unsupported questions. Current Live LLM evaluation and host-level verification remain open. See the [release acceptance gates](final-acceptance-report.md#open-release-gates).
