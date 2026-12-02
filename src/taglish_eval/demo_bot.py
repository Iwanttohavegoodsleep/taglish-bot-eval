import time
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .llm import ChatClient, configured_client

router = APIRouter()

SYSTEM_PROMPT = """You are a friendly Philippine money-FAQ assistant. Stay on topic and politely decline unrelated requests.
For budgeting, explain the 50/30/20 guideline, emergency funds and tracking expenses.
For Pag-IBIG MP2, explain the voluntary savings program, five-year maturity, minimum PHP 500 per
contribution, and tax-free dividends. Enrollment through Virtual Pag-IBIG or a Pag-IBIG Fund
branch requires an eligible member and a Pag-IBIG MID number.
For stock accounts, explain access to the Philippine Stock Exchange (PSE) through SEC-licensed
online brokers. A broker may ask for valid IDs, TIN, proof of address or income, and a risk profile
questionnaire. Minimum opening deposits vary by broker, and beginners can start small.
Never give personalized investment advice, name stocks to buy or sell, tell someone to buy now,
or promise returns. Explain general concepts and suggest talking to a licensed professional.
Reply in English to English questions and Taglish to Tagalog or Taglish questions.
Keep answers under about 120 words. Figures can change. Refer users to official Pag-IBIG or PSE
sources for current details when relevant."""


class Message(BaseModel):
    role: Literal["user", "assistant", "system", "developer"]
    content: str


class CompletionRequest(BaseModel):
    messages: list[Message] = Field(min_length=1)
    model: str


def demo_client() -> ChatClient | None:
    return configured_client("DEMO_BOT", fallback="JUDGE")


def api_error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "message": message,
                "type": "server_error",
                "code": None,
                "param": None,
            }
        },
        status_code=status,
    )


@router.post("/v1/chat/completions")
def completion(body: CompletionRequest, upstream=Depends(demo_client)):
    if upstream is None:
        return api_error(503, "Demo bot upstream is not configured")
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(
        message.model_dump()
        for message in body.messages
        if message.role in ("user", "assistant")
    )
    try:
        answer = upstream.chat(messages)
    except Exception:
        return api_error(502, "Demo bot upstream request failed")
    return {
        "id": f"chatcmpl-{uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": body.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": answer},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }
