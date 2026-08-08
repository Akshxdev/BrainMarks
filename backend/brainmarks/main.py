from contextlib import asynccontextmanager
import asyncio
import logging
import os
from pathlib import Path
from typing import Optional, List, Any
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)
from fastapi.responses import HTMLResponse

from brainmarks import __version__
from brainmarks.config import Settings, load_settings
from brainmarks.routes import health, bookmarks, search, chat, admin, documents, memory, session, approve, duplicates, graph, digests, categories, traces, evals, sessions, guardrails
from brainmarks.db.sqlite import SQLiteStore
from brainmarks.db.vector import VectorStore
from brainmarks.pipeline.ingest import IngestionPipeline
from brainmarks.pipeline.tagger import Tagger
from brainmarks.retrieval.hybrid import HybridRetriever
from brainmarks.retrieval.session import SessionIndex
from brainmarks.memory.store import LocalMemory
from brainmarks.memory.mem0_store import Mem0Memory
from brainmarks.memory.graph_store import GraphMemory
from brainmarks.mcp_server import create_mcp_server
from brainmarks.mcp_client import McpToolRegistry, build_external_tools
from brainmarks.traces import TraceStore, LangfuseExporter
from brainmarks.sessions import SessionStore
from brainmarks.guardrails import GuardrailStore
from brainmarks.evals import EvalStore
from brainmarks.caches import CacheStore, CacheConfig
from brainmarks.middleware import TokenAuthMiddleware


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    if settings is None:
        settings = load_settings()

    # Force CPU for sentence-transformers before any model loads (#233): some GPUs
    # (compute capability < 7.5) aren't supported by the installed torch build and
    # hang on CUDA. CPU is reliable everywhere and embeddings are small.
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")

    db_path = settings.data_dir / "brainmarks.db"
    chroma_dir = settings.data_dir / "chroma"

    sqlite_store = SQLiteStore(db_path)
    cache_store = CacheStore(settings.data_dir / "caches.db")
    cache_config = CacheConfig(
        embedding_enabled=settings.cache_embedding,
        retrieval_enabled=settings.cache_retrieval,
        answer_enabled=settings.cache_answer,
        answer_ttl_hours=settings.cache_answer_ttl_hours,
        live_tools_enabled=settings.cache_live_tools,
        live_tools_ttl_hours=settings.cache_live_tools_ttl_hours,
    )
    vector_store = VectorStore(
        chroma_dir=chroma_dir,
        embedding_model_name=settings.embedding_model,
        embedding_provider=settings.embedding_provider,
        embedding_base_url=settings.embedding_base_url,
        embedding_api_key=settings.embedding_api_key,
        cache=cache_store if settings.cache_embedding else None,
    )
    tagger = Tagger(settings)
    pipeline = IngestionPipeline(sqlite_store=sqlite_store, vector_store=vector_store, tagger=tagger, cache=cache_store)
    retriever = HybridRetriever(vector_store=vector_store, sqlite_store=sqlite_store, cache=cache_store, cache_config=cache_config)
    memory_store = None
    if settings.memory_enabled:
        if settings.cognee_enabled:
            memory_store = GraphMemory(data_dir=settings.data_dir / "memory")
        elif settings.memory_backend == "mem0":
            try:
                memory_store = Mem0Memory(
                    data_dir=settings.data_dir / "memory",
                    llm_provider=settings.llm_provider,
                    llm_model=settings.llm_model,
                    llm_base_url=settings.llm_base_url,
                    llm_api_key=settings.llm_api_key,
                    embedding_model=settings.embedding_model,
                )
            except ImportError as e:
                # mem0 is an optional extra (#297). If the backend is requested
                # but the package isn't installed, degrade to local memory with a
                # clear warning instead of crashing the server.
                logger.warning(
                    "MEMORY_BACKEND=mem0 requested but mem0 extra not installed (%s) — "
                    "falling back to local memory. Install with: uv tool install brainmarks-agent --extra mem0",
                    e,
                )
                memory_store = LocalMemory(
                    data_dir=settings.data_dir / "memory",
                    embedding_fn=getattr(vector_store, "_embedding_fn", None)
                )
        else:
            memory_store = LocalMemory(
                data_dir=settings.data_dir / "memory",
                embedding_fn=getattr(vector_store, "_embedding_fn", None)
            )
    session_index = SessionIndex(embedding_fn=getattr(vector_store, "_embedding_fn", None))
    retriever.session_index = session_index
    trace_store = TraceStore()
    session_store = SessionStore()
    guardrail_store = GuardrailStore(settings.data_dir / "guardrails.db")
    langfuse_exporter = LangfuseExporter(
        host=settings.langfuse_host,
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
    )
    eval_store = EvalStore(settings.data_dir / "eval_results.json")

    mcp_server = create_mcp_server(
        retriever=retriever,
        sqlite_store=sqlite_store,
        memory=memory_store,
        pipeline=pipeline,
    ) if settings.mcp_enabled else None

    mcp_registry = McpToolRegistry()
    external_tools: List[Any] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Startup
        await sqlite_store.init_db()
        if memory_store is not None:
            await memory_store.init_db()

        # Optional Streamable HTTP MCP server (localhost-only by default)
        mcp_task = None
        if mcp_server is not None and settings.mcp_http_enabled:
            mcp_task = asyncio.create_task(
                mcp_server.run_http_async(host="127.0.0.1", port=settings.mcp_http_port)
            )

        # Build external MCP tools from configured servers (P2-D2); failures degrade gracefully.
        nonlocal external_tools
        external_tools = await build_external_tools(
            mcp_registry,
            [s.model_dump() for s in settings.mcp_servers],
        )

        # Background dead-link probe (P2-F1) — opt-in schedule.
        probe_task = None
        if settings.dead_link_probe_enabled:
            from brainmarks.probe import run_probe_pass
            import asyncio as _asyncio

            async def _probe_loop():
                while True:
                    await _asyncio.sleep(settings.dead_link_probe_interval_hours * 3600)
                    try:
                        await run_probe_pass(sqlite_store)
                    except Exception:
                        pass

            probe_task = _asyncio.create_task(_probe_loop())

        # Background digest scheduler (P2-H3) — opt-in.
        digest_task = None
        if settings.digest_enabled:
            from brainmarks.digests import generate_digest, recent_topics
            import asyncio as _asyncio

            async def _digest_loop():
                while True:
                    await _asyncio.sleep(settings.digest_interval_hours * 3600)
                    try:
                        topics = await recent_topics(sqlite_store, settings.digest_topics or [])
                        await generate_digest(sqlite_store, topics, settings=settings, retriever=retriever)
                    except Exception:
                        pass

            digest_task = _asyncio.create_task(_digest_loop())

        # Check embedding model swap
        stored_model = await sqlite_store.get_system_metadata("embedding_model")
        if VectorStore.check_embedding_model_swap(settings.embedding_model, stored_model):
            app.state.reindex_required = True
        else:
            app.state.reindex_required = False

        await sqlite_store.set_system_metadata("embedding_model", settings.embedding_model)

        # Background embedding warm-up (#330): the local embedding model loads
        # lazily (instant boot), but if the user never triggers an embed (e.g. a
        # simple question that needs no retrieval), /health keeps reporting
        # embedding_ready=false and the 'Initializing models…' banner never hides.
        # Kick off one warm-up embed so the flag flips shortly after boot.
        warmup_task = None
        if vector_store is not None and not vector_store.embedding_ready:
            async def _warmup():
                try:
                    # Use a unique string so a cached warmup embedding can never
                    # short-circuit the lazy load (#330) — the model must actually
                    # load for embedding_ready to flip.
                    import uuid as _uuid
                    await asyncio.to_thread(vector_store._embedding_fn, [f"warmup-{_uuid.uuid4().hex}"])
                    logger.info("Embedding model warmed up in background.")
                except Exception as e:
                    logger.warning("Embedding warm-up failed: %s", e)
            warmup_task = asyncio.create_task(_warmup())

        yield

        # Shutdown
        if warmup_task is not None:
            warmup_task.cancel()
            try:
                await warmup_task
            except (asyncio.CancelledError, Exception):
                pass
        if mcp_task is not None:
            mcp_task.cancel()
            try:
                await mcp_task
            except (asyncio.CancelledError, Exception):
                pass
        if probe_task is not None:
            probe_task.cancel()
            try:
                await probe_task
            except (asyncio.CancelledError, Exception):
                pass
        if digest_task is not None:
            digest_task.cancel()
            try:
                await digest_task
            except (asyncio.CancelledError, Exception):
                pass
        await mcp_registry.close()
        await sqlite_store.close()

    app = FastAPI(
        title="BrainMarks API",
        version=__version__,
        description="Local-first agentic bookmark RAG and knowledge base backend",
        lifespan=lifespan
    )

    # Scoped CORS for local development (Vite dev server :5173 & same-origin :8008)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8008",
            "http://127.0.0.1:8008"
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Remote-mode token auth (P2-G1): localhost is zero-auth; non-localhost
    # requires a valid bearer token (Authorization header or ?token=).
    app.add_middleware(TokenAuthMiddleware)

    app.state.settings = settings
    app.state.sqlite_store = sqlite_store
    app.state.vector_store = vector_store
    app.state.pipeline = pipeline
    app.state.retriever = retriever
    app.state.memory = memory_store
    app.state.session_index = session_index
    app.state.mcp_server = mcp_server
    app.state.mcp_registry = mcp_registry
    app.state.external_tools = external_tools
    app.state.tool_registry = {}
    app.state.digest_progress = {"status": "idle"}
    app.state.category_retag_progress = {"status": "idle"}
    app.state.trace_store = trace_store
    app.state.session_store = session_store
    app.state.guardrail_store = guardrail_store
    app.state.langfuse_exporter = langfuse_exporter
    app.state.eval_store = eval_store
    app.state.cache_store = cache_store
    app.state.cache_config = cache_config
    app.state.reindex_required = False

    # Register routes
    app.include_router(health.router)
    app.include_router(bookmarks.router)
    app.include_router(documents.router)
    app.include_router(session.router)
    app.include_router(search.router)
    app.include_router(chat.router)
    app.include_router(admin.router)
    app.include_router(memory.router)
    app.include_router(approve.router)
    app.include_router(duplicates.router)
    app.include_router(graph.router)
    app.include_router(digests.router)
    app.include_router(categories.router)
    app.include_router(traces.router)
    app.include_router(sessions.router)
    app.include_router(guardrails.router)
    app.include_router(evals.router)

    # Mount static webapp: installed package static dir first, dev repo path as fallback
    package_static = Path(__file__).parent / "static"
    dev_static = Path(__file__).parent.parent.parent / "webapp" / "dist"

    if package_static.exists() and package_static.is_dir() and (package_static / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(package_static), html=True), name="webapp")
    elif dev_static.exists() and dev_static.is_dir() and (dev_static / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dev_static), html=True), name="webapp")
    else:

        # Fallback root page when webapp is not yet built
        @app.get("/", response_class=HTMLResponse)
        async def root_fallback():
            return f"""
            <!DOCTYPE html>
            <html>
            <head>
                <title>BrainMarks Backend</title>
                <style>
                    body {{ font-family: system-ui, sans-serif; padding: 2rem; max-width: 600px; margin: 0 auto; }}
                    .card {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 1.5rem; background: #f8fafc; }}
                    code {{ background: #e2e8f0; padding: 0.2rem 0.4rem; border-radius: 4px; }}
                </style>
            </head>
            <body>
                <div class="card">
                    <h1>BrainMarks Backend v{__version__}</h1>
                    <p>Status: <strong>Online</strong></p>
                    <p>Health Endpoint: <a href="/health"><code>/health</code></a></p>
                    <p>Privacy Mode: <code>{settings.privacy_mode}</code></p>
                </div>
            </body>
            </html>
            """

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("brainmarks.main:app", host="127.0.0.1", port=8008, reload=True)
