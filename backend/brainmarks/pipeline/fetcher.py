import asyncio
from typing import Dict, Any, Optional
import httpx


async def fetch_url(
    url: str,
    max_retries: int = 3,
    backoff_factor: float = 0.5,
    timeout: float = 10.0
) -> Dict[str, Any]:
    """Fetch a page with retries + backoff.

    For bulk reindex reachability checks, use `fetch_url_fast` (single attempt,
    short timeout) so re-indexing hundreds of dead/failed URLs doesn't pile up
    full retry timeouts (#344).
    """
    headers = {
        "User-Agent": "BrainMarks/0.1.0 (+https://github.com/Akshxdev/BrainMarks)"
    }

    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout, headers=headers) as client:
        last_error: Optional[Exception] = None

        for attempt in range(1, max_retries + 1):
            try:
                response = await client.get(url)
                status_code = response.status_code

                if status_code == 200:
                    return {
                        "status": "ok",
                        "http_status": 200,
                        "raw_html": response.text,
                        "error_message": None
                    }
                elif status_code == 404:
                    return {
                        "status": "dead",
                        "http_status": 404,
                        "raw_html": response.text if response.text else "",
                        "error_message": "Page not found (404)"
                    }
                elif 400 <= status_code < 500:
                    return {
                        "status": "dead" if status_code == 410 else "failed",
                        "http_status": status_code,
                        "raw_html": response.text if response.text else "",
                        "error_message": f"Client HTTP error ({status_code})"
                    }
                elif status_code >= 500:
                    # 5xx server error: retry
                    if attempt < max_retries:
                        await asyncio.sleep(backoff_factor * (2 ** (attempt - 1)))
                        continue
                    return {
                        "status": "failed",
                        "http_status": status_code,
                        "raw_html": response.text if response.text else "",
                        "error_message": f"Server HTTP error ({status_code}) after {max_retries} attempts"
                    }

            except Exception as e:
                last_error = e
                if attempt < max_retries:
                    await asyncio.sleep(backoff_factor * (2 ** (attempt - 1)))
                    continue

        return {
            "status": "failed",
            "http_status": None,
            "raw_html": "",
            "error_message": str(last_error) if last_error else "Network connection error"
        }


async def fetch_url_fast(url: str, timeout: float = 3.0) -> Dict[str, Any]:
    """Single-attempt, short-timeout fetch for bulk reachability checks (#344).

    Used during reindex to re-check dead/failed bookmarks quickly — one attempt,
    3s cap, no retries. A reachable URL comes back 'ok'; anything else is
    'failed'/'dead' without burning minutes on retries.
    """
    return await fetch_url(url, max_retries=1, backoff_factor=0.0, timeout=timeout)
