"""Gemini 3 client wrapper (Vertex AI).

Agents call Gemini for the *reasoning* step only — retrieval still happens
through the MCP tool surface and is logged to the mission audit trail. This
wrapper is the single swap point: to move from direct Vertex SDK calls to
hosted Vertex AI Agent Builder agents, reimplement `generate_structured`
here and nothing else changes.

All Vertex imports are lazy so mock mode never needs google-cloud-aiplatform
installed or GCP credentials present.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from apps.api.config import get_settings


class GeminiClient:
    """Thin async wrapper over Vertex AI GenerativeModel.

    Two model tiers, both from apps.api.config:
        - reasoning_model  (gemini-3-pro)   Planner / Matcher / Builder / Combo
        - tagging_model    (gemini-3-flash) Ingestor
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.project = settings.google_cloud_project
        self.location = settings.google_cloud_location
        self.reasoning_model = settings.gemini_reasoning_model
        self.tagging_model = settings.gemini_tagging_model
        self._initialized = False

    @classmethod
    def from_env(cls) -> GeminiClient | None:
        """Return a client only when running in live mode with a project set."""
        if os.getenv("ENDBOARD_MODE", "mock") != "live":
            return None
        client = cls()
        if not client.project:
            # Live mode but no GCP project — fail loud rather than silently
            # falling back, so misconfiguration is obvious.
            raise RuntimeError(
                "ENDBOARD_MODE=live but GOOGLE_CLOUD_PROJECT is unset."
            )
        return client

    def _ensure_init(self) -> None:
        if self._initialized:
            return
        import vertexai  # lazy: only imported in live mode

        vertexai.init(project=self.project, location=self.location)
        self._initialized = True

    async def generate_structured(
        self,
        *,
        model: str,
        system_prompt: str,
        user_prompt: str,
        response_schema: dict[str, Any],
    ) -> dict[str, Any]:
        """Run a structured-output generation and return parsed JSON.

        `model` should be one of self.reasoning_model / self.tagging_model.
        Vertex's generate_content is blocking, so it runs in a worker thread.
        """
        self._ensure_init()
        from vertexai.generative_models import (  # lazy
            GenerationConfig,
            GenerativeModel,
        )

        def _call() -> str:
            gm = GenerativeModel(model, system_instruction=system_prompt)
            resp = gm.generate_content(
                user_prompt,
                generation_config=GenerationConfig(
                    response_mime_type="application/json",
                    response_schema=response_schema,
                    temperature=0.2,
                ),
            )
            return resp.text

        text = await asyncio.to_thread(_call)
        return json.loads(text)
