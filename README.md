# Polymarket Endgame Sweep Trading Bot

Automated prediction-market trading bot that buys YES shares priced between **$0.95 and $0.99** (95-99% probability) and holds until market resolution at $1.00 for 2-3% profit per trade after fees.

## Strategy

**"Endgame Sweep"** targets markets where the outcome is nearly certain but hasn't resolved yet. By buying shares at $0.95-$0.99 and waiting for the $1.00 payout, you capture the remaining spread minus Polymarket's 2% fee.

| Entry Price | Gross Spread | Fee (2%) | Net Profit | ROI |
|-------------|-------------|----------|------------|-----|
| $0.95       | $0.05       | $0.02    | $0.03      | 3.2% |
| $0.96       | $0.04       | $0.02    | $0.02      | 2.1% |
| $0.97       | $0.03       | $0.02    | $0.01      | 1.0% |
| $0.98       | $0.02       | $0.02    | $0.00      | 0.0% |

The bot automatically rejects trades with < 1.5% net ROI after fees.

## Prerequisites

- Python 3.11+
- Ubuntu 22.04 (or any Linux with Python 3.11+)
- Polymarket account with API credentials
- Telegram bot (optional, for alerts)

## Quick Setup (Ubuntu)

```bash
chmod +x setup.sh
./setup.sh
```

This installs Python 3.11, creates a virtual environment, and installs dependencies.

## Manual Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your credentials
```

## Getting Polymarket API Credentials

1. Create an account at [polymarket.com](https://polymarket.com)
2. Go to **Settings** -> **API Keys**
3. Click **Create API Key**
4. Copy your **API Key**, **API Secret**, and **API Passphrase**
5. Your **Private Key** is your wallet's private key (export from MetaMask or your wallet provider)
6. Add all four values to your `.env` file

## Creating a Telegram Bot

1. Open Telegram and search for **@BotFather**
2. Send `/newbot` and follow the prompts
3. Copy the **Bot Token** provided
4. To get your **Chat ID**:
   - Send a message to your new bot
   - Visit `https://api.telegram.org/bot<TOKEN>/getUpdates`
   - Find `"chat":{"id":123456789}` in the response
5. Add both values to your `.env` file

## Configuration

All settings are in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `POLYMARKET_PRIVATE_KEY` | - | Wallet private key (required for live) |
| `POLYMARKET_API_KEY` | - | CLOB API key (required for live) |
| `POLYMARKET_API_SECRET` | - | CLOB API secret (required for live) |
| `POLYMARKET_API_PASSPHRASE` | - | CLOB API passphrase (required for live) |
| `TELEGRAM_BOT_TOKEN` | - | Telegram bot token (optional) |
| `TELEGRAM_CHAT_ID` | - | Telegram chat ID (optional) |
| `STARTING_CAPITAL` | 500 | Starting capital in USD |
| `MAX_TRADE_SIZE_PCT` | 0.20 | Max trade size as % of capital |
| `MIN_PROBABILITY` | 0.95 | Minimum share price to buy |
| `MAX_PROBABILITY` | 0.99 | Maximum share price to buy |
| `DRY_RUN` | true | Simulate trades without spending |
| `SCAN_INTERVAL_SECONDS` | 60 | Seconds between market scans |
| `DASHBOARD_PORT` | 8080 | Web dashboard port |

## Running the Bot

### Dry Run (recommended first)

```bash
source venv/bin/activate
python main.py
```

The bot starts in **DRY_RUN=true** mode by default. It will scan markets, analyze opportunities, and log simulated trades without placing real orders. Run for at least 48 hours to validate the strategy.

### Live Trading

After validating in dry-run mode:

```bash
# Edit .env and set DRY_RUN=false
# Ensure all API credentials are set
python main.py
```

### Dashboard

Open `http://localhost:8080` in your browser to see:

- Current capital vs starting capital
- Open positions
- Win/loss ratio
- Daily/weekly P&L
- Recent trades table
- Bot status (DRY-RUN / LIVE)

## Risk Management

The bot enforces hard limits that cannot be bypassed:

- **Max 20%** of capital per single trade
- **Max 3** simultaneous open positions
- **Daily kill switch**: -10% loss stops all trading
- **Weekly kill switch**: -20% loss stops all trading
- **Auto-exit**: If a position's probability drops below 90%
- **Kill switch persistence**: Uses a flag file that survives restarts

To reset the kill switch after manual review:

```bash
rm kill_switch.flag
```

## Project Structure

```
├── main.py              # Entry point and main loop
├── config.py            # Configuration from .env
├── .env.example         # Template for secrets
├── requirements.txt     # Python dependencies
├── core/
│   ├── scanner.py       # Gamma API market scanner
│   ├── analyzer.py      # Opportunity analysis and scoring
│   ├── executor.py      # CLOB API order execution
│   ├── risk_manager.py  # Risk controls and kill switch
│   └── compounder.py    # Auto-compounding trade sizing
├── notifications/
│   └── telegram.py      # Telegram alert messages
├── dashboard/
│   └── server.py        # FastAPI web dashboard
├── database/
│   └── db.py            # SQLite trade logger
└── utils/
    └── helpers.py       # Utility functions
```

## Troubleshooting

**Bot won't start in live mode**: Ensure all four Polymarket credentials are set in `.env`.

**No opportunities found**: The 95-99% price range is narrow. Markets in this range may be scarce depending on current events.

**Kill switch triggered**: Check `kill_switch.flag` for the reason. Delete it after reviewing to resume trading.

**Dashboard not loading**: Check that port 8080 is not in use. Change `DASHBOARD_PORT` in `.env`.

**Telegram alerts not working**: Verify your bot token and chat ID. Send a test message to confirm the bot can reach you.
