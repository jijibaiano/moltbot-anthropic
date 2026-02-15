# 🌴 Odile - Phi Phi Paradise Travel Agent

Duplicate of OpenClaw Odile for Railway deployment with Anthropic Claude.

## Features

- **Anthropic Claude** - Fast & intelligent (Sonnet 3.5 by default)
- **Human-like behavior** - Read receipts, typing indicators, realistic delays
- **Persistent memory** - Remembers conversations per client
- **Bilingual** - French & English
- **Complete trip catalog** - All Phi Phi Paradise excursions

## Environment Variables

| Variable | Description | Required |
|----------|-------------|----------|
| `ANTHROPIC_API_KEY` | Anthropic API key | ✅ |
| `ANTHROPIC_MODEL` | Model to use (default: claude-sonnet-4-20250514) | ❌ |
| `WAHA_URL` | WAHA WhatsApp API URL | ✅ |
| `WAHA_API_KEY` | WAHA API key | ✅ |
| `WAHA_SESSION` | WAHA session name (default: default) | ❌ |

## Deploy to Railway

1. Fork this repo or push to your GitHub
2. Connect to Railway
3. Add environment variables
4. Deploy!

## Webhook

Configure WAHA to send webhooks to:
```
https://your-app.up.railway.app/webhook
```

## API Endpoints

- `GET /` - Status & info
- `GET /health` - Health check
- `POST /webhook` - WAHA webhook receiver

## Human-like Timing

| Action | Delay |
|--------|-------|
| Read message | 1.5-5s (based on length) |
| Mark as seen | After read delay |
| React (20% chance) | 0.5-1.5s after seen |
| Start thinking | 2-4s |
| Typing | 30-50 chars/sec |
| Pre-send | 0.5-1.5s |

## License

Private - Phi Phi Paradise Travel
