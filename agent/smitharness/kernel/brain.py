from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Protocol

import httpx

from smitharness.config import BrainConfig
from smitharness.subagents.base import EventCallback, SubagentAdapter


class Brain(Protocol):
    """Minimal reasoning interface used by Smitharness Kernel for Plan & Reflect phases."""

    def complete_json(
        self,
        *,
        cwd: Path,
        system_prompt: str,
        user_prompt: str,
        preferred_agent: str | None = None,
        emit: EventCallback | None = None,
    ) -> dict[str, Any]: ...


def extract_json_object(text: str) -> dict[str, Any]:
    """Robustly extract the first valid JSON object from markdown/plain LLM output."""
    text = text.strip()
    if not text:
        raise ValueError("empty response from brain")
    # Try fenced ```json ... ``` blocks first
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    # Try raw text
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    # Fallback: largest brace slice
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        obj = json.loads(text[start : end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError(f"could not extract JSON object from brain output: {text[:300]}")


class CLIBrain:
    """Default zero-API-key Brain backed by an already-authenticated subagent CLI (codex, qoder-cn, antigravity, claude-code)."""

    def __init__(self, adapters: dict[str, SubagentAdapter], default_agent: str = "codex") -> None:
        self.adapters = adapters
        self.default_agent = default_agent

    def complete_json(
        self,
        *,
        cwd: Path,
        system_prompt: str,
        user_prompt: str,
        preferred_agent: str | None = None,
        emit: EventCallback | None = None,
    ) -> dict[str, Any]:
        agent_id = preferred_agent if preferred_agent in self.adapters else self.default_agent
        adapter = self.adapters[agent_id]
        prompt = (
            f"{system_prompt}\n\n"
            f"---\n"
            f"{user_prompt}\n\n"
            f"IMPORTANT: Respond ONLY with a single valid JSON object enclosed in ```json ... ``` fences. "
            f"Do not modify any files during planning or reflection."
        )
        res = adapter.run(cwd, prompt, read_only=True, timeout_sec=900, emit=emit)
        if res.exit_code != 0:
            raise RuntimeError(f"CLI brain ({agent_id}) exited {res.exit_code}: {'; '.join(res.errors)}")
        return extract_json_object(res.final_text)


class OpenAICompatibleBrain:
    """Standard OpenAI-compatible Chat Completions Brain (reserved for direct LLM API driving)."""

    def __init__(self, cfg: BrainConfig) -> None:
        self.cfg = cfg

    def complete_json(
        self,
        *,
        cwd: Path,
        system_prompt: str,
        user_prompt: str,
        preferred_agent: str | None = None,
        emit: EventCallback | None = None,
    ) -> dict[str, Any]:
        api_key = os.environ.get(self.cfg.api_key_env, "").strip()
        if not api_key:
            raise RuntimeError(f"Environment variable {self.cfg.api_key_env} is not set for OpenAICompatibleBrain")
        url = self.cfg.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.cfg.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        }
        if emit:
            emit("system", f"Calling OpenAI-compatible Brain ({self.cfg.model})")
        resp = httpx.post(
            url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=120.0,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        return extract_json_object(content)


def build_brain(cfg: BrainConfig, adapters: dict[str, SubagentAdapter]) -> Brain:
    if cfg.provider == "openai_compatible":
        return OpenAICompatibleBrain(cfg)
    return CLIBrain(adapters=adapters, default_agent=cfg.default_cli_agent)
