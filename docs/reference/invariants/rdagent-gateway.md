---
owner: isolated workers
sources:
  - workers/rdagent/model_gateway.py
  - workers/rdagent/gateway_*.py
---

# RD-Agent model gateway invariants

Rules for the RD-Agent worker's local model gateway. The rest of the worker is in [rdagent.md](rdagent.md).

## Model gateway

- Model gateway ([ADR-0044](../../adr/0044-rdagent-model-gateway.md), `model_gateway.py`): the one route from RD-Agent to a
  model. Standard library only; it listens on `127.0.0.1` and imports neither ALPHA nor RD-Agent. Chat is the confined Codex
  program (read-only, no tools, no web search), embeddings are local Ollama, and the paid route is off unless the owner
  configures it (`--chat-route api`; `--api-openrouter` requires every parameter to be honoured and settles on the
  provider's charged cost). A request parameter it cannot honour is refused or recorded as waived, never dropped silently. Call and
  dollar budgets fail closed: 60 counted calls and USD 10 per run, USD 50 per month (not raisable).
  Local and provider embeddings share a 2,000-request guard, exempt from chat call counts; provider tokens cost money.
  Paid inputs batch by 32; exact-text cache hits cost no requests or money. Receipts count inputs, requests and hits.
  Receipts split calls, tokens, cache hits and observed providers; labelled calls add step splits. Missing facts stay null;
  abandoned usage is unknown; booked amounts are reserved estimates. API chat sends `session_id` unless `--no-router-session` is set;
  provider preferences, budget arithmetic and old receipts stay unchanged. Logs hold hashes and lengths, not text or new headers.
  Memory binds model; no auto-switch; paid calls 180 s, one counted retry ([ADR-0055](../../adr/0055-spread-check-family-brief-and-universe-file.md)).
- Gateway embedding backends and accounting live in `gateway_embeddings.py`: local by default, or an explicitly priced provider model. Both share the
  2,000-attempt guard; paid embeddings spend money but no chat calls. Paid memory inputs batch by 32, with per-request receipts. Model-bound memory uses a
  sidecar; `embedding_eval.py` checks retrieval. See the worker invariants for accounting and compatibility.
- Gateway chat backends (the fake and the Codex CLI), with the Codex disabled-feature list, live in `gateway_chat.py`.
- Chat cache/provider observations and receipt summaries live in `gateway_usage.py`; API sessions use the run id unless `--no-router-session` is set.
  Contracts: `test_rdagent_gateway_usage.py`.
- The gateway's loopback HTTP server, request handler, 4 MiB body limit and SSE framing live in `gateway_http.py`.
- The locked `budget.json` call and dollar ledger (per-run and per-month caps, reservation and settlement) lives in `gateway_budget.py`.
- Settings, the provider HTTP call (`post_json`) and the API chat backend live in `gateway_provider.py`.
- RD-Agent reaches every model through ALPHA's local model gateway (`workers/rdagent/model_gateway.py`,
  [ADR-0044](../../adr/0044-rdagent-model-gateway.md)): chat through the signed-in Codex program; embeddings through
  local Ollama by default, or a configured paid provider model with explicit pricing. The gateway holds ALPHA's call
  and dollar budget, refuses or records every setting it cannot honour, and logs each call without its text. Cache and
  serving-provider facts reach the receipt; API calls use a run-only router session, with a comparison-run opt-out.
  Recording details: [worker change notes](../../../workers/rdagent/CHANGE-NOTES.md#model-gateway-2026-11-14).
