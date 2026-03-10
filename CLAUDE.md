# CLAUDE.md — AI Assistant Guide for moltbot-anthropic

## Project Overview

**Odile** is a WhatsApp AI travel agent chatbot powered by Anthropic Claude, built for **Phi Phi Paradise Travel**. It handles customer inquiries in French and English, simulates human-like typing/reading behavior, and maintains persistent per-client conversation memory.

- **Version**: 1.0 (Anthropic Claude Edition)
- **Deployment target**: Railway.app
- **Architecture**: Single-file FastAPI app (`main.py`)

---

## Repository Structure

```
moltbot-anthropic/
├── main.py              # Entire application (451 lines)
├── requirements.txt     # Python dependencies
├── Procfile             # Deployment command for Railway
├── railway.json         # Railway.app configuration
├── .env.example         # Required environment variables template
├── .gitignore           # Standard Python ignores
└── README.md            # User-facing deployment guide
```

There is **no test suite**, no `src/` directory, and no build step — the application runs directly with `uvicorn`.

---

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt

# Copy and fill in environment variables
cp .env.example .env
# Edit .env with real values

# Start the server
uvicorn main:app --host 0.0.0.0 --port 8000

# Or directly (uses PORT env var if set)
python main.py
```

---

## Environment Variables

Defined in `.env.example`. All are required unless noted:

| Variable | Required | Default | Description |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | — | Anthropic API key |
| `ANTHROPIC_MODEL` | No | `claude-sonnet-4-20250514` | Claude model to use |
| `WAHA_URL` | Yes | — | Base URL for WAHA WhatsApp API |
| `WAHA_API_KEY` | Yes | — | WAHA authentication key |
| `WAHA_SESSION` | No | `default` | WAHA session name |

---

## Application Architecture (`main.py`)

The file is organized into clearly labeled sections with `# ===` dividers:

### 1. Configuration (lines ~20–30)
Loads env vars and sets `DATA_DIR = "/tmp/odile_data"` for conversation storage.

### 2. Soul & Knowledge (lines ~32–124)
- **`SOUL`**: System prompt defining Odile's personality — warm, bilingual (French/English), professional travel assistant for Phi Phi Paradise Travel.
- **`KNOWLEDGE_BASE`**: Full tour catalog with pricing in Thai Baht (฿800–฿13,800), covering excursions from Koh Phi Phi, Krabi/Ao Nang, Phuket, and Bangkok.

### 3. Memory System (lines ~126–173)
File-based JSON persistence in `/tmp/odile_data/conversations/`. One file per client keyed by phone number.

Client data structure:
```json
{
  "phone": "+66...",
  "name": "string",
  "first_contact": "ISO timestamp",
  "last_contact": "ISO timestamp",
  "language": "fr | en",
  "interests": ["diving", "sunset tours"],
  "travel_dates": "string",
  "location": "string",
  "group_size": 4,
  "messages": [
    {"role": "user | assistant", "content": "...", "timestamp": "..."}
  ]
}
```

- Last **20 messages** are kept per client.
- Functions: `load_client_data()`, `save_client_data()`

### 4. WAHA Integration (lines ~175–246)
Async HTTP calls to the WAHA WhatsApp API using `httpx.AsyncClient`:

| Function | WAHA Endpoint | Purpose |
|---|---|---|
| `send_seen()` | `POST /api/sendSeen` | Blue tick read receipt |
| `start_typing()` | `POST /api/startTyping` | Show typing indicator |
| `stop_typing()` | `POST /api/stopTyping` | Hide typing indicator |
| `send_reaction()` | `PUT /api/reaction` | Emoji reaction on message |
| `send_message()` | `POST /api/sendText` | Send text message |

All functions use `async/await`. Timeouts: 10s (typing) to 30s (messages).

### 5. Anthropic Claude Integration (lines ~248–307)
`get_claude_response(client_data, user_message)` builds the request to Claude:
- Injects SOUL + KNOWLEDGE_BASE + client context into the system prompt
- Sends last **10 messages** as conversation history
- Max tokens: **1024**
- Falls back to a French error message on API failure

### 6. Human-like Behavior (lines ~309–362)
`human_like_response()` orchestrates realistic timing to mimic a human agent:

| Step | Action | Timing |
|---|---|---|
| 1 | Reading delay | 1.5–5s based on message length |
| 2 | Mark as seen | Immediate |
| 3 | Random reaction (20% chance) | +0.5–1.5s delay |
| 4 | Thinking delay | 2–4s random |
| 5 | Start typing | Immediate |
| 6 | Generate Claude response | API call |
| 7 | Simulated typing duration | ~30–50 chars/sec |
| 8 | Stop typing | Immediate |
| 9 | Pre-send pause | 0.5–1.5s |
| 10 | Send message (split if >500 chars) | Immediate |
| 11 | Save conversation | Immediate |

### 7. Webhook & Status Endpoints (lines ~366–451)

| Method | Path | Description |
|---|---|---|
| `POST` | `/webhook` | Receives WAHA events; processes in background task |
| `GET` | `/` | Status page with model, version, features |
| `GET` | `/health` | Health check with timestamp |

Webhook filters: only processes `message` events where `fromMe=false` and message type is text.

---

## Key Integrations

### Anthropic Claude API
- Endpoint: `https://api.anthropic.com/v1/messages`
- Auth: `x-api-key` header
- API version: `2023-06-01`
- Model: configurable via `ANTHROPIC_MODEL`

### WAHA (WhatsApp HTTP API)
- Base URL: configured via `WAHA_URL`
- Auth: `X-Api-Key` header
- Manages WhatsApp sessions, typing indicators, and message delivery

---

## Code Conventions

- **Constants**: `UPPER_SNAKE_CASE` (e.g., `WAHA_URL`, `DATA_DIR`, `SOUL`)
- **Functions**: `snake_case` (e.g., `send_seen`, `get_claude_response`)
- **External API payloads**: `camelCase` to match WAHA API schema (e.g., `chatId`, `fromMe`)
- **Section headers**: `# ============== SECTION NAME ==============`
- **Async-first**: All I/O uses `async/await` with `httpx.AsyncClient`
- **Error handling**: `try/except` with print logging; graceful degradation (non-critical failures like reactions are silently ignored)

---

## Deployment

Deployed to **Railway.app** using NIXPACKS (auto-detected Python environment):

1. Push to git remote
2. Railway detects `requirements.txt` and builds with NIXPACKS
3. Starts server via Procfile: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Restart policy: `ON_FAILURE`, max 10 retries, no auto-sleep

Configure WAHA to send webhooks to: `https://<your-railway-url>/webhook`

---

## Important Notes for AI Assistants

1. **Single-file architecture**: All logic lives in `main.py`. Do not split it unless explicitly asked.
2. **No tests exist**: There is no test suite. Be careful with changes to core logic — especially timing values, the system prompt, and API request formats.
3. **Billing-sensitive**: The bot makes Anthropic API calls per message. Avoid changes that increase token usage unnecessarily.
4. **Production bot**: This is a live customer-facing WhatsApp agent. Changes to `SOUL`, `KNOWLEDGE_BASE`, or pricing data directly affect customer interactions.
5. **File storage is ephemeral**: `/tmp/odile_data/` is reset on Railway restarts. Conversation history is lost on deploy/restart — this is by design.
6. **No authentication on webhook**: The `/webhook` endpoint has no signature verification. If adding security, implement WAHA's HMAC header verification.
7. **Language detection is implicit**: Odile infers language from conversation context; there is no explicit language-detection library.
8. **Extending tours**: Add new tours to the `KNOWLEDGE_BASE` string constant. Pricing is in Thai Baht (฿).
