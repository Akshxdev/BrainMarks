import os
import secrets
import json
from pathlib import Path
from typing import Optional, List, Dict
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field

from brainmarks.config import Settings, McpServerConfig
from brainmarks.probe import run_probe_pass

from brainmarks.pipeline.chunker import chunk_text
from brainmarks.pipeline.fetcher import fetch_url_fast

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _extras_available() -> dict:
    """Which optional extras are installed (for install-command UX, #334/#331/#332)."""
    import importlib.util

    def has(mod: str) -> bool:
        return importlib.util.find_spec(mod) is not None

    return {
        "langfuse_installed": has("langfuse"),
        "mem0_installed": has("mem0"),
        "cognee_installed": has("cognee"),
    }


def _masked_config(settings: Settings) -> dict:
    """Serialize settings for the UI, masking secrets (LLM/embedding keys,
    MCP server auth tokens) so they're never echoed back."""
    data = settings.model_dump()
    data["data_dir"] = str(settings.data_dir)
    data.update(_extras_available())
    if data.get("llm_api_key"):
        data["llm_api_key"] = "******"
    if data.get("embedding_api_key"):
        data["embedding_api_key"] = "******"
    if data.get("langfuse_secret_key"):
        data["langfuse_secret_key"] = "******"
    servers = data.get("mcp_servers") or []
    data["mcp_servers"] = [
        {**s, "auth_token": "******" if s.get("auth_token") else None}
        for s in servers
    ]
    return data


class UpdateConfigRequest(BaseModel):
    llm_provider: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_api_key: Optional[str] = None
    llm_model: Optional[str] = None
    embedding_provider: Optional[str] = None
    embedding_model: Optional[str] = None
    embedding_base_url: Optional[str] = None
    embedding_api_key: Optional[str] = None
    tagger_model: Optional[str] = None
    tagger_base_url: Optional[str] = None
    tagging_enabled: Optional[bool] = None
    memory_enabled: Optional[bool] = None
    memory_backend: Optional[str] = None
    cognee_enabled: Optional[bool] = None
    mcp_http_enabled: Optional[bool] = None
    mcp_http_port: Optional[int] = None
    mcp_servers: Optional[List[McpServerConfig]] = None
    backend_url: Optional[str] = None
    tool_policies: Optional[Dict[str, str]] = None
    dead_link_probe_enabled: Optional[bool] = None
    dead_link_probe_interval_hours: Optional[int] = None
    digest_enabled: Optional[bool] = None
    digest_topics: Optional[List[str]] = None
    digest_interval_hours: Optional[int] = None
    privacy_mode: Optional[str] = None
    langfuse_host: Optional[str] = None
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    eval_agent_metrics: Optional[bool] = None
    eval_rag_metrics: Optional[bool] = None
    eval_llm_judge: Optional[bool] = None
    eval_live_sampling: Optional[str] = None
    cache_embedding: Optional[bool] = None
    cache_retrieval: Optional[bool] = None
    cache_answer: Optional[bool] = None
    cache_answer_ttl_hours: Optional[int] = None
    cache_live_tools: Optional[bool] = None
    cache_live_tools_ttl_hours: Optional[int] = None

@router.get("/config")
async def get_config(request: Request):
    """GET /api/admin/config — returns current backend settings."""
    settings: Settings = request.app.state.settings
    return _masked_config(settings)


@router.put("/config")
async def update_config(request: Request, body: UpdateConfigRequest):
    """PUT /api/admin/config — validates, updates app state, and persists settings."""
    current_settings: Settings = request.app.state.settings

    # Build updated dict overlaying non-None fields
    current_dict = current_settings.model_dump()

    patch_data = body.model_dump(exclude_unset=True)
    for k, v in patch_data.items():
        if k in ("langfuse_host", "langfuse_public_key") and v is None:
            # Explicit null clears the field (#278) — otherwise the UI can never
            # un-set Langfuse config once it's been saved.
            current_dict[k] = None
            continue
        if v is not None:
            # Handle api_key mask/blank preservation
            if k == "llm_api_key" and (v == "******" or v.strip() == ""):
                continue
            if k == "embedding_api_key" and (v == "******" or v.strip() == ""):
                continue
            if k == "langfuse_secret_key" and (v == "******" or v.strip() == ""):
                continue
            if k == "mcp_servers":
                # Preserve existing auth tokens when the UI echoes back the mask.
                current_by_name: Dict[str, str] = {
                    (s.name or ""): (s.auth_token or "") for s in current_settings.mcp_servers
                }
                cleaned = []
                for s in v:
                    d = s.model_dump() if hasattr(s, "model_dump") else dict(s)
                    if d.get("auth_token") == "******":
                        d["auth_token"] = current_by_name.get((d.get("name") or ""), "") or None
                    cleaned.append(d)
                current_dict[k] = cleaned
                continue
            current_dict[k] = v

    # Validate updated settings through Settings Pydantic model
    try:
        new_settings = Settings(**current_dict)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Update app state
    request.app.state.settings = new_settings

    # Rebuild the cache config so cache toggles/TTLs take effect without a restart (#199).
    from brainmarks.caches import CacheConfig
    request.app.state.cache_config = CacheConfig(
        embedding_enabled=new_settings.cache_embedding,
        retrieval_enabled=new_settings.cache_retrieval,
        answer_enabled=new_settings.cache_answer,
        answer_ttl_hours=new_settings.cache_answer_ttl_hours,
        live_tools_enabled=new_settings.cache_live_tools,
        live_tools_ttl_hours=new_settings.cache_live_tools_ttl_hours,
    )

    # Model/provider change: invalidate the answer cache so stale answers from the
    # previous model are never served (#316). The LLM is rebuilt fresh on every
    # chat request (build_llm reads app.state.settings), so the model change applies
    # immediately — but cached answers would linger otherwise.
    model_changed = (
        current_settings.llm_model != new_settings.llm_model
        or current_settings.llm_provider != new_settings.llm_provider
        or current_settings.llm_base_url != new_settings.llm_base_url
        or current_settings.llm_api_key != new_settings.llm_api_key
    )
    if model_changed:
        cache_store = getattr(request.app.state, "cache_store", None)
        if cache_store is not None:
            try:
                cache_store.invalidate_answers()
            except Exception:
                pass

    # Reversible Cognee: disabling removes the graph store (with UI confirm).
    if current_settings.cognee_enabled and not new_settings.cognee_enabled:
        memory = getattr(request.app.state, "memory", None)
        if memory is not None:
            try:
                await memory.clear()
            except Exception:
                pass

    # Persist updated settings to .env in data_dir (0600 permissions)
    try:
        env_file = new_settings.data_dir / ".env"
        new_settings.data_dir.mkdir(parents=True, exist_ok=True)
        lines = [
            f"PROVIDER={new_settings.llm_provider}\n",
            f"LLM_BASE_URL={new_settings.llm_base_url}\n",
            f"LLM_API_KEY={new_settings.llm_api_key}\n",
            f"LLM_MODEL={new_settings.llm_model}\n",
            f"EMBEDDING_PROVIDER={new_settings.embedding_provider}\n",
            f"EMBEDDING_MODEL={new_settings.embedding_model}\n",
            f"EMBEDDING_BASE_URL={new_settings.embedding_base_url or ''}\n",
            f"EMBEDDING_API_KEY={new_settings.embedding_api_key or ''}\n",
            f"TAGGING_ENABLED={'true' if new_settings.tagging_enabled else 'false'}\n",
            f"MEMORY_ENABLED={'true' if new_settings.memory_enabled else 'false'}\n",
            f"MEMORY_BACKEND={new_settings.memory_backend}\n",
            f"COGNEE_ENABLED={'true' if new_settings.cognee_enabled else 'false'}\n",
            f"MCP_HTTP_ENABLED={'true' if new_settings.mcp_http_enabled else 'false'}\n",
            f"MCP_HTTP_PORT={new_settings.mcp_http_port}\n",
            f"MCP_SERVERS={json.dumps([s.model_dump() for s in new_settings.mcp_servers])}\n",
            f"PRIVACY_MODE={new_settings.privacy_mode}\n",
            f"BACKEND_URL={new_settings.backend_url}\n",
            f"TOOL_POLICIES={json.dumps(new_settings.tool_policies)}\n",
            f"DEAD_LINK_PROBE_ENABLED={'true' if new_settings.dead_link_probe_enabled else 'false'}\n",
            f"DEAD_LINK_PROBE_INTERVAL_HOURS={new_settings.dead_link_probe_interval_hours}\n",
            f"DIGEST_ENABLED={'true' if new_settings.digest_enabled else 'false'}\n",
            f"DIGEST_TOPICS={json.dumps(new_settings.digest_topics)}\n",
            f"DIGEST_INTERVAL_HOURS={new_settings.digest_interval_hours}\n",
            f"LANGFUSE_HOST={new_settings.langfuse_host or ''}\n",
            f"LANGFUSE_PUBLIC_KEY={new_settings.langfuse_public_key or ''}\n",
            f"LANGFUSE_SECRET_KEY={new_settings.langfuse_secret_key or ''}\n",
            f"EVAL_AGENT_METRICS={'true' if new_settings.eval_agent_metrics else 'false'}\n",
            f"EVAL_RAG_METRICS={'true' if new_settings.eval_rag_metrics else 'false'}\n",
            f"EVAL_LLM_JUDGE={'true' if new_settings.eval_llm_judge else 'false'}\n",
            f"EVAL_LIVE_SAMPLING={new_settings.eval_live_sampling}\n",
            f"CACHE_EMBEDDING={'true' if new_settings.cache_embedding else 'false'}\n",
            f"CACHE_RETRIEVAL={'true' if new_settings.cache_retrieval else 'false'}\n",
            f"CACHE_ANSWER={'true' if new_settings.cache_answer else 'false'}\n",
            f"CACHE_ANSWER_TTL_HOURS={new_settings.cache_answer_ttl_hours}\n",
            f"CACHE_LIVE_TOOLS={'true' if new_settings.cache_live_tools else 'false'}\n",
            f"CACHE_LIVE_TOOLS_TTL_HOURS={new_settings.cache_live_tools_ttl_hours}\n",
        ]
        if new_settings.access_token:
            lines.append(f"ACCESS_TOKEN={new_settings.access_token}\n")
        if new_settings.tagger_model:
            lines.append(f"TAGGER_MODEL={new_settings.tagger_model}\n")
        if new_settings.tagger_base_url:
            lines.append(f"TAGGER_BASE_URL={new_settings.tagger_base_url}\n")


        with open(env_file, "w", encoding="utf-8") as f:
            f.writelines(lines)

        os.chmod(env_file, 0o600)
    except Exception:
        # Persistence warning/logging if file write fails, but don't fail in-memory update
        pass

    return _masked_config(new_settings)


@router.get("/token")
async def get_token(request: Request):
    """GET /api/admin/token — current access token for remote mode."""
    settings: Settings = request.app.state.settings
    return {"access_token": settings.access_token}


@router.post("/token/regenerate")
async def regenerate_token(request: Request):
    """POST /api/admin/token/regenerate — rotate the access token; old token is invalidated."""
    settings: Settings = request.app.state.settings
    new_token = secrets.token_hex(16)
    settings.access_token = new_token
    request.app.state.settings = settings

    # Persist to data_dir/.env
    try:
        env_file = settings.data_dir / ".env"
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        lines = []
        if env_file.exists():
            lines = [ln for ln in env_file.read_text().splitlines(keepends=True)
                     if not ln.strip().startswith("ACCESS_TOKEN=")]
        lines.append(f"ACCESS_TOKEN={new_token}\n")
        env_file.write_text("".join(lines), encoding="utf-8")
        os.chmod(env_file, 0o600)
    except Exception:
        pass

    return {"status": "ok", "access_token": new_token}


@router.post("/probe")
async def probe_dead_links(request: Request):
    """POST /api/admin/probe — run a dead-link probe pass over active sources now."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")
    result = await run_probe_pass(sqlite_store)
    return {"status": "ok", **result}


@router.post("/caches/clear")
async def clear_caches(request: Request):
    """POST /api/admin/caches/clear — clear all agent-side caches (P2-J5)."""
    cache_store = getattr(request.app.state, "cache_store", None)
    if cache_store is None:
        return {"status": "ok", "cleared": {"embeddings": 0, "retrieval": 0, "answers": 0}}
    cleared = cache_store.clear_all()
    return {"status": "ok", "cleared": cleared}


@router.post("/index/clear")
async def clear_index(request: Request):
    """POST /api/admin/index/clear — drop the vector index ONLY (#350).

    Bookmarks stay in SQLite untouched; only the embedded vectors are removed.
    The extension 'Delete index' action and a dashboard 'Clear index' use this —
    distinct from reindex (which clears then rebuilds).
    """
    vector_store = getattr(request.app.state, "vector_store", None)
    if vector_store is None:
        return {"status": "ok", "cleared": 0}
    vector_store.clear_all()
    return {"status": "ok", "cleared": vector_store.count()}


@router.get("/index-stats")
async def index_stats(request: Request):
    """GET /api/admin/index-stats — honest indexing counts for the dashboard overview (#279).

    total/active/dead/failed/pending come from bookmark status; `vectors` is the
    LIVE Chroma chunk count and `indexed` is the LIVE distinct-bookmark count, so
    the UI can show real index state after a clear or reindex (status counts and
    vector counts legitimately diverge).
    """
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    vector_store = getattr(request.app.state, "vector_store", None)
    statuses = await sqlite_store.bookmark_status_counts() if sqlite_store is not None else {"total": 0, "active": 0, "dead": 0, "failed": 0, "pending": 0}
    vectors = vector_store.count() if vector_store is not None else 0
    indexed = vector_store.indexed_bookmark_count() if vector_store is not None else 0
    return {"status": "ok", **statuses, "indexed": indexed, "vectors": vectors}


@router.get("/caches")
async def cache_stats(request: Request):
    """GET /api/admin/caches — cache entry counts + persisted hit counts."""
    cache_store = getattr(request.app.state, "cache_store", None)
    if cache_store is None:
        return {"status": "ok", "entries": {"embeddings": 0, "retrieval": 0, "answers": 0}, "hits": {"embedding": 0, "retrieval": 0, "answer": 0}}
    return {"status": "ok", "entries": cache_store.stats(), "hits": cache_store.hits()}


@router.get("/model-status")
async def model_status(request: Request, provider: Optional[str] = None, model: Optional[str] = None, base_url: Optional[str] = None):
    """GET /api/admin/model-status — report LLM model availability.

    For the 'ollama' provider, queries the local Ollama /api/tags to list
    downloaded models and whether the configured model is ready. For other
    providers, reports unknown (can't introspect a remote endpoint).

    Optional query params (provider/model/base_url) let the Admin UI check a
    PENDING selection before it's saved (#260); defaults to the saved config.
    """
    import httpx
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=500, detail="Settings not initialized")

    # Prefer explicitly passed params (UI pending selection) over saved config.
    provider = (provider or settings.llm_provider or "").lower()
    model = (model or settings.llm_model or "")
    base_url = (base_url or settings.llm_base_url or "http://localhost:11434").rstrip("/")

    if provider != "ollama":
        return {
            "provider": provider,
            "model": model,
            "kind": "remote",
            "ready": None,
            "installed_models": None,
            "tools_capable": None,
            "message": f"Cannot introspect {provider} model availability from here.",
        }

    # Query Ollama for downloaded models.
    try:
        tags_url = base_url.replace("/v1", "") + "/api/tags"
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(tags_url)
            if resp.status_code != 200:
                return {
                    "provider": "ollama",
                    "model": model,
                    "kind": "ollama",
                    "ready": None,
                    "installed_models": None,
                    "message": f"Ollama responded {resp.status_code}.",
                }
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            ready = model in models or any(m.split(":")[0] == model.split(":")[0] for m in models)
            # Query /api/show for tool-calling capability (#315) — some models
            # (e.g. gemma:2b) can't call tools, which breaks the agent loop.
            tools_capable: Optional[bool] = None
            if ready:
                try:
                    show_url = base_url.replace("/v1", "") + "/api/show"
                    show_resp = await client.post(show_url, json={"model": model})
                    if show_resp.status_code == 200:
                        caps = show_resp.json().get("capabilities") or []
                        tools_capable = "tools" in caps
                except Exception:
                    tools_capable = None
            return {
                "provider": "ollama",
                "model": model,
                "kind": "ollama",
                "ready": ready,
                "installed_models": sorted(models),
                "tools_capable": tools_capable,
                "message": "Model ready." if ready else f"Model '{model}' not downloaded yet — Ollama pulls it on first use.",
            }
    except httpx.HTTPError as e:
        return {
            "provider": "ollama",
            "model": model,
            "kind": "ollama",
            "ready": None,
            "installed_models": None,
            "message": f"Could not reach Ollama at {base_url}: {e}",
        }


@router.post("/models/pull")
async def pull_ollama_model(request: Request, model: Optional[str] = None, base_url: Optional[str] = None):
    """POST /api/admin/models/pull?model=gemma:2b&base_url=... — install an Ollama model (#305).

    Proxies to Ollama's POST /api/pull and streams the NDJSON progress lines
    back as JSON so the Admin UI can show an inline 'Installing… N%' state.
    """
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=500, detail="Settings not initialized")
    import httpx

    model = (model or settings.llm_model or "").strip()
    base = (base_url or settings.llm_base_url or "http://localhost:11434").rstrip("/")
    if not model:
        raise HTTPException(status_code=400, detail="No model name provided")

    import json as _json

    async def event_stream():
        pull_url = base.replace("/v1", "") + "/api/pull"
        try:
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream("POST", pull_url, json={"name": model, "stream": True}) as resp:
                    if resp.status_code != 200:
                        yield _json.dumps({"error": f"Ollama pull failed ({resp.status_code})"}) + "\n"
                        return
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        try:
                            data = _json.loads(line)
                        except _json.JSONDecodeError:
                            continue
                        status = data.get("status", "")
                        total = data.get("total") or 0
                        completed = data.get("completed") or 0
                        pct = round((completed / total) * 100) if total else None
                        yield _json.dumps({"status": status, "percent": pct, "model": model}) + "\n"
        except Exception as e:  # noqa: BLE001
            yield _json.dumps({"error": str(e)}) + "\n"

    from starlette.responses import StreamingResponse
    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


@router.post("/models/delete")
async def delete_ollama_model(request: Request, model: Optional[str] = None, base_url: Optional[str] = None):
    """POST /api/admin/models/delete?model=gemma:2b&base_url=... — uninstall an Ollama model (#310).

    Proxies to Ollama's DELETE /api/delete.
    """
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        raise HTTPException(status_code=500, detail="Settings not initialized")
    import httpx

    model = (model or settings.llm_model or "").strip()
    base = (base_url or settings.llm_base_url or "http://localhost:11434").rstrip("/")
    if not model:
        raise HTTPException(status_code=400, detail="No model name provided")

    delete_url = base.replace("/v1", "") + "/api/delete"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.request("DELETE", delete_url, json={"name": model})
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Could not reach Ollama at {delete_url}: {e}")

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("error", resp.text[:200])
        except Exception:
            detail = resp.text[:200]
        raise HTTPException(status_code=502, detail=f"Ollama delete failed: {detail}")

    return {"status": "ok", "model": model}


@router.post("/reindex")
async def reindex_all(request: Request):
    """POST /api/admin/reindex — drops the vector collection, then re-indexes all
    active SQLite sources, streaming NDJSON progress (#340).

    Streams \`{\"type\":\"clear\"}\` immediately (index drops to 0 right away), then
    per-source \`{\"type\":\"progress\",\"done\":N,\"total\":M}\` events so the dashboard
    can show a live 0→N rebuild progress bar instead of a frozen spinner.
    """
    import json as _json
    sqlite_store = request.app.state.sqlite_store
    vector_store = request.app.state.vector_store
    pipeline = request.app.state.pipeline

    async def event_stream():
        # 1. Drop the vector index first — this should be instant and visible.
        vector_store.clear_all()
        yield _json.dumps({"type": "clear", "vectors": 0}) + "\n"

        # 2. Re-index ALL bookmarks (#344): re-embed every source with stored text
        #    (fast, no network — gives a complete index immediately), then re-check
        #    the no-text dead/failed ones with bounded-concurrency fast fetches so
        #    reachable URLs recover without serial timeout pileup.
        bookmarks = await sqlite_store.list_bookmarks(limit=10000)
        total = len(bookmarks)

        async def _reembed(bm):
            """Re-embed a bookmark's stored text (fast path)."""
            bm_id = bm["id"]
            source = await sqlite_store.get_source(bm_id)
            if not (source and source.get("extracted_text")):
                return False
            tags = bm.get("tags") or []
            tagger = getattr(pipeline, "tagger", None)
            if not tags and tagger is not None:
                try:
                    taxonomy = await sqlite_store.list_categories()
                    tags = await tagger.tag(
                        title=bm.get("title") or "",
                        url=bm.get("url") or "",
                        text=source["extracted_text"],
                        taxonomy=taxonomy,
                    )
                    await sqlite_store.set_bookmark_tags(bm_id, tags)
                except Exception:
                    tags = []
            chunks = chunk_text(source["extracted_text"])
            title = bm.get("title") or ""
            url = bm.get("url") or ""
            for chunk in chunks:
                chunk["title"] = title
                chunk["url"] = url
                chunk["tags"] = tags
                chunk["folder_path"] = bm.get("folder_path")
                chunk["source_type"] = bm.get("source_type")
            vector_store.add_chunks(bm_id, chunks)
            return True

        async def _refetch(bm):
            """Fast single-attempt re-check; recovers a bookmark whose URL is reachable."""
            try:
                fr = await fetch_url_fast(bm["url"])
                if fr["status"] != "ok":
                    return False
                from brainmarks.pipeline.extractor import extract_content
                content = fr.get("raw_html") or ""
                text = (extract_content(content) or {}).get("text") or content
                fresh = await pipeline.ingest_text(
                    url=bm["url"],
                    title=bm.get("title") or bm["url"],
                    text=text,
                    folder_path=bm.get("folder_path"),
                    source_type=bm.get("source_type") or "bookmark",
                )
                return fresh.get("status") == "active"
            except Exception:
                return False

        # Phase A: re-embed everything with stored text (fast).
        reindexed_count = 0
        processed = 0
        needs_fetch = []
        for bm in bookmarks:
            source = await sqlite_store.get_source(bm["id"])
            has_text = bool(source and source.get("extracted_text"))
            if has_text:
                ok = await _reembed(bm)
                if ok:
                    reindexed_count += 1
                processed += 1
                yield _json.dumps({"type": "progress", "done": processed, "total": total}) + "\n"
            else:
                needs_fetch.append(bm)

        # Phase B: re-check no-text dead/failed with bounded concurrency (#344).
        import asyncio as _asyncio
        sem = _asyncio.Semaphore(8)

        async def _worker(bm):
            async with sem:
                return await _refetch(bm)

        # Run up to 8 re-fetches concurrently; yield progress as each finishes.
        tasks = [(_asyncio.ensure_future(_worker(bm)), bm) for bm in needs_fetch]
        for coro in _asyncio.as_completed([t for t, _ in tasks]):
            try:
                ok = await coro
                if ok:
                    reindexed_count += 1
            except Exception:
                pass
            processed += 1
            yield _json.dumps({"type": "progress", "done": processed, "total": total}) + "\n"

        request.app.state.reindex_required = False
        yield _json.dumps({"type": "done", "reindexed_count": reindexed_count, "total": total}) + "\n"

    from starlette.responses import StreamingResponse
    return StreamingResponse(event_stream(), media_type="application/x-ndjson")
