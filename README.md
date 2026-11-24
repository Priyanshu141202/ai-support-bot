# AI Support Bot

A customer-support chatbot backend built with **FastAPI** and an **LLM API**, plus a demo shopping site with a floating support widget. Replies stream in word by word, the bot can look up real order data through **tool calling**, and the backend handles the things production LLM apps need: retries, a fallback model, usage and cost logging, and caching.

> Demo shop: **http://localhost:8001/shop/** (after you start the server, see [Quick start](#quick-start))

<!-- Add a screenshot of the shop with the chat open: docs/screenshot.png -->
<!-- ![Demo](docs/screenshot.png) -->

## Features

- **Streaming replies** over Server-Sent Events (SSE), using an async backend so one slow call never blocks other users
- **Tool calling**: the model asks for `get_order_status`, the backend runs it and sends the result back
- **Per-user memory**: the model has no memory, so the server keeps each user's last 20 messages
- **Reliability**: timeouts, retries with exponential backoff and jitter (temporary errors only), and automatic fallback to a second model
- **Cost tracking**: every call logs user, feature, model, tokens and cost; `/usage` shows totals
- **Caching**: repeated FAQ answers come from Redis (or an in-memory cache if Redis is not running), with zero LLM cost
- **Security habits**: the user ID comes from the login, never from the model; tool arguments are validated; one user cannot see another user's order
- **Embeddable widget**: one `<script>` tag adds the chat window to any website

## How it works

```
Browser (shop + chat widget)
        |  POST /support  (header X-User-Id)
        v
FastAPI backend ──> cache hit? ──yes──> stream cached answer
        |no
        v
LLM API (primary model, fallback on failure)
        |  model may ask for a tool
        v
get_order_status(order_id, user_id)  <── runs in YOUR code, checks the order belongs to the user
        |  result goes back to the model
        v
Final answer streamed to the browser, usage logged
```

## Quick start

**Requirements:** Python 3.10+ and a free [Groq](https://console.groq.com/keys) API key. Redis is optional.

```bash
# 1. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate          # Mac / Linux
venv\Scripts\activate             # Windows

# 2. Install packages
pip install -r requirements.txt

# 3. Add your key
cp .env.example .env              # Windows: Rename-Item .env.example .env
#   then open .env and paste your key

# 4. Start the server
python -m uvicorn main:app --reload --port 8001
```

Then open:

| What | Address |
|---|---|
| **Demo shop with support chat** | http://localhost:8001/shop/ |
| API docs (test endpoints in the browser) | http://localhost:8001/docs |
| Usage and cost summary | http://localhost:8001/usage |

The shop is served by the same FastAPI server, so there is nothing separate to start for the frontend.

## Using the demo

1. Open the shop and click the round support button in the bottom-right corner.
2. Try a suggestion chip, or ask `What is your return policy?`
3. Ask `Where is my order A101?` (the bot calls the order tool).
4. Use **Signed in as** in the header to switch between the fake users `u1` and `u2`.

Sample data: `u1` owns orders `A101` and `A102`; `u2` owns `B201`. Ask `u1` about `B201` and you get "not found", because users cannot see each other's orders.

## Configuration

Set these in `.env`:

| Variable | Required | Meaning |
|---|---|---|
| `GROQ_API_KEY` | yes | Your API key. Never commit it. |
| `PRIMARY_MODEL` | no | Main model, for example `openai/gpt-oss-120b` |
| `FALLBACK_MODEL` | no | Used if the primary fails, for example `openai/gpt-oss-20b` |
| `LLM_BASE_URL` | no | Any OpenAI-compatible API (default: Groq) |
| `REDIS_URL` | no | Default `redis://localhost:6379/0` |

Model names change over time. List the ones your key can use:

```bash
python -c "import os; from dotenv import load_dotenv; from openai import OpenAI; load_dotenv(); c=OpenAI(base_url='https://api.groq.com/openai/v1', api_key=os.getenv('GROQ_API_KEY')); print([m.id for m in c.models.list().data])"
```

Tunable constants at the top of `main.py`: `MAX_TOKENS` (raise it for reasoning models, whose hidden thinking uses the same budget), `MAX_HISTORY`, `MAX_TOOL_STEPS`, `MAX_ATTEMPTS`, `CACHE_TTL`.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/support` | Body `{"message": "..."}`, header `X-User-Id`. Streams SSE events: `data: {"text": "..."}` ending with `data: [DONE]`. |
| `DELETE` | `/support/history` | Clears the caller's chat history. |
| `GET` | `/usage` | Calls, tokens and cost grouped by feature and by user. |

Test from the terminal (on Windows PowerShell use `curl.exe`, and escape the quotes inside the JSON):

```bash
curl -N -X POST http://localhost:8001/support \
  -H "X-User-Id: u1" -H "Content-Type: application/json" \
  -d '{"message":"Where is my order A101?"}'
```

## Embed the widget in any site

```html
<script src="widget.js" data-api="" data-user="u1"></script>
```

- `data-api`: backend address (`""` means the same origin; otherwise something like `http://localhost:8001`, which also needs CORS enabled on the backend)
- `data-user`: the logged-in user's ID. Call `SupportWidget.setUser("u2")` when the user changes, and `SupportWidget.open("question")` to open the chat with a message.
- Colors follow the host page through CSS variables: `--sw-accent`, `--sw-head`, `--sw-me`, `--sw-onacc`.

## Project structure

```
.
├── main.py            # FastAPI app: chat, tools, retries, logging, cache
├── requirements.txt
├── .env.example       # copy to .env and add your key
├── README.md
└── frontend/
    ├── index.html     # demo shop
    └── widget.js      # embeddable support chat widget
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `uvicorn.exe ... blocked` (Windows policy) | Use `python -m uvicorn main:app ...` |
| `/docs` or `/shop/` shows "Not Found" | Another program may be using the port. Try `--port 8002`. For `/shop/`, check that `main.py` ends with the `app.mount("/shop", ...)` line and that you start the server from the project folder. |
| `AuthenticationError 401` | Wrong or missing key in `.env`. Restart the server after editing `.env`. |
| `NotFoundError 404` about a model | The model name is retired or unavailable. Check the list above and update `.env`. |
| Short or empty answers | Raise `MAX_TOKENS`, especially with reasoning models. |
| `Redis not reachable` | Normal. The in-memory cache is used. |
| Tool call errors (400) | Free models are sometimes unreliable at tool calling. Retry, or switch the primary model. |

## Limitations and next steps

- Orders, users and login are fake demo data. A real app would use a database and real authentication (JWT or sessions).
- Chat history and the in-memory cache reset when the server restarts.
- Ideas: store usage in Postgres, add per-user rate limits, add RAG over a help-center, add an evaluation set for answer quality.

---

Built by Priyanshu Swarup as a hands-on project for learning LLM backend engineering.
