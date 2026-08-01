from pathlib import Path
from typing import Optional
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse

from brainmarks import __version__
from brainmarks.config import Settings, load_settings
from brainmarks.routes import health


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    if settings is None:
        settings = load_settings()

    app = FastAPI(
        title="BrainMarks API",
        version=__version__,
        description="Local-first agentic bookmark RAG and knowledge base backend",
    )

    app.state.settings = settings

    # Register routes
    app.include_router(health.router)

    # Mount static webapp if dist directory exists
    webapp_dist = Path(__file__).parent.parent.parent / "webapp" / "dist"
    if webapp_dist.exists() and webapp_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(webapp_dist), html=True), name="webapp")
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
