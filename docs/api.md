# BrainMarks REST API

Local-first agentic bookmark RAG. This is the public, third-party-consumable API
surface. Interactive docs: `/docs` (Swagger) and `/openapi.json` are served by the
backend. This page documents the **stable** endpoints with curl quickstarts.

Base URL: `http://127.0.0.1:8008` (default). Remote access: your backend URL
(configured in Admin → Remote Access) plus the access token.

## Authentication

- **Localhost (127.0.0.1 / localhost):** zero-auth. No token needed.
- **Remote (any other host):** every request must carry the access token:
  `Authorization: Bearer <token>` (or `?token=<token>`). Get/rotate it in
  Admin → Remote Access or `brainmarks token show`. Regenerating invalidates the old token.

```bash
# Local (no auth)
curl http://127.0.0.1:8008/health

# Remote (token required)
curl -H "Authorization: Bearer <token>" https://your-host:8008/api/search ...
```

- `/health`, `/openapi.json`, `/docs` stay open (no auth) so clients can probe availability.

## Quickstart

```bash
# 1. Health
curl http://127.0.0.1:8008/health

# 2. Search your library (hybrid vector + BM25)
curl -X POST http://127.0.0.1:8008/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query": "local-first architecture", "top_k": 5}'

# 3. Chat (non-streaming answer with citations)
curl -X POST http://127.0.0.1:8008/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"query": "what did I save about vector databases?", "stream": false}'

# 4. Add a bookmark
curl -X POST http://127.0.0.1:8008/api/bookmarks \
  -H 'Content-Type: application/json' \
  -d '{"url": "https://example.com/article", "title": "Example"}'

# 5. List bookmarks
curl http://127.0.0.1:8008/api/bookmarks?limit=20

# 6. Get the tags used across your library
curl http://127.0.0.1:8008/api/bookmarks/tags

# 7. Memory — recent facts
curl http://127.0.0.1:8008/api/memory
```

## Endpoints

### `POST /api/search`
Hybrid retrieval (vector + BM25, RRF). Filters are metadata-based (`topics` any-match, `categories` any-match, `folder_path`, `source_type`, `include_dead`); dead sources excluded by default. `categories` scope retrieval to selected category buckets (v5) — "All" = no category filter = full library.
```bash
curl -X POST http://127.0.0.1:8008/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"python","top_k":5,"filters":{"categories":["python"]}}'
```
**200:** `{ "query", "count", "results": [{ id, text, bookmark_id, title, url, score }] }`

### `GET /api/categories`
Category taxonomy (v5): one curated category per source across all source types. **Default OFF** — when `TAGGING_ENABLED=false` the endpoint returns `enabled:false` with an empty taxonomy.
```bash
curl http://127.0.0.1:8008/api/categories
```
**200:** `{ "enabled": bool, "categories": [{ "name", "count" }], "uncategorized": int }`

### `PUT /api/categories`
Replace the taxonomy (user-curated; sources are NOT re-assigned here — use retag).
```bash
curl -X PUT http://127.0.0.1:8008/api/categories \
  -H 'Content-Type: application/json' -d '{"categories":["ai","python"]}'
```

### `POST /api/categories/suggest`
LLM proposes a starter taxonomy (~8–12) from a corpus sample. Returns the proposal; nothing is persisted until `PUT /api/categories`.
**200:** `{ "suggested": ["ai", "python", ...] }`

### `PATCH /api/categories/{name}`
Rename a category; sources carrying it follow automatically.

### `POST /api/categories/merge`
Merge one category into another (`{ "source": "x", "target": "y" }`); the source name disappears.

### `DELETE /api/categories/{name}`
Delete a category; its sources move to "Uncategorized".
**200:** `{ "deleted": name, "moved_to_uncategorized": int }`

### `POST /api/categories/retag` / `GET /api/categories/status`
Background re-tag of ALL active sources against the current taxonomy (updates SQLite tags + chunk metadata). Responds immediately; poll `status` for progress (`{ status: running|done|error, total, current, moved }`).

### `POST /api/bookmarks/{id}/category`
Manually re-assign a source's category (`{ "category": "python" }`; empty/`Uncategorized` clears the primary → moves to Uncategorized).

### `POST /api/chat`
Agent endpoint (LangGraph). `stream:false` returns the synthesized cited answer.
```bash
curl -X POST http://127.0.0.1:8008/api/chat \
  -H 'Content-Type: application/json' \
  -d '{"query":"summarize my python bookmarks","stream":false}'
```
**200 (non-stream):** `{ thread_id, query, answer, plan, goal, reasoning, thinking, tool_calls, messages }`
`stream:true` returns SSE frames: `thread_id, plan, reasoning, thinking_delta, tool_start, tool_end, token, interrupt, end, error`.

### `POST /api/bookmarks`
Ingest a URL (fetch → extract → chunk → embed → tag). `source_type` default `bookmark`.
**200:** bookmark record (`{ id, url, title, status: "active|dead|failed", tags, ... }`)

### `GET /api/bookmarks`
List bookmarks (merged-away duplicates hidden). Query: `?limit=&offset=`.
**200:** array of bookmark records.

### `GET /api/bookmarks/{id}` / `POST /api/bookmarks/{id}/retry`
Detail (+ source body). Retry re-fetches and re-ingests a dead source.

### `POST /api/documents`
Upload a document (PDF/DOCX/MD/TXT/HTML, ≤20MB, multipart `file`).
```bash
curl -X POST http://127.0.0.1:8008/api/documents -F 'file=@notes.md'
```
**200:** document bookmark record (`source_type: "document"`; scanned PDFs get `is_scanned: true`).

### `GET /api/memory` / `DELETE /api/memory`
Conversational memory (facts/preferences — never bookmark content). Recent list; clear all.

### `GET /api/traces` / `GET /api/traces/{thread_id}` / `DELETE /api/traces`
Run traces (P2-J1). Session-scoped: every agent run is traced locally; session end clears them (no retention cap). `GET` lists runs (thread, query, goal, plan, tools + latencies, tokens, cost, latency, outcome, error); `GET /{thread_id}` returns one; `DELETE` ends the session (clears all). Langfuse opt-in export (`LANGFUSE_HOST` + keys) posts durable traces to the user's own instance; failure degrades gracefully.

### `POST /api/evals/run` / `GET /api/evals` / `DELETE /api/evals`
Evaluation (P2-J3): run the golden-set harness (with toggle-gated DeepEval metrics + LLM-as-judge), list result history (persisted, not session-scoped), clear history. Config toggles: `EVAL_AGENT_METRICS`, `EVAL_RAG_METRICS`, `EVAL_LLM_JUDGE`. CLI: `brainmarks eval`.

## API-only surfaces (no webapp consumer)

Per the AGENTS.md Integration rule these are deliberate API-only endpoints:

- `PATCH /api/bookmarks/folder-path` — internal extension sync.
- `POST /api/bookmarks/batch` — extension full/selective import.
- MCP server (`brainmarks mcp`, stdio / Streamable HTTP) — external AI clients (Claude, mcp-cli).
- `GET /api/session/documents/search` — session-scoped querying (consumed via merged /api/search).

## Rate / usage notes

- Single-user, local-first. No rate limits by design; concurrent heavy requests share
  the local LLM/embedding resources.
- Remote mode is read-mostly: destructive actions (delete, re-index, config) are
  available but gated; mutating agent tools (remember, delete, MCP side effects)
  require approval (P2-D3).
- All data stays on your machine unless you explicitly point the backend at a cloud
  provider and disable strict privacy mode.
