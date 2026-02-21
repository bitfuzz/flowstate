"""Ollama/Qwen classification engine.

Judges whether the current activity aligns with the user's stated
intent.  Uses an LRU cache to avoid redundant inference on repeated
window/tab combinations.
"""

from __future__ import annotations

import functools
import json
import logging
import re
from typing import Optional
from urllib.parse import urlparse

import ollama as _ollama

from .models import ClassificationResult, Intent, WindowEvent

logger = logging.getLogger(__name__)

# Browser suffixes that appear in window titles and confuse the model
_BROWSER_TITLE_SUFFIXES = [
    " - Brave",
    " - Google Chrome",
    " - Microsoft Edge",
    " - Mozilla Firefox",
    " - Opera",
    " - Vivaldi",
    " - Arc",
]

# Known platforms/sites extracted from title suffixes
_SITE_SUFFIXES: dict[str, tuple[str, str]] = {
    # suffix → (platform_name, content_type)
    " - YouTube": ("YouTube", "video"),
    " - GitHub": ("GitHub", "code/repository"),
    " - Stack Overflow": ("Stack Overflow", "programming Q&A"),
    " - Reddit": ("Reddit", "social forum"),
    " - Twitter": ("Twitter/X", "social media"),
    " / Twitter": ("Twitter/X", "social media"),
    " / X": ("Twitter/X", "social media"),
    " - LinkedIn": ("LinkedIn", "professional network"),
    " | LinkedIn": ("LinkedIn", "professional network"),
    " - Instagram": ("Instagram", "social media"),
    " - Facebook": ("Facebook", "social media"),
    " - ChatGPT": ("ChatGPT", "AI assistant"),
    " | Hacker News": ("Hacker News", "tech news"),
    " - Medium": ("Medium", "blog/article"),
    " - DEV Community": ("DEV", "developer blog"),
    " - Wikipedia": ("Wikipedia", "encyclopedia"),
    " - Amazon": ("Amazon", "shopping"),
    " | Netflix": ("Netflix", "streaming/entertainment"),
    " - Twitch": ("Twitch", "streaming/entertainment"),
    " - Discord": ("Discord", "messaging"),
    " — Gmail": ("Gmail", "email"),
    " - Outlook": ("Outlook", "email"),
    " - Docs": ("Google Docs", "document"),
    " - Sheets": ("Google Sheets", "spreadsheet"),
    " | Notion": ("Notion", "notes/docs"),
}

# ---- Keyword-based platform detection (catches titles like
#      "Rentkar (@rentkar_app) • Instagram photos and videos" that
#      suffix matching misses) ----
_PLATFORM_KEYWORDS: list[tuple[str, str, str]] = [
    # (keyword_in_title_lower, platform, content_type)
    ("instagram", "Instagram", "social media"),
    ("facebook", "Facebook", "social media"),
    ("tiktok", "TikTok", "social media"),
    ("snapchat", "Snapchat", "social media"),
    ("twitter", "Twitter/X", "social media"),
    ("x.com", "Twitter/X", "social media"),
    ("reddit", "Reddit", "social forum"),
    ("netflix", "Netflix", "streaming/entertainment"),
    ("disney+", "Disney+", "streaming/entertainment"),
    ("hulu", "Hulu", "streaming/entertainment"),
    ("prime video", "Prime Video", "streaming/entertainment"),
    ("twitch", "Twitch", "streaming/entertainment"),
    ("youtube", "YouTube", "video"),
    ("amazon", "Amazon", "shopping"),
    ("ebay", "eBay", "shopping"),
    ("flipkart", "Flipkart", "shopping"),
    ("pinterest", "Pinterest", "social media"),
    ("whatsapp", "WhatsApp", "messaging"),
    ("telegram", "Telegram", "messaging"),
    ("discord", "Discord", "messaging"),
    ("github", "GitHub", "code/repository"),
    ("stack overflow", "Stack Overflow", "programming Q&A"),
    ("stackoverflow", "Stack Overflow", "programming Q&A"),
    ("chatgpt", "ChatGPT", "AI assistant"),
    ("linkedin", "LinkedIn", "professional network"),
]

# ---- Rule-based classification: bypass LLM for obvious cases ----
# Maps content_type to (score, category) — used when the platform is
# clearly identifiable and we don't need the LLM to guess.
_ALWAYS_DISTRACTING_TYPES: set[str] = {
    "social media",
    "streaming/entertainment",
    "shopping",
}
_ALWAYS_PRODUCTIVE_TYPES: set[str] = {
    "code editor",
    "IDE",
    "terminal",
    "programming Q&A",
    "code/repository",
}
# Types that are context-dependent (need LLM): video, social forum,
# professional network, messaging, blog/article, etc.

# Known desktop apps → (friendly name, category)
_KNOWN_APPS: dict[str, tuple[str, str]] = {
    "code.exe": ("VS Code", "code editor"),
    "devenv.exe": ("Visual Studio", "code editor"),
    "idea64.exe": ("IntelliJ IDEA", "code editor"),
    "pycharm64.exe": ("PyCharm", "code editor"),
    "webstorm64.exe": ("WebStorm", "code editor"),
    "rider64.exe": ("JetBrains Rider", "code editor"),
    "sublime_text.exe": ("Sublime Text", "code editor"),
    "notepad++.exe": ("Notepad++", "text editor"),
    "windowsterminal.exe": ("Windows Terminal", "terminal"),
    "cmd.exe": ("Command Prompt", "terminal"),
    "powershell.exe": ("PowerShell", "terminal"),
    "pwsh.exe": ("PowerShell", "terminal"),
    "discord.exe": ("Discord", "messaging"),
    "slack.exe": ("Slack", "messaging"),
    "teams.exe": ("Microsoft Teams", "messaging"),
    "spotify.exe": ("Spotify", "music player"),
    "youtube music.exe": ("YouTube Music", "music player"),
    "postman.exe": ("Postman", "API testing"),
    "figma.exe": ("Figma", "design tool"),
    "obsidian.exe": ("Obsidian", "note taking"),
    "notion.exe": ("Notion", "note taking"),
    "winword.exe": ("Microsoft Word", "document editor"),
    "excel.exe": ("Microsoft Excel", "spreadsheet"),
    "powerpnt.exe": ("PowerPoint", "presentation"),
    "antigravity.exe": ("Antigravity", "IDE"),
}


def _extract_context(app_name: str, window_title: str, is_browser: bool) -> dict[str, str]:
    """Extract structured context from raw app name and window title.

    Returns a dict with keys: app_label, content_title, platform, content_type.
    This preprocesses the messy window info into clean fields so the LLM
    only needs to judge relevance, not parse UI strings.
    """
    app_lower = app_name.lower()
    content_title = window_title
    platform = ""
    content_type = ""

    # 1. Identify the app
    if app_lower in _KNOWN_APPS:
        app_label, content_type = _KNOWN_APPS[app_lower]
    elif is_browser:
        app_label = app_name.replace(".exe", "").capitalize() + " (web browser)"
    else:
        app_label = app_name.replace(".exe", "")

    # 2. For browsers, strip browser suffix and detect platform from title
    if is_browser:
        for suffix in _BROWSER_TITLE_SUFFIXES:
            if content_title.endswith(suffix):
                content_title = content_title[: -len(suffix)]
                break
        # Detect known sites from remaining title (suffix match)
        for site_suffix, (site_name, site_type) in _SITE_SUFFIXES.items():
            if site_suffix in window_title:
                platform = site_name
                content_type = site_type
                if content_title.endswith(site_suffix):
                    content_title = content_title[: -len(site_suffix)]
                break

        # 2b. Keyword fallback — catches titles that don't use standard
        #     suffixes (e.g. "Rentkar • Instagram photos and videos")
        if not platform:
            title_lower = window_title.lower()
            for kw, plat, ctype in _PLATFORM_KEYWORDS:
                if kw in title_lower:
                    platform = plat
                    content_type = ctype
                    break

    # 3. For non-browser apps, extract useful info from title
    if not is_browser and content_type in ("code editor", "IDE"):
        for editor_suffix in [" - Visual Studio Code", " - Visual Studio", " — Antigravity"]:
            if content_title.endswith(editor_suffix):
                content_title = content_title[: -len(editor_suffix)]
                break

    # 4. Clean up
    content_title = content_title.strip(" -–—|")

    return {
        "app_label": app_label,
        "content_title": content_title or "(empty)",
        "platform": platform,
        "content_type": content_type,
    }

# System message — strict, with few-shot examples to anchor the small model
_SYSTEM_MESSAGE = """\
You are a strict focus-rating bot. You decide if what is on the user's screen matches their stated goal.
Reply ONLY with a JSON object. No other text.

Format: {"alignment_score": <float>, "category": "<on_task|related|neutral|distracting>", "reasoning": "<one sentence>"}

RULES:
1. READ the "Content title" and "Platform" fields CAREFULLY. Base your judgment on THOSE, not the app name.
2. Social media (Instagram, Facebook, TikTok, Twitter, Snapchat, Pinterest) is ALWAYS distracting (score 0.1) unless the goal explicitly involves social media.
3. Shopping sites (Amazon, eBay) are ALWAYS distracting (score 0.1) unless the goal involves shopping.
4. Streaming/entertainment (Netflix, Twitch, Disney+) is ALWAYS distracting (score 0.1).
5. YouTube is distracting (0.2) UNLESS the video title clearly relates to the goal (then 0.7).
6. Code editors and terminals are on_task (0.9) when the goal involves coding.
7. Documentation, tutorials, and Stack Overflow are on_task (0.8) for coding goals.
8. Music players are neutral (0.5).
9. Reddit is distracting (0.2) unless the subreddit clearly relates to the goal.

EXAMPLES:
Goal: "Learn Python programming"
App: Brave | Title: "Instagram Reels" | Platform: Instagram → {"alignment_score": 0.1, "category": "distracting", "reasoning": "Instagram is social media, unrelated to learning Python."}
App: VS Code | Title: "main.py - myproject" → {"alignment_score": 0.9, "category": "on_task", "reasoning": "Editing Python code directly supports the coding goal."}
App: Brave | Title: "Python Tutorial - W3Schools" → {"alignment_score": 0.8, "category": "on_task", "reasoning": "Python tutorial directly supports learning Python."}
App: Brave | Title: "Amazon.com: Electronics" → {"alignment_score": 0.1, "category": "distracting", "reasoning": "Shopping is unrelated to learning Python."}"""

# User message template — pre-parsed structured fields
_USER_TEMPLATE = """\
Goal: {description}
App: {app_label}
Content title: {content_title}
Platform: {platform}
Content type: {content_type}
URL: {url}

Respond with JSON only."""

_FALLBACK = ClassificationResult(
    alignment_score=0.5,
    category="neutral",
    reasoning="Classification unavailable",
)


class Classifier:
    """Classify activity alignment using a local Ollama model."""

    _CACHE_MAX = 1000

    def __init__(self, host: str = "http://localhost:11434", model: str = "qwen3:0.6b") -> None:
        self._host = host
        self._model = model
        self._client = _ollama.Client(host=host)
        self._cache: dict[str, ClassificationResult] = {}

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def validate_connection(self) -> bool:
        """Return ``True`` if Ollama is reachable and the model is available."""
        try:
            models = self._client.list()
            available = [m.model for m in models.models]  # type: ignore[union-attr]
            # Accept prefix matches (e.g. "qwen3:0.6b" matches "qwen3:0.6b-q4_0")
            found = any(self._model in name for name in available)
            if not found:
                logger.warning(
                    "Model '%s' not found.  Available: %s",
                    self._model,
                    ", ".join(available) or "(none)",
                )
            return found
        except Exception as exc:
            logger.error("Cannot reach Ollama at %s: %s", self._host, exc)
            return False

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------

    def classify(
        self,
        intent: Intent,
        event: WindowEvent,
        tab_url: str | None = None,
    ) -> ClassificationResult:
        """Classify how well *event* aligns with *intent*."""
        url = tab_url or ""
        # Try cache first
        cache_key = self._cache_key(intent, event, url)
        cached = self._cached_classify(cache_key)
        if cached is not None:
            return cached

        # Pre-parse window info into structured context
        ctx = _extract_context(event.app_name, event.window_title, event.is_browser)

        # --- Rule-based fast path for obvious cases ---
        rule_result = self._rule_based_classify(ctx, intent)
        if rule_result is not None:
            logger.info(
                "Rule-based → %s (%.2f) %s",
                rule_result.category, rule_result.alignment_score, rule_result.reasoning,
            )
            self._put_cache(cache_key, rule_result)
            return rule_result

        # --- LLM classification for ambiguous cases ---
        user_msg = _USER_TEMPLATE.format(
            description=intent.description,
            app_label=ctx["app_label"],
            content_title=ctx["content_title"],
            platform=ctx["platform"] or "N/A",
            content_type=ctx["content_type"] or "N/A",
            url=url or "N/A",
        )

        try:
            response = self._client.chat(
                model=self._model,
                messages=[
                    {"role": "system", "content": _SYSTEM_MESSAGE},
                    {"role": "user", "content": user_msg},
                ],
                format="json",
                stream=False,
                options={"temperature": 0.0, "num_predict": 256, "num_ctx": 2048},
                think=True,  # disabled for speed + determinism
            )
            raw = response.message.content if hasattr(response, "message") else ""
            logger.info("Ollama raw → %s", (raw or "")[:300])
            result = self._parse_response(raw or "")
        except Exception:
            logger.exception("Ollama classification failed")
            result = _FALLBACK

        # --- Post-LLM guardrails: clamp score if platform is known ---
        result = self._apply_guardrails(result, ctx)

        self._put_cache(cache_key, result)
        return result

    # ------------------------------------------------------------------
    # Rule-based classification (bypass LLM for obvious cases)
    # ------------------------------------------------------------------

    @staticmethod
    def _rule_based_classify(
        ctx: dict[str, str], intent: Intent
    ) -> ClassificationResult | None:
        """Return an immediate result for clear-cut cases, or None to
        fall through to the LLM."""
        ctype = ctx["content_type"]
        platform = ctx["platform"]
        app_label = ctx["app_label"]
        content_title = ctx["content_title"]
        goal_lower = intent.description.lower()

        # -- Known distractions --
        if ctype in _ALWAYS_DISTRACTING_TYPES:
            # Exception: if the goal explicitly mentions the platform
            if platform and platform.lower() in goal_lower:
                return None  # let LLM decide
            return ClassificationResult(
                alignment_score=0.1,
                category="distracting",
                reasoning=f"{platform or content_title} ({ctype}) is not related to the goal.",
            )

        # -- Known productive apps (when goal involves coding/work) --
        _coding_keywords = {"code", "coding", "program", "develop", "learn", "build", "debug", "python", "javascript", "web", "app", "software"}
        goal_is_coding = any(kw in goal_lower for kw in _coding_keywords)

        if ctype in _ALWAYS_PRODUCTIVE_TYPES and goal_is_coding:
            return ClassificationResult(
                alignment_score=0.9,
                category="on_task",
                reasoning=f"{app_label} ({ctype}) directly supports the coding goal.",
            )

        # -- Music players are always neutral --
        if ctype == "music player":
            return ClassificationResult(
                alignment_score=0.5,
                category="neutral",
                reasoning=f"{app_label} is a music player — neutral background activity.",
            )

        # -- The app itself (FocusFlow) --
        if "focusflow" in content_title.lower() or "focusflow" in app_label.lower():
            return ClassificationResult(
                alignment_score=0.5,
                category="neutral",
                reasoning="FocusFlow is the focus app itself — neutral.",
            )

        return None  # ambiguous → let LLM decide

    # ------------------------------------------------------------------
    # Post-LLM guardrails
    # ------------------------------------------------------------------

    @staticmethod
    def _apply_guardrails(
        result: ClassificationResult, ctx: dict[str, str]
    ) -> ClassificationResult:
        """Clamp LLM scores when the detected platform contradicts them."""
        ctype = ctx["content_type"]
        platform = ctx["platform"]

        # If we identified a distracting platform but LLM still said on_task,
        # override (the small model hallucinates on_task for everything)
        if ctype in _ALWAYS_DISTRACTING_TYPES and result.alignment_score > 0.3:
            return ClassificationResult(
                alignment_score=0.15,
                category="distracting",
                reasoning=f"{platform or ctx['content_title']} ({ctype}) is distracting — LLM score overridden.",
            )

        return result

    # ------------------------------------------------------------------
    # LRU cache helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _cache_key(intent: Intent, event: WindowEvent, url: str) -> str:
        """Build a deterministic string key for caching."""
        domain = ""
        if url:
            try:
                domain = urlparse(url).netloc
            except Exception:
                pass
        title_prefix = event.window_title[:60]
        return f"{intent.id}|{intent.description[:40]}|{event.app_name}|{title_prefix}|{domain}"

    def clear_cache(self) -> None:
        """Drop all cached classifications (call on session end)."""
        self._cache.clear()
        logger.debug("Classification cache cleared")

    def _cached_classify(self, key: str) -> ClassificationResult | None:
        return self._cache.get(key)

    def _put_cache(self, key: str, result: ClassificationResult) -> None:
        if len(self._cache) >= self._CACHE_MAX:
            # Evict oldest quarter
            keys = list(self._cache.keys())
            for k in keys[: len(keys) // 4]:
                del self._cache[k]
        self._cache[key] = result

    # ------------------------------------------------------------------
    # Response parsing
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_response(raw: str) -> ClassificationResult:
        """Parse the JSON response from the model, with fallbacks."""
        # Strip qwen3 <think>...</think> tags if present
        cleaned = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()
        if not cleaned:
            cleaned = raw.strip()

        try:
            data = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError):
            # Try extracting JSON from mixed text
            match = re.search(r"\{[^{}]*\}", cleaned)
            if match:
                try:
                    data = json.loads(match.group())
                except (json.JSONDecodeError, TypeError):
                    logger.warning("Failed to parse Ollama JSON: %s", raw[:200])
                    return _FALLBACK
            else:
                logger.warning("Failed to parse Ollama JSON: %s", raw[:200])
                return _FALLBACK

        try:
            score = float(data.get("alignment_score", 0.5))
            score = max(0.0, min(1.0, score))

            category = data.get("category", "neutral")
            if category not in ("on_task", "related", "neutral", "distracting"):
                category = "neutral"

            # --- Enforce score ↔ category consistency ---
            # The small model often returns contradictory pairs like
            # score=0.0 + category="neutral".  Override using the score
            # as the source of truth (it's more granular).
            if score >= 0.7 and category in ("neutral", "distracting"):
                category = "on_task"
            elif 0.4 <= score < 0.7 and category in ("on_task", "distracting"):
                category = "related" if score >= 0.5 else "neutral"
            elif score < 0.3 and category in ("on_task", "related", "neutral"):
                category = "distracting"

            reasoning = str(data.get("reasoning", ""))

            return ClassificationResult(
                alignment_score=score,
                category=category,  # type: ignore[arg-type]
                reasoning=reasoning,
            )
        except Exception:
            logger.warning("Malformed classification data: %s", data)
            return _FALLBACK
