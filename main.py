"""
SCB Banking Dashboard
Siam Commercial Bank - Account Management App
"""

import os
import hashlib
import secrets
from datetime import datetime
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

app = FastAPI(title="SCB Banking Dashboard", version="1.0")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Templates
templates = Jinja2Templates(directory="templates")

# ============== SESSION STORE ==============
# Simple in-memory session store (use Redis/DB in production)
sessions: dict[str, dict] = {}

# ============== DEMO ACCOUNT DATA ==============

DEMO_USER = {
    "identifier": "920202134",
    "password_hash": hashlib.sha256("jr02029282".encode()).hexdigest(),
    "account": {
        "holder": "Jean-Roger Jalin Marie Larbi",
        "bank": "Siam Commercial Bank",
        "bank_th": "\u0e18\u0e19\u0e32\u0e04\u0e32\u0e23\u0e44\u0e17\u0e22\u0e1e\u0e32\u0e13\u0e34\u0e0a\u0e22\u0e4c",
        "balance": 850000,
        "balance_text_en": "Eight Hundred Fifty Thousand Baht",
        "balance_text_th": "\u0e41\u0e1b\u0e14\u0e41\u0e2a\u0e19\u0e2b\u0e49\u0e32\u0e2b\u0e21\u0e37\u0e48\u0e19\u0e1a\u0e32\u0e17\u0e16\u0e49\u0e27\u0e19",
        "account_type": "Savings",
        "account_type_th": "\u0e1a\u0e31\u0e0d\u0e0a\u0e35\u0e2d\u0e2d\u0e21\u0e17\u0e23\u0e31\u0e1e\u0e22\u0e4c",
        "currency": "THB",
        "currency_th": "\u0e1a\u0e32\u0e17\u0e44\u0e17\u0e22",
        "status": "Active",
        "status_th": "\u0e43\u0e0a\u0e49\u0e07\u0e32\u0e19\u0e44\u0e14\u0e49",
        "account_number": "***-*-*2134",
    },
    "transactions": [
        {
            "id": "TXN001",
            "type": "credit",
            "description": "Salary Deposit",
            "description_th": "\u0e40\u0e07\u0e34\u0e19\u0e40\u0e14\u0e37\u0e2d\u0e19",
            "amount": 125000,
            "date": "2026-04-10",
            "icon": "briefcase",
        },
        {
            "id": "TXN002",
            "type": "debit",
            "description": "Central Department Store",
            "description_th": "\u0e40\u0e0b\u0e47\u0e19\u0e17\u0e23\u0e31\u0e25",
            "amount": -8500,
            "date": "2026-04-09",
            "icon": "shopping-bag",
        },
        {
            "id": "TXN003",
            "type": "debit",
            "description": "Grab Food",
            "description_th": "\u0e41\u0e01\u0e23\u0e1a\u0e1f\u0e39\u0e49\u0e14",
            "amount": -385,
            "date": "2026-04-09",
            "icon": "utensils",
        },
        {
            "id": "TXN004",
            "type": "credit",
            "description": "Transfer from K-Bank",
            "description_th": "\u0e42\u0e2d\u0e19\u0e08\u0e32\u0e01\u0e01\u0e2a\u0e34\u0e01\u0e23\u0e44\u0e17\u0e22",
            "amount": 50000,
            "date": "2026-04-08",
            "icon": "exchange-alt",
        },
        {
            "id": "TXN005",
            "type": "debit",
            "description": "Electricity Bill - MEA",
            "description_th": "\u0e04\u0e48\u0e32\u0e44\u0e1f\u0e1f\u0e49\u0e32 - \u0e01\u0e1f\u0e19.",
            "amount": -3250,
            "date": "2026-04-07",
            "icon": "bolt",
        },
        {
            "id": "TXN006",
            "type": "debit",
            "description": "7-Eleven",
            "description_th": "\u0e40\u0e0b\u0e40\u0e27\u0e48\u0e19",
            "amount": -245,
            "date": "2026-04-07",
            "icon": "store",
        },
        {
            "id": "TXN007",
            "type": "debit",
            "description": "BTS Skytrain Top-up",
            "description_th": "\u0e40\u0e15\u0e34\u0e21\u0e40\u0e07\u0e34\u0e19\u0e1a\u0e35\u0e17\u0e35\u0e40\u0e2d\u0e2a",
            "amount": -1000,
            "date": "2026-04-06",
            "icon": "train",
        },
        {
            "id": "TXN008",
            "type": "credit",
            "description": "Interest Payment",
            "description_th": "\u0e14\u0e2d\u0e01\u0e40\u0e1a\u0e35\u0e49\u0e22",
            "amount": 1875,
            "date": "2026-04-05",
            "icon": "percentage",
        },
    ],
}

# ============== HELPERS ==============


def format_currency(amount: int) -> str:
    """Format number as Thai Baht currency"""
    return f"\u0e3f{amount:,.0f}"


def get_session(request: Request) -> dict | None:
    """Get session data from cookie"""
    session_id = request.cookies.get("session_id")
    if session_id and session_id in sessions:
        return sessions[session_id]
    return None


# ============== ROUTES ==============


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    """Redirect to login or dashboard"""
    session = get_session(request)
    if session:
        return RedirectResponse(url="/dashboard", status_code=302)
    return RedirectResponse(url="/login", status_code=302)


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Show login page"""
    session = get_session(request)
    if session:
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(request=request, name="login.html", context={"error": None})


@app.post("/login", response_class=HTMLResponse)
async def login_submit(request: Request, identifier: str = Form(...), password: str = Form(...)):
    """Handle login form submission"""
    password_hash = hashlib.sha256(password.encode()).hexdigest()

    if identifier == DEMO_USER["identifier"] and password_hash == DEMO_USER["password_hash"]:
        session_id = secrets.token_hex(32)
        sessions[session_id] = {
            "user_id": identifier,
            "login_time": datetime.now().isoformat(),
        }
        response = RedirectResponse(url="/dashboard", status_code=302)
        response.set_cookie(key="session_id", value=session_id, httponly=True, max_age=3600)
        return response

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": "Invalid credentials. Please try again."},
    )


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard - the account summary card"""
    session = get_session(request)
    if not session:
        return RedirectResponse(url="/login", status_code=302)

    account = DEMO_USER["account"]
    transactions = DEMO_USER["transactions"]
    current_date = datetime.now().strftime("%d %B %Y")

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "account": account,
            "transactions": transactions,
            "current_date": current_date,
            "format_currency": format_currency,
        },
    )


@app.get("/transactions", response_class=HTMLResponse)
async def transactions_page(request: Request):
    """Full transactions page"""
    session = get_session(request)
    if not session:
        return RedirectResponse(url="/login", status_code=302)

    account = DEMO_USER["account"]
    transactions = DEMO_USER["transactions"]

    return templates.TemplateResponse(
        request=request,
        name="transactions.html",
        context={
            "account": account,
            "transactions": transactions,
            "format_currency": format_currency,
        },
    )


@app.get("/logout")
async def logout(request: Request):
    """Log out and clear session"""
    session_id = request.cookies.get("session_id")
    if session_id and session_id in sessions:
        del sessions[session_id]
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("session_id")
    return response


@app.get("/health")
async def health():
    """Health check"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


# ============== STARTUP ==============

if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
