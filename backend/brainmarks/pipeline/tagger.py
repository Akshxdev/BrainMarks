import json
import logging
from typing import List, Optional

import litellm

from brainmarks.config import Settings


logger = logging.getLogger(__name__)

TAG_PROMPT = """You are a bookmark tagging system. Given a bookmark's title, URL, and a content
excerpt, assign 1 to 3 short topic tags (lowercase; single words or short phrases, e.g.
"python", "machine-learning", "system-design").
Respond with ONLY a JSON array of strings, e.g. ["python", "web-framework"].
Do not include any text outside the JSON array."""

MAX_INPUT_CHARS = 2000


class Tagger:
    """LLM tagging chain: dedicated tagger model when configured, else main-LLM fallback.

    Tagging is best-effort: failures log a reason and yield no tags (never blocks ingestion).
    """

    def __init__(self, settings: Settings):
        self._enabled = settings.tagging_enabled
        model = settings.tagger_model or settings.llm_model
        # LiteLLM requires provider-prefixed model strings for non-ollama/custom providers.
        provider = (settings.llm_provider or "").lower()
        if provider not in ("ollama", "custom", "") and not model.startswith(f"{provider}/"):
            model = f"{provider}/{model}"
        self._model = model
        self._base_url = settings.tagger_base_url or settings.llm_base_url
        self._api_key = settings.llm_api_key

    async def tag(self, title: str = "", url: str = "", text: str = "") -> List[str]:
        if not self._enabled:
            return []
        snippet = (text or "")[:MAX_INPUT_CHARS]
        content = f"Title: {title or ''}\nURL: {url or ''}\nContent:\n{snippet}"
        try:
            res = await litellm.acompletion(
                model=self._model,
                messages=[
                    {"role": "system", "content": TAG_PROMPT},
                    {"role": "user", "content": content},
                ],
                api_base=self._base_url,
                api_key=self._api_key,
                temperature=0.0,
            )
            return self._parse(res)
        except Exception as e:
            logger.warning("tagging failed for %s: %s (ingesting without tags)", url, e)
            return []

    @staticmethod
    def _parse(res) -> List[str]:
        content = ""
        if res and getattr(res, "choices", None) and getattr(res.choices[0], "message", None):
            content = getattr(res.choices[0].message, "content", "") or ""
        content = str(content or "").strip()
        try:
            start = content.find("[")
            end = content.rfind("]")
            data = json.loads(content[start:end + 1])
            if isinstance(data, list):
                return [str(t).strip().lower() for t in data if str(t).strip()][:3]
        except Exception:
            pass
        raw = [p.strip().lower() for p in content.strip("[]").split(",") if p.strip()]
        return raw[:3]
