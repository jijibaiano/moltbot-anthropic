# CLAUDE.md

## Project Overview

**Odile** is a WhatsApp chatbot for Phi Phi Paradise Travel, a travel agency specializing in excursions in Thailand (Phi Phi Islands, Krabi, Phuket, Bangkok). It uses Anthropic's Claude API for intelligent, human-like responses to travel inquiries via the WAHA WhatsApp API.

## Tech Stack

- **Language:** Python 3
- **Framework:** FastAPI + Uvicorn (async)
- **AI/LLM:** Anthropic Claude API
- **WhatsApp:** WAHA API integration
- **Deployment:** Railway (Nixpacks)
- **Storage:** JSON file-based (no database)

## Project Structure

```
├── main.py              # Entire application (single-file architecture)
├── requirements.txt     # Python dependencies (pinned versions)
├── Procfile             # Process definition for Railway
├── railway.json         # Railway deployment config
├── .env.example         # Environment variable template
├── README.md            # Project documentation
└── .gitignore           # Git exclusion rules
```

All application logic lives in `main.py`, organized into these sections:
1. **Configuration** — Environment variable loading
2. **Soul & Knowledge** — Agent personality (SOUL) and trip catalog (KNOWLEDGE_BASE)
3. **Memory System** — Per-client JSON conversation persistence in `/tmp/odile_data/conversations/`
4. **WAHA Integration** — WhatsApp API interactions (send messages, typing indicators, read receipts)
5. **Anthropic Claude** — LLM API calls with conversation context
6. **Human-like Behavior** — Realistic typing delays and timing simulation
7. **Webhook Endpoint** — POST `/webhook` for incoming WhatsApp messages
8. **Status Endpoints** — GET `/` and GET `/health`
9. **Startup** — App initialization

## Development Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run locally
uvicorn main:app --host 0.0.0.0 --port 8000

# Or via Procfile
web: uvicorn main:app --host 0.0.0.0 --port $PORT
```

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | Yes | — | Claude API key |
| `ANTHROPIC_MODEL` | No | `claude-sonnet-4-20250514` | Claude model to use |
| `WAHA_URL` | Yes | — | WAHA WhatsApp API endpoint |
| `WAHA_API_KEY` | Yes | — | WAHA authentication key |
| `WAHA_SESSION` | No | `default` | WAHA session name |
| `PORT` | No | `8000` | Server port |

Copy `.env.example` to `.env` and fill in the values before running locally.

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/` | Status page with app info |
| `GET` | `/health` | Health check |
| `POST` | `/webhook` | WAHA webhook receiver for incoming messages |

## Code Conventions

- **Async-first:** All I/O operations use `async/await`
- **HTTP client:** `httpx.AsyncClient` for all external API calls
- **Error handling:** Try/except blocks around all external calls with logging
- **Section markers:** Code sections delimited with `# ============== ... ==============` comments
- **Conversation history:** Capped at 20 messages per client
- **Data format:** JSON files keyed by phone number

## Testing & Linting

No testing framework or linting tools are currently configured. When adding them:
- Use `pytest` with `pytest-asyncio` for async test support
- Consider `ruff` or `black` for formatting
- Consider `mypy` for type checking

## Deployment

Deployed on Railway with Nixpacks builder. Configuration in `railway.json`:
- Single replica
- Auto-restart on failure (max 10 retries)
- No sleep mode (always running)

## Important Notes

- This is a single-file application — all changes go in `main.py`
- The bot simulates human-like behavior with realistic typing delays
- Conversation data is stored in `/tmp/` and is ephemeral (lost on container restart)
- The bot supports French and English, auto-detecting client language
- Never commit `.env` files or API keys
