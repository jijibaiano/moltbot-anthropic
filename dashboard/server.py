"""
FastAPI web dashboard for the Polymarket Endgame Sweep Trading Bot.
Serves an HTML dashboard and JSON API endpoints.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from config import STARTING_CAPITAL, DRY_RUN, DASHBOARD_PORT
from database.db import (
    get_open_trades,
    get_recent_trades,
    get_trade_stats,
    get_capital_history,
    get_daily_pnl,
    get_weekly_pnl,
)

app = FastAPI(title="Polymarket Endgame Sweep Bot", version="1.0")

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Polymarket Endgame Sweep Bot</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
         background: #0d1117; color: #c9d1d9; padding: 20px; }
  .container { max-width: 1200px; margin: 0 auto; }
  h1 { color: #58a6ff; margin-bottom: 20px; }
  .badge { display: inline-block; padding: 4px 12px; border-radius: 12px;
           font-size: 12px; font-weight: 600; margin-left: 10px; }
  .badge-green { background: #238636; color: #fff; }
  .badge-yellow { background: #9e6a03; color: #fff; }
  .badge-red { background: #da3633; color: #fff; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
          gap: 16px; margin-bottom: 24px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 20px; }
  .card h3 { color: #8b949e; font-size: 12px; text-transform: uppercase;
             letter-spacing: 1px; margin-bottom: 8px; }
  .card .value { font-size: 28px; font-weight: 700; }
  .positive { color: #3fb950; }
  .negative { color: #f85149; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  th, td { padding: 10px 12px; text-align: left; border-bottom: 1px solid #21262d; }
  th { color: #8b949e; font-size: 12px; text-transform: uppercase; }
  td { font-size: 14px; }
  .status-open { color: #58a6ff; }
  .status-won { color: #3fb950; }
  .status-lost { color: #f85149; }
  .refresh-note { color: #484f58; font-size: 12px; margin-top: 20px; text-align: center; }
</style>
</head>
<body>
<div class="container">
  <h1>Polymarket Endgame Sweep Bot
    <span class="badge" id="status-badge">Loading...</span>
  </h1>

  <div class="grid">
    <div class="card">
      <h3>Current Capital</h3>
      <div class="value" id="capital">-</div>
    </div>
    <div class="card">
      <h3>Starting Capital</h3>
      <div class="value" id="starting">-</div>
    </div>
    <div class="card">
      <h3>Total P&L</h3>
      <div class="value" id="total-pnl">-</div>
    </div>
    <div class="card">
      <h3>Win Rate</h3>
      <div class="value" id="win-rate">-</div>
    </div>
    <div class="card">
      <h3>Daily P&L</h3>
      <div class="value" id="daily-pnl">-</div>
    </div>
    <div class="card">
      <h3>Weekly P&L</h3>
      <div class="value" id="weekly-pnl">-</div>
    </div>
    <div class="card">
      <h3>Open Positions</h3>
      <div class="value" id="open-positions">-</div>
    </div>
    <div class="card">
      <h3>Record (W/L)</h3>
      <div class="value" id="record">-</div>
    </div>
  </div>

  <div class="card" style="margin-bottom:24px">
    <h3>Open Positions</h3>
    <table>
      <thead><tr><th>Market</th><th>Entry Price</th><th>Shares</th><th>Cost</th><th>Opened</th></tr></thead>
      <tbody id="positions-body"><tr><td colspan="5">Loading...</td></tr></tbody>
    </table>
  </div>

  <div class="card">
    <h3>Recent Trades</h3>
    <table>
      <thead><tr><th>Market</th><th>Status</th><th>Entry</th><th>Cost</th><th>Profit</th><th>Date</th></tr></thead>
      <tbody id="trades-body"><tr><td colspan="6">Loading...</td></tr></tbody>
    </table>
  </div>

  <p class="refresh-note">Auto-refreshes every 30 seconds</p>
</div>

<script>
function fmt(n) { return '$' + Number(n).toFixed(2); }
function pnlClass(n) { return n >= 0 ? 'positive' : 'negative'; }

async function refresh() {
  try {
    const s = await (await fetch('/api/status')).json();
    document.getElementById('capital').textContent = fmt(s.current_capital);
    document.getElementById('capital').className = 'value ' + pnlClass(s.current_capital - s.starting_capital);
    document.getElementById('starting').textContent = fmt(s.starting_capital);
    document.getElementById('total-pnl').textContent = (s.total_profit >= 0 ? '+' : '') + fmt(s.total_profit);
    document.getElementById('total-pnl').className = 'value ' + pnlClass(s.total_profit);
    document.getElementById('win-rate').textContent = s.win_rate.toFixed(1) + '%';
    document.getElementById('daily-pnl').textContent = (s.daily_pnl >= 0 ? '+' : '') + fmt(s.daily_pnl);
    document.getElementById('daily-pnl').className = 'value ' + pnlClass(s.daily_pnl);
    document.getElementById('weekly-pnl').textContent = (s.weekly_pnl >= 0 ? '+' : '') + fmt(s.weekly_pnl);
    document.getElementById('weekly-pnl').className = 'value ' + pnlClass(s.weekly_pnl);
    document.getElementById('open-positions').textContent = s.open_positions;
    document.getElementById('record').textContent = s.wins + 'W / ' + s.losses + 'L';

    const badge = document.getElementById('status-badge');
    badge.textContent = s.mode;
    badge.className = 'badge ' + (s.mode === 'DRY-RUN' ? 'badge-yellow' : s.mode === 'LIVE' ? 'badge-green' : 'badge-red');

    // Open positions
    const pos = await (await fetch('/api/positions')).json();
    const pb = document.getElementById('positions-body');
    if (pos.length === 0) {
      pb.innerHTML = '<tr><td colspan="5" style="color:#484f58">No open positions</td></tr>';
    } else {
      pb.innerHTML = pos.map(p =>
        '<tr><td>' + p.market_name.substring(0,60) + '</td><td>' + Number(p.entry_price).toFixed(4) +
        '</td><td>' + Number(p.shares).toFixed(1) + '</td><td>' + fmt(p.cost) +
        '</td><td>' + (p.opened_at || '-').substring(0,16) + '</td></tr>'
      ).join('');
    }

    // Recent trades
    const trades = await (await fetch('/api/trades')).json();
    const tb = document.getElementById('trades-body');
    if (trades.length === 0) {
      tb.innerHTML = '<tr><td colspan="6" style="color:#484f58">No trades yet</td></tr>';
    } else {
      tb.innerHTML = trades.map(t =>
        '<tr><td>' + t.market_name.substring(0,50) + '</td>' +
        '<td class="status-' + t.status + '">' + t.status.toUpperCase() + '</td>' +
        '<td>' + Number(t.entry_price).toFixed(4) + '</td>' +
        '<td>' + fmt(t.cost) + '</td>' +
        '<td class="' + pnlClass(t.profit) + '">' + (t.profit >= 0 ? '+' : '') + fmt(t.profit) + '</td>' +
        '<td>' + (t.closed_at || t.opened_at || '-').substring(0,16) + '</td></tr>'
      ).join('');
    }
  } catch(e) { console.error('Refresh failed:', e); }
}

refresh();
setInterval(refresh, 30000);
</script>
</body>
</html>"""


# Store reference to bot capital (set by main.py on startup)
_bot_state: dict = {"current_capital": STARTING_CAPITAL}


def set_bot_state(state: dict) -> None:
    """Update the shared bot state reference used by the dashboard."""
    global _bot_state
    _bot_state = state


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return DASHBOARD_HTML


@app.get("/api/status")
async def api_status():
    stats = get_trade_stats()
    return {
        "starting_capital": STARTING_CAPITAL,
        "current_capital": _bot_state.get("current_capital", STARTING_CAPITAL),
        "total_profit": stats["total_profit"],
        "wins": stats["wins"],
        "losses": stats["losses"],
        "win_rate": stats["win_rate"],
        "open_positions": stats["open"],
        "daily_pnl": get_daily_pnl(),
        "weekly_pnl": get_weekly_pnl(),
        "mode": "DRY-RUN" if DRY_RUN else "LIVE",
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/api/trades")
async def api_trades():
    return get_recent_trades(limit=10)


@app.get("/api/positions")
async def api_positions():
    return get_open_trades()


@app.get("/api/pnl")
async def api_pnl():
    return {
        "daily": get_daily_pnl(),
        "weekly": get_weekly_pnl(),
        "history": get_capital_history(days=30),
    }


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}
