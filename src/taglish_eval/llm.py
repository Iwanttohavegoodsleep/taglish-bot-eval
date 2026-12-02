import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import httpx


class ChatClient(Protocol):
    model: str

    def chat(self, messages: list[dict[str, str]]) -> str: ...


@dataclass
class OpenAIClient:
    base_url: str
    api_key: str
    model: str

    def chat(self, messages: list[dict[str, str]]) -> str:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        with httpx.Client(timeout=httpx.Timeout(45, connect=5)) as client:
            for attempt in range(2):
                response = client.post(
                    f"{self.base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json={"model": self.model, "messages": messages},
                )
                if attempt or (
                    response.status_code != 429 and response.status_code < 500
                ):
                    break
                retry_after = response.headers.get("Retry-After", "")
                time.sleep(
                    min(int(retry_after), 5) if retry_after.isdecimal() else 0.75
                )
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Provider returned no text")
            return answer


@dataclass
class FakeChatClient:
    reply: str | Callable[[list[dict[str, str]]], str]
    model: str = "fake"

    def chat(self, messages: list[dict[str, str]]) -> str:
        return self.reply(messages) if callable(self.reply) else self.reply


def configured_client(prefix: str, fallback: str | None = None) -> OpenAIClient | None:
    def setting(key: str) -> str:
        return os.getenv(f"{prefix}_{key}") or (
            os.getenv(f"{fallback}_{key}", "") if fallback else ""
        )

    base_url, model = setting("BASE_URL"), setting("MODEL")
    return (
        OpenAIClient(base_url, setting("API_KEY"), model)
        if base_url and model
        else None
    )


def port() -> int:
    return int(os.getenv("PORT", "8000"))


def run_clients() -> tuple[ChatClient, ChatClient | None]:
    target = OpenAIClient(
        os.getenv("TARGET_BASE_URL") or f"http://127.0.0.1:{port()}/v1",
        os.getenv("TARGET_API_KEY", ""),
        os.getenv("TARGET_MODEL") or "demo-bot",
    )
    return target, configured_client("JUDGE")
