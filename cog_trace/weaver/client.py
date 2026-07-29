from __future__ import annotations

import json
import queue
import threading
import time
import urllib.request
from urllib.error import HTTPError
from dataclasses import dataclass, field
from typing import Any, Protocol

from cog_trace.weaver.schema import SupportCallAudit


class JsonSupportClient(Protocol):
    audits: list[SupportCallAudit]

    def call_json(
        self,
        *,
        step_id: int,
        stage: str,
        system_prompt: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]: ...


def _parse_json_content(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("support model must return a JSON object")
    return parsed


@dataclass
class OpenAIJsonSupportClient:
    base_url: str
    model: str
    api_key: str = ""
    timeout_seconds: float = 600
    max_retries: int = 2
    max_tokens: int = 2048
    stage_max_tokens: dict[str, int] = field(
        default_factory=lambda: {
            # DeepSeek V4 Flash counts reasoning tokens inside max_tokens.
            # Cognitive extraction commonly spends ~1.7K tokens reasoning;
            # 2K can therefore leave no visible JSON and trigger costly retries.
            "cognitive_extraction": 16384,
            # Parent selection reached 1,993/2,048 completion tokens in the
            # smoke run; leave room for the final JSON instead of retrying.
            "typed_parent_selection": 12288,
            # Even the compact summary occasionally exhausted a 1K ceiling.
            "cognitive_summarization": 8192,
        }
    )
    audits: list[SupportCallAudit] = field(default_factory=list)

    def call_json(
        self,
        *,
        step_id: int,
        stage: str,
        system_prompt: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        last_error: BaseException | None = None
        request_payload = {
            "model": self.model,
            # The coding Agent keeps DeepSeek thinking enabled. These support
            # calls perform bounded extraction/routing/summarization, where
            # long hidden reasoning dominated latency and caused empty JSON.
            "thinking": {"type": "disabled"},
            "temperature": 0,
            "max_tokens": self.stage_max_tokens.get(stage, self.max_tokens),
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ],
        }
        for attempt in range(1, self.max_retries + 2):
            started = time.perf_counter()
            try:
                body = self._post(request_payload)
                content = str(body["choices"][0]["message"]["content"])
                parsed = _parse_json_content(content)
                self.audits.append(
                    SupportCallAudit(
                        step_id=step_id,
                        stage=stage,
                        attempt=attempt,
                        latency_ms=round((time.perf_counter() - started) * 1000, 2),
                        succeeded=True,
                        request=payload,
                        response=parsed,
                        usage=dict(body.get("usage") or {}),
                    )
                )
                return parsed
            except BaseException as exc:
                last_error = exc
                self.audits.append(
                    SupportCallAudit(
                        step_id=step_id,
                        stage=stage,
                        attempt=attempt,
                        latency_ms=round((time.perf_counter() - started) * 1000, 2),
                        succeeded=False,
                        request=payload,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
        assert last_error is not None
        raise last_error

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}),
            },
            method="POST",
        )
        completed: queue.Queue[tuple[bool, object]] = queue.Queue(maxsize=1)

        def read_response() -> None:
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    completed.put((True, response.read()))
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:1000]
                completed.put((False, RuntimeError(f"support endpoint HTTP {exc.code}: {detail}")))
            except BaseException as exc:
                completed.put((False, exc))

        reader = threading.Thread(
            target=read_response,
            name="weaver-support-http",
            daemon=True,
        )
        reader.start()
        reader.join(self.timeout_seconds)
        if reader.is_alive():
            raise TimeoutError(f"support call exceeded absolute timeout ({self.timeout_seconds}s)")
        succeeded, value = completed.get_nowait()
        if not succeeded:
            assert isinstance(value, BaseException)
            raise value
        assert isinstance(value, bytes)
        decoded = json.loads(value.decode("utf-8"))
        if not isinstance(decoded, dict):
            raise ValueError("support endpoint returned a non-object response")
        return decoded
