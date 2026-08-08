import json
import logging
from typing import List, Optional

import litellm

from brainmarks.config import Settings, resolve_litellm_model, resolve_litellm_base_url


logger = logging.getLogger(__name__)

TAG_PROMPT = """You are a categorization system. Given a source's title and URL, assign it to ONE
primary category from the taxonomy below. A second category may be added ONLY if it is clearly
also relevant.

Taxonomy:
{taxonomy}

Rules:
- Pick the single best-matching category as the primary (first in your answer).
- Never invent categories outside the taxonomy.
- If no category is a confident match, return an empty array (the source is "Uncategorized").
- You may include at most one optional second category.

Respond with ONLY a JSON array of strings, e.g. ["python"] or ["python", "ai"].
Do not include any text outside the JSON array."""

SUGGEST_PROMPT = """You are building a category taxonomy for a user's bookmark library.
Based on the sample sources below, propose 8 to 12 broad, useful topic categories that would
group these sources by subject (not by source type). Categories should be short lowercase
names or short phrases, e.g. "python", "ai", "system-design".

Sample sources:
{samples}

Respond with ONLY a JSON array of category names, e.g. ["python", "ai", "web", "databases"].
Do not include any text outside the JSON array."""

MAX_INPUT_CHARS = 2000
MAX_SUGGEST_SAMPLES = 25
MAX_SUGGEST_CHARS_PER_SAMPLE = 400


class Tagger:
    """LLM categorization chain: title+URL only, always uses the main LLM (#280).

    Classifying from title (+URL) is fast and cheap — enough signal for a single
    primary category. Content is never sent to the LLM for tagging. Assignment is
    best-effort: failures log a reason and yield no category (never blocks ingestion).
    """

    def __init__(self, settings: Settings):
        self._enabled = settings.tagging_enabled
        model = resolve_litellm_model(settings.llm_provider, settings.llm_model)
        self._model = model
        base = settings.llm_base_url
        self._base_url = resolve_litellm_base_url(settings.llm_provider, base)
        self._api_key = settings.llm_api_key

    async def tag(self, title: str = "", url: str = "", text: str = "", taxonomy: Optional[List[str]] = None) -> List[str]:
        """Assign 1-2 categories from `taxonomy` (primary first) using title+URL only.

        Empty taxonomy, empty title+URL, or empty result → source is 'Uncategorized' ([])."""
        if not self._enabled:
            return []
        taxonomy = [c for c in (taxonomy or []) if c and str(c).strip()]
        if not taxonomy:
            return []
        if not (title or "").strip() and not (url or "").strip():
            return []
        content = f"Title: {title or ''}\nURL: {url or ''}"
        try:
            res = await litellm.acompletion(
                model=self._model,
                messages=[
                    {"role": "system", "content": TAG_PROMPT.format(taxonomy="\n".join(f"- {t}" for t in taxonomy))},
                    {"role": "user", "content": content},
                ],
                api_base=self._base_url,
                api_key=self._api_key,
                temperature=0.0,
            )
            return self._parse(res, taxonomy)
        except Exception as e:
            logger.warning("tagging failed for %s: %s (ingesting without category)", url, e)
            return []

    async def suggest_taxonomy(self, samples: List[str]) -> List[str]:
        """Propose ~8-12 categories from a corpus sample (used at first enable)."""
        if not self._enabled:
            return []
        if not samples:
            return []
        clipped = [s[:MAX_SUGGEST_CHARS_PER_SAMPLE] for s in samples][:MAX_SUGGEST_SAMPLES]
        sample_block = "\n\n---\n\n".join(f"Source {i+1}:\n{s}" for i, s in enumerate(clipped))
        try:
            res = await litellm.acompletion(
                model=self._model,
                messages=[
                    {"role": "system", "content": SUGGEST_PROMPT.format(samples=sample_block)},
                    {"role": "user", "content": "Propose the taxonomy now."},
                ],
                api_base=self._base_url,
                api_key=self._api_key,
                temperature=0.3,
            )
            return self._parse(res, taxonomy=None)
        except Exception as e:
            logger.warning("taxonomy suggestion failed: %s", e)
            return []

    @staticmethod
    def _parse(res, taxonomy: Optional[List[str]] = None) -> List[str]:
        content = ""
        if res and getattr(res, "choices", None) and getattr(res.choices[0], "message", None):
            content = getattr(res.choices[0].message, "content", "") or ""
        content = str(content or "").strip()
        raw: List[str] = []
        try:
            start = content.find("[")
            end = content.rfind("]")
            data = json.loads(content[start:end + 1])
            if isinstance(data, list):
                raw = [str(t).strip().lower() for t in data if str(t).strip()]
        except Exception:
            raw = [p.strip().lower() for p in content.strip("[]").split(",") if p.strip()]

        if taxonomy is not None:
            known = set(t.lower() for t in taxonomy if t and str(t).strip())
            raw = [t for t in raw if t in known]
        return raw[:2]
