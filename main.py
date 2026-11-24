"""
Phase 1 mini project: customer-support chatbot backend.

Covers: messages/roles/history , SSE streaming + async ,
tool calling , retries/fallback/cost logging/caching .

Run:  uvicorn main:app --reload
"""
import asyncio
import hashlib
import json
import os
import random
import re
import time

import openai
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

load_dotenv()

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------
API_KEY = os.getenv("GROQ_API_KEY", "")
BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
MODELS = [  # first = primary, rest = fallbacks (Lesson 4)
    os.getenv("PRIMARY_MODEL", "llama-3.3-70b-versatile"),
    os.getenv("FALLBACK_MODEL", "llama-3.1-8b-instant"),
]
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

MAX_TOOL_STEPS = 3      # never allow unlimited tool loops
MAX_HISTORY = 20        # keep only the last N messages per user
MAX_ATTEMPTS = 3        # tries per model for temporary errors
CACHE_TTL = 3600        # seconds
MAX_TOKENS = 1500       # cap the reply length (cost control)

# USD per 1M tokens: {"model": (input_price, output_price)}.
# Free tiers cost 0. Fill from the provider's pricing page if you move to paid.
PRICES: dict[str, tuple[float, float]] = {}

if not API_KEY:
    raise RuntimeError("GROQ_API_KEY is missing. Copy .env.example to .env and add your key.")

# Async client, so one slow LLM call never blocks other users.
# max_retries=0: we do our own retries so we can log and control them.
client = AsyncOpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=30.0, max_retries=0)

app = FastAPI(title="Support Bot")

SYSTEM_PROMPT = """You are a friendly customer support assistant for an online shop.
- For anything about a specific order, ALWAYS use the get_order_status tool. Never guess.
- Return policy: items can be returned within 7 days of delivery, unused, with the bill.
- Shipping: 3-5 business days across India.
- Only answer shop-related questions. Keep answers short and polite."""


# --------------------------------------------------------------------------
# Fake auth: user_id comes from the request header, NOT from the model (Lesson 3)
# In a real app this would be  JWT / session.
# --------------------------------------------------------------------------
async def current_user(x_user_id: str | None = Header(default=None)) -> str:
    if not x_user_id:
        raise HTTPException(401, "Send header X-User-Id (fake auth for learning), e.g. u1")
    return x_user_id
 

# --------------------------------------------------------------------------
# Tools, The model only *asks*; this code runs them.
# --------------------------------------------------------------------------
ORDERS = {
    "A101": {"owner": "u1", "status": "shipped", "eta": "2 days"},
    "A102": {"owner": "u1", "status": "processing", "eta": "5 days"},
    "B201": {"owner": "u2", "status": "delivered", "eta": "-"},
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": (
                "Get the current status and delivery estimate of the customer's order. "
                "Use when the customer asks where their order is or about its status."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "Order ID like A101"}
                },
                "required": ["order_id"],
            },
        },
    }
]


def get_order_status(order_id: str, user_id: str) -> dict:
    order = ORDERS.get(order_id.strip().upper())
    # Same message for "missing" and "someone else's" -> no data leak
    if not order or order["owner"] != user_id:
        return {"error": "Order not found"}
    return {"order_id": order_id.upper(), "status": order["status"], "eta": order["eta"]}


def run_tool(name: str, raw_args: str, user_id: str) -> dict:
    """Treat model output as untrusted: validate before running anything."""
    try:
        args = json.loads(raw_args or "{}")
    except json.JSONDecodeError:
        return {"error": "Invalid tool arguments"}
    if name == "get_order_status":
        order_id = args.get("order_id") if isinstance(args, dict) else None
        if not isinstance(order_id, str) or not order_id.strip():
            return {"error": "order_id must be a non-empty string"}
        return get_order_status(order_id, user_id)   # user_id from auth, not from model
    return {"error": f"Unknown tool: {name}"}


# --------------------------------------------------------------------------
# Usage / cost logging 
# --------------------------------------------------------------------------
USAGE_LOG: list[dict] = []


def cost_usd(model: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = PRICES.get(model, (0.0, 0.0))
    return (tokens_in * p_in + tokens_out * p_out) / 1_000_000


def log_usage(model: str, user_id: str, feature: str, usage: dict | None, cached: bool = False):
    tin = usage["in"] if usage else 0
    tout = usage["out"] if usage else 0
    record = {
        "ts": round(time.time()),
        "user_id": user_id,
        "feature": feature,
        "model": model,
        "tokens_in": tin,
        "tokens_out": tout,
        "cost_usd": cost_usd(model, tin, tout),
        "cached": cached,
        "usage_known": usage is not None,
    }
    USAGE_LOG.append(record)
    print(json.dumps(record))
    with open("usage.jsonl", "a") as f:        # in real life: a DB table
        f.write(json.dumps(record) + "\n")


def extract_usage(chunk) -> dict | None:
    """Token usage arrives on the last stream chunk (field differs by provider)."""
    u = getattr(chunk, "usage", None)
    if u is not None:
        return {"in": u.prompt_tokens, "out": u.completion_tokens}
    extra = getattr(chunk, "model_extra", None) or {}
    gu = (extra.get("x_groq") or {}).get("usage")
    if isinstance(gu, dict):
        return {"in": gu.get("prompt_tokens", 0), "out": gu.get("completion_tokens", 0)}
    return None


# --------------------------------------------------------------------------
# Cache: Redis if available, otherwise in-memory 
# --------------------------------------------------------------------------
try:
    import redis.asyncio as redis_lib
except ImportError:  # pragma: no cover
    redis_lib = None

_redis = None            # None = not tried yet, False = unavailable
_mem_cache: dict[str, tuple[float, str]] = {}


async def get_redis():
    global _redis
    if _redis is None:
        _redis = False
        if redis_lib:
            try:
                r = redis_lib.from_url(REDIS_URL, decode_responses=True)
                await r.ping()
                _redis = r
                print("Cache: using Redis")
            except Exception:
                print("Cache: Redis not reachable, using in-memory cache")
    return _redis or None


def cache_key(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.lower()).strip(" ?!.")
    return "support:faq:" + hashlib.sha256(norm.encode()).hexdigest()


async def cache_get(key: str) -> str | None:
    r = await get_redis()
    if r:
        return await r.get(key)
    item = _mem_cache.get(key)
    if item and item[0] > time.time():
        return item[1]
    return None


async def cache_set(key: str, value: str):
    r = await get_redis()
    if r:
        await r.setex(key, CACHE_TTL, value)
    else:
        _mem_cache[key] = (time.time() + CACHE_TTL, value)


# --------------------------------------------------------------------------
# LLM call with retry + backoff + fallback model 
# --------------------------------------------------------------------------
RETRYABLE = (
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.RateLimitError,
    openai.InternalServerError,
)


async def open_stream(messages: list[dict]):
    """Open a streaming call. Retries only temporary errors, then tries the next model.
    (Errors in the middle of an already-started stream are not retried here.)"""
    last_error: Exception | None = None
    for model in MODELS:
        for attempt in range(MAX_ATTEMPTS):
            try:
                stream = await client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=TOOLS,
                    temperature=0,
                    max_tokens=MAX_TOKENS,
                    stream=True,
                )
                return model, stream
            except RETRYABLE as e:       # 400/401 etc. are NOT caught -> fail fast
                last_error = e
                if attempt < MAX_ATTEMPTS - 1:
                    wait = (2 ** attempt) + random.random()   # exponential backoff + jitter
                    print(f"[retry] {model} {type(e).__name__}, waiting {wait:.1f}s")
                    await asyncio.sleep(wait)
        print(f"[fallback] {model} failed, trying next model")
    raise last_error  # type: ignore[misc]


async def read_stream(stream):
    """Yield ('text', piece) as it arrives; finally ('done', {tool_calls, usage})."""
    calls: dict[int, dict] = {}
    usage = None
    async for chunk in stream:
        usage = extract_usage(chunk) or usage
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta.content:
            yield "text", delta.content
        for tc in delta.tool_calls or []:       # tool calls also arrive in pieces
            slot = calls.setdefault(tc.index, {"id": "", "name": "", "args": ""})
            if tc.id:
                slot["id"] = tc.id
            if tc.function:
                if tc.function.name:
                    slot["name"] = tc.function.name
                if tc.function.arguments:
                    slot["args"] += tc.function.arguments
    yield "done", {"tool_calls": [calls[i] for i in sorted(calls)], "usage": usage}


# --------------------------------------------------------------------------
# Memory: the model has none, so WE keep history per user 
# --------------------------------------------------------------------------
HISTORY: dict[str, list[dict]] = {}


async def chat_events(user_id: str, text: str, request: Request):
    """Async generator: yields text pieces of the final answer."""
    history = HISTORY.setdefault(user_id, [])

    # Cache only first messages (no personal context) -> safe to share across users
    key = cache_key(text) if not history else None
    if key:
        hit = await cache_get(key)
        if hit:
            log_usage("cache", user_id, "support_chat", None, cached=True)
            yield hit
            history.extend([{"role": "user", "content": text},
                            {"role": "assistant", "content": hit}])
            return

    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history,
                {"role": "user", "content": text}]
    final_text, used_tools, finished = "", False, False

    for _ in range(MAX_TOOL_STEPS + 1):
        model, stream = await open_stream(messages)
        step_text, tool_calls, usage = "", [], None

        async for kind, payload in read_stream(stream):
            if kind == "text":
                step_text += payload
                yield payload
                if await request.is_disconnected():   # client left -> stop paying for tokens
                    await stream.close()
                    return
            else:
                tool_calls, usage = payload["tool_calls"], payload["usage"]

        log_usage(model, user_id, "support_chat", usage)

        if not tool_calls:                      # model gave a normal answer -> done
            final_text, finished = step_text, True
            break

        used_tools = True
        messages.append({
            "role": "assistant",
            "content": step_text or None,
            "tool_calls": [
                {"id": c["id"], "type": "function",
                 "function": {"name": c["name"], "arguments": c["args"]}}
                for c in tool_calls
            ],
        })
        for c in tool_calls:                    # YOUR code runs the tools
            result = run_tool(c["name"], c["args"], user_id)
            messages.append({"role": "tool", "tool_call_id": c["id"],
                             "content": json.dumps(result)})

    if not finished:
        final_text = "Sorry, I couldn't complete that. Please try again."
        yield final_text

    # Save only the clean user/assistant turns (not raw tool messages)
    history.extend([{"role": "user", "content": text},
                    {"role": "assistant", "content": final_text}])
    del history[:-MAX_HISTORY]

    # Cache only answers that did not use user-specific data
    if key and finished and not used_tools and final_text:
        await cache_set(key, final_text)


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------
class SupportRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@app.post("/support")
async def support(req: SupportRequest, request: Request, user_id: str = Depends(current_user)):
    async def sse():
        try:
            async for piece in chat_events(user_id, req.message, request):
                # json.dumps keeps newlines inside text from breaking SSE framing
                yield f"data: {json.dumps({'text': piece})}\n\n"
        except openai.OpenAIError as e:
            print(f"[error] {type(e).__name__}: {e}")
            yield f"data: {json.dumps({'error': 'Assistant unavailable, please try again.'})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


@app.delete("/support/history")
async def reset_history(user_id: str = Depends(current_user)):
    HISTORY.pop(user_id, None)
    return {"ok": True}


@app.get("/usage")
async def usage_summary():
    """Answers: which feature / user costs the most?"""
    by_feature: dict[str, dict] = {}
    by_user: dict[str, dict] = {}
    for r in USAGE_LOG:
        for bucket, k in ((by_feature, r["feature"]), (by_user, r["user_id"])):
            b = bucket.setdefault(k, {"calls": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0})
            b["calls"] += 1
            b["tokens_in"] += r["tokens_in"]
            b["tokens_out"] += r["tokens_out"]
            b["cost_usd"] += r["cost_usd"]
    return {"by_feature": by_feature, "by_user": by_user, "total_calls": len(USAGE_LOG)}

from fastapi.staticfiles import StaticFiles

app.mount("/shop", StaticFiles(directory="frontend", html=True), name="shop")