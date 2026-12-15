"""Provider-independent AI adapter.

Supports any OpenAI-compatible endpoint and Gemini-compatible endpoints. When no
provider is configured the platform keeps working: imports fall back to
deterministic parsing and AI Studio reports a clear configuration error.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

import httpx

from ..config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are an expert NEET (India) question setter. Produce original multiple-choice questions "
    "that are factually correct, unambiguous, and aligned to the requested syllabus topic. "
    "Return ONLY a JSON array. Each item: "
    '{"stem": str, "options": [{"key": "A", "text": str}, ...4 options], '
    '"correct_keys": ["A"], "explanation": str, "difficulty": "easy|medium|hard"}. '
    "Do not copy existing copyrighted questions."
)


class AIEngine:
    def __init__(self) -> None:
        self.provider = (settings.ai_provider or "none").lower()
        self.api_key = settings.ai_api_key
        self.model = settings.ai_model
        self.base_url = settings.ai_base_url

    @property
    def configured(self) -> bool:
        return self.provider in {"openai", "gemini"} and bool(self.api_key) and bool(self.model)

    def status(self) -> Dict[str, Any]:
        return {
            "provider": self.provider,
            "configured": self.configured,
            "model": self.model or None,
            "mode": "provider" if self.configured else "rules-only",
        }

    def _payload(self, subject: str, chapter: str, topic: str, difficulty: str,
                 count: int, reference: Optional[str]) -> str:
        reference_block = f"\n\nAuthorized reference material:\n{reference[:6000]}" if reference else ""
        return (
            f"Subject: {subject}\nChapter: {chapter}\nTopic: {topic or chapter}\n"
            f"Difficulty: {difficulty}\nCount: {count}\n"
            f"Write {count} single-correct MCQs with 4 options each.{reference_block}"
        )

    async def generate_questions(
        self,
        *,
        subject: str,
        chapter: str,
        topic: str = "",
        difficulty: str = "medium",
        count: int = 5,
        reference: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not self.configured:
            raise RuntimeError(
                "AI provider is not configured. Set AI_PROVIDER, AI_API_KEY and AI_MODEL "
                "to enable generation."
            )
        prompt = self._payload(subject, chapter, topic, difficulty, count, reference)
        if self.provider == "gemini":
            raw = await self._call_gemini(prompt)
        else:
            raw = await self._call_openai(prompt)
        return self._parse(raw)

    async def _call_openai(self, prompt: str) -> str:
        base = (self.base_url or "https://api.openai.com/v1").rstrip("/")
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "temperature": 0.4,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]

    async def _call_gemini(self, prompt: str) -> str:
        base = (self.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        async with httpx.AsyncClient(timeout=settings.ai_timeout_seconds) as client:
            response = await client.post(
                f"{base}/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key},
                json={
                    "contents": [{"parts": [{"text": f"{SYSTEM_PROMPT}\n\n{prompt}"}]}],
                    "generationConfig": {"temperature": 0.4},
                },
            )
            response.raise_for_status()
            data = response.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]

    def _parse(self, raw: str) -> List[Dict[str, Any]]:
        text = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if fence:
            text = fence.group(1).strip()
        if not text.startswith("["):
            start, end = text.find("["), text.rfind("]")
            if start >= 0 and end > start:
                text = text[start : end + 1]
        items = json.loads(text)
        validated: List[Dict[str, Any]] = []
        for item in items if isinstance(items, list) else []:
            stem = str(item.get("stem", "")).strip()
            options = item.get("options") or []
            keys = [str(key).upper() for key in (item.get("correct_keys") or [])]
            if len(stem) < 10 or len(options) < 2 or not keys:
                continue
            keys_in_options = {option.get("key", "").upper() for option in options}
            if not set(keys).issubset(keys_in_options):
                continue
            validated.append(
                {
                    "stem": stem,
                    "options": [
                        {"key": str(option.get("key", chr(65 + i))).upper(),
                         "text": str(option.get("text", "")).strip()}
                        for i, option in enumerate(options)
                    ],
                    "correct_keys": keys,
                    "explanation": str(item.get("explanation", "")).strip() or None,
                    "difficulty": str(item.get("difficulty", "medium")).lower()
                    if str(item.get("difficulty", "medium")).lower() in {"easy", "medium", "hard"}
                    else "medium",
                }
            )
        return validated


engine = AIEngine()
