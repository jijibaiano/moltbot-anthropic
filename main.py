"""
Cloudbeds Clone — Hotel Property Management System
FastAPI + SQLite + Jinja2
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

BASE_DIR = Path(__file__).parent
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "cloudbeds.db"))

app = FastAPI(title="Cloudbeds Clone", version="1.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


# ============== DATABASE ==============

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    room_type TEXT NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 2,
    base_rate REAL NOT NULL DEFAULT 100,
    status TEXT NOT NULL DEFAULT 'clean',
    description TEXT
);

CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT,
    phone TEXT,
    country TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    guest_id INTEGER NOT NULL REFERENCES guests(id) ON DELETE CASCADE,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    check_in TEXT NOT NULL,
    check_out TEXT NOT NULL,
    adults INTEGER NOT NULL DEFAULT 2,
    children INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'confirmed',
    source TEXT NOT NULL DEFAULT 'direct',
    total_amount REAL NOT NULL DEFAULT 0,
    paid_amount REAL NOT NULL DEFAULT 0,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_res_dates ON reservations(check_in, check_out);
CREATE INDEX IF NOT EXISTS idx_res_room ON reservations(room_id);
"""

SEED_ROOMS = [
    ("101", "Standard Queen", 2, 120, "clean", "Cozy queen room with garden view"),
    ("102", "Standard Queen", 2, 120, "clean", "Cozy queen room with garden view"),
    ("103", "Standard King", 2, 140, "dirty", "King bed, city view"),
    ("201", "Deluxe Double", 3, 180, "clean", "Spacious double with balcony"),
    ("202", "Deluxe Double", 3, 180, "clean", "Spacious double with balcony"),
    ("203", "Deluxe King", 3, 200, "clean", "King bed with ocean glimpse"),
    ("301", "Junior Suite", 4, 280, "clean", "Suite with separate living area"),
    ("302", "Junior Suite", 4, 280, "inspected", "Suite with separate living area"),
    ("401", "Presidential Suite", 6, 520, "clean", "Top-floor suite, panoramic view"),
    ("402", "Family Room", 5, 240, "clean", "Two queen beds, perfect for families"),
]

SEED_GUESTS = [
    ("Sarah", "Johnson", "sarah.j@example.com", "+14155552671", "USA", "VIP — prefers high floor"),
    ("Marc", "Dubois", "marc.dubois@example.fr", "+33612345678", "France", "Gluten-free breakfast"),
    ("Yuki", "Tanaka", "yuki.t@example.jp", "+819012345678", "Japan", ""),
    ("Emma", "Schmidt", "emma.s@example.de", "+491701234567", "Germany", "Repeat guest"),
    ("Carlos", "Ramirez", "c.ramirez@example.mx", "+525512345678", "Mexico", ""),
    ("Priya", "Patel", "priya.p@example.in", "+919876543210", "India", "Late check-in expected"),
]


def init_db():
    with db() as conn:
        conn.executescript(SCHEMA)
        existing = conn.execute("SELECT COUNT(*) AS c FROM rooms").fetchone()["c"]
        if existing == 0:
            conn.executemany(
                "INSERT INTO rooms (number, room_type, capacity, base_rate, status, description) VALUES (?, ?, ?, ?, ?, ?)",
                SEED_ROOMS,
            )
            conn.executemany(
                "INSERT INTO guests (first_name, last_name, email, phone, country, notes) VALUES (?, ?, ?, ?, ?, ?)",
                SEED_GUESTS,
            )
            today = date.today()
            seed_res = [
                # code, guest_id, room_id, ci_offset, co_offset, adults, children, status, source
                ("RES-1001", 1, 1, -1, 2, 2, 0, "checked_in", "booking.com"),
                ("RES-1002", 2, 4, 0, 4, 2, 1, "checked_in", "direct"),
                ("RES-1003", 3, 7, 1, 3, 2, 0, "confirmed", "expedia"),
                ("RES-1004", 4, 2, 2, 5, 1, 0, "confirmed", "direct"),
                ("RES-1005", 5, 9, 3, 7, 2, 2, "confirmed", "airbnb"),
                ("RES-1006", 6, 10, -3, -1, 2, 2, "checked_out", "booking.com"),
                ("RES-1007", 1, 5, 5, 8, 2, 0, "confirmed", "direct"),
                ("RES-1008", 2, 6, -2, 0, 2, 0, "checked_out", "direct"),
            ]
            for code, gid, rid, ci_off, co_off, ad, ch, st, src in seed_res:
                ci = today + timedelta(days=ci_off)
                co = today + timedelta(days=co_off)
                rate = dict(zip(["id", "number", "room_type", "capacity", "base_rate", "status", "description"], SEED_ROOMS[rid - 1]))
                nights = (co - ci).days
                total = nights * SEED_ROOMS[rid - 1][3]
                paid = total if st == "checked_out" else (total * 0.3 if st == "confirmed" else total)
                conn.execute(
                    """INSERT INTO reservations
                       (code, guest_id, room_id, check_in, check_out, adults, children, status, source, total_amount, paid_amount)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (code, gid, rid, ci.isoformat(), co.isoformat(), ad, ch, st, src, total, paid),
                )


# ============== MODELS ==============

class RoomIn(BaseModel):
    number: str
    room_type: str
    capacity: int = 2
    base_rate: float = 100
    status: str = "clean"
    description: Optional[str] = None


class GuestIn(BaseModel):
    first_name: str
    last_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    country: Optional[str] = None
    notes: Optional[str] = None


class ReservationIn(BaseModel):
    guest_id: Optional[int] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    country: Optional[str] = None
    room_id: int
    check_in: str
    check_out: str
    adults: int = 2
    children: int = 0
    source: str = "direct"
    notes: Optional[str] = None


class StatusUpdate(BaseModel):
    status: str


# ============== HELPERS ==============

def next_reservation_code(conn) -> str:
    row = conn.execute("SELECT COUNT(*) AS c FROM reservations").fetchone()
    return f"RES-{1001 + row['c']}"


def overlapping_reservations(conn, room_id: int, check_in: str, check_out: str, exclude_id: Optional[int] = None):
    sql = """
        SELECT * FROM reservations
        WHERE room_id = ?
          AND status IN ('confirmed', 'checked_in')
          AND NOT (check_out <= ? OR check_in >= ?)
    """
    params = [room_id, check_in, check_out]
    if exclude_id:
        sql += " AND id != ?"
        params.append(exclude_id)
    return conn.execute(sql, params).fetchall()


def compute_total(conn, room_id: int, check_in: str, check_out: str) -> float:
    room = conn.execute("SELECT base_rate FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if not room:
        return 0
    nights = (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days
    return max(nights, 0) * room["base_rate"]


def row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


# ============== VIEWS ==============

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse("app.html", {"request": request, "page": "dashboard"})


@app.get("/book", response_class=HTMLResponse)
async def booking_engine(request: Request):
    return templates.TemplateResponse("book.html", {"request": request})


@app.get("/health")
async def health():
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


# ============== API: DASHBOARD ==============

@app.get("/api/dashboard")
async def api_dashboard():
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    month_start = date.today().replace(day=1).isoformat()

    with db() as conn:
        total_rooms = conn.execute("SELECT COUNT(*) AS c FROM rooms").fetchone()["c"]
        occupied = conn.execute(
            """SELECT COUNT(*) AS c FROM reservations
               WHERE status = 'checked_in'
                 AND check_in <= ? AND check_out > ?""",
            (today, today),
        ).fetchone()["c"]

        arrivals = conn.execute(
            """SELECT r.*, g.first_name, g.last_name, rm.number AS room_number, rm.room_type
               FROM reservations r
               JOIN guests g ON g.id = r.guest_id
               JOIN rooms rm ON rm.id = r.room_id
               WHERE r.check_in = ? AND r.status IN ('confirmed', 'checked_in')
               ORDER BY rm.number""",
            (today,),
        ).fetchall()

        departures = conn.execute(
            """SELECT r.*, g.first_name, g.last_name, rm.number AS room_number, rm.room_type
               FROM reservations r
               JOIN guests g ON g.id = r.guest_id
               JOIN rooms rm ON rm.id = r.room_id
               WHERE r.check_out = ? AND r.status IN ('checked_in', 'checked_out')
               ORDER BY rm.number""",
            (today,),
        ).fetchall()

        mtd = conn.execute(
            """SELECT COALESCE(SUM(total_amount), 0) AS revenue,
                      COUNT(*) AS bookings
               FROM reservations
               WHERE check_in >= ? AND status != 'cancelled'""",
            (month_start,),
        ).fetchone()

        room_nights_mtd = conn.execute(
            """SELECT COALESCE(SUM(julianday(check_out) - julianday(check_in)), 0) AS nights
               FROM reservations
               WHERE check_in >= ? AND status != 'cancelled'""",
            (month_start,),
        ).fetchone()["nights"]

        occupancy = round((occupied / total_rooms) * 100, 1) if total_rooms else 0
        adr = round(mtd["revenue"] / room_nights_mtd, 2) if room_nights_mtd else 0
        days_in_month = (date.today() - date.today().replace(day=1)).days + 1
        revpar = round((mtd["revenue"] / days_in_month) / total_rooms, 2) if total_rooms else 0

        by_source = conn.execute(
            """SELECT source, COUNT(*) AS count, COALESCE(SUM(total_amount), 0) AS revenue
               FROM reservations
               WHERE check_in >= ? AND status != 'cancelled'
               GROUP BY source""",
            (month_start,),
        ).fetchall()

    return {
        "kpi": {
            "occupancy": occupancy,
            "occupied": occupied,
            "total_rooms": total_rooms,
            "adr": adr,
            "revpar": revpar,
            "mtd_revenue": round(mtd["revenue"], 2),
            "mtd_bookings": mtd["bookings"],
        },
        "arrivals": [row_to_dict(r) for r in arrivals],
        "departures": [row_to_dict(r) for r in departures],
        "by_source": [row_to_dict(r) for r in by_source],
    }


# ============== API: ROOMS ==============

@app.get("/api/rooms")
async def api_rooms():
    with db() as conn:
        rooms = conn.execute("SELECT * FROM rooms ORDER BY number").fetchall()
    return [row_to_dict(r) for r in rooms]


@app.post("/api/rooms")
async def api_room_create(room: RoomIn):
    with db() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO rooms (number, room_type, capacity, base_rate, status, description) VALUES (?, ?, ?, ?, ?, ?)",
                (room.number, room.room_type, room.capacity, room.base_rate, room.status, room.description),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(400, "Room number already exists")
        new_id = cur.lastrowid
        created = conn.execute("SELECT * FROM rooms WHERE id = ?", (new_id,)).fetchone()
    return row_to_dict(created)


@app.put("/api/rooms/{room_id}")
async def api_room_update(room_id: int, room: RoomIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Room not found")
        conn.execute(
            """UPDATE rooms SET number=?, room_type=?, capacity=?, base_rate=?, status=?, description=?
               WHERE id=?""",
            (room.number, room.room_type, room.capacity, room.base_rate, room.status, room.description, room_id),
        )
        updated = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    return row_to_dict(updated)


@app.patch("/api/rooms/{room_id}/status")
async def api_room_status(room_id: int, update: StatusUpdate):
    with db() as conn:
        conn.execute("UPDATE rooms SET status=? WHERE id=?", (update.status, room_id))
        updated = conn.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
        if not updated:
            raise HTTPException(404, "Room not found")
    return row_to_dict(updated)


@app.delete("/api/rooms/{room_id}")
async def api_room_delete(room_id: int):
    with db() as conn:
        has_res = conn.execute(
            "SELECT COUNT(*) AS c FROM reservations WHERE room_id = ?", (room_id,)
        ).fetchone()["c"]
        if has_res:
            raise HTTPException(400, "Cannot delete a room with reservations")
        conn.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
    return {"deleted": room_id}


# ============== API: GUESTS ==============

@app.get("/api/guests")
async def api_guests(q: Optional[str] = None):
    with db() as conn:
        if q:
            like = f"%{q}%"
            guests = conn.execute(
                """SELECT * FROM guests
                   WHERE first_name LIKE ? OR last_name LIKE ? OR email LIKE ? OR phone LIKE ?
                   ORDER BY last_name, first_name""",
                (like, like, like, like),
            ).fetchall()
        else:
            guests = conn.execute("SELECT * FROM guests ORDER BY last_name, first_name").fetchall()
    return [row_to_dict(g) for g in guests]


@app.get("/api/guests/{guest_id}")
async def api_guest(guest_id: int):
    with db() as conn:
        guest = conn.execute("SELECT * FROM guests WHERE id = ?", (guest_id,)).fetchone()
        if not guest:
            raise HTTPException(404, "Guest not found")
        history = conn.execute(
            """SELECT r.*, rm.number AS room_number, rm.room_type
               FROM reservations r JOIN rooms rm ON rm.id = r.room_id
               WHERE r.guest_id = ?
               ORDER BY r.check_in DESC""",
            (guest_id,),
        ).fetchall()
    return {"guest": row_to_dict(guest), "history": [row_to_dict(h) for h in history]}


@app.post("/api/guests")
async def api_guest_create(guest: GuestIn):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO guests (first_name, last_name, email, phone, country, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (guest.first_name, guest.last_name, guest.email, guest.phone, guest.country, guest.notes),
        )
        created = conn.execute("SELECT * FROM guests WHERE id = ?", (cur.lastrowid,)).fetchone()
    return row_to_dict(created)


@app.put("/api/guests/{guest_id}")
async def api_guest_update(guest_id: int, guest: GuestIn):
    with db() as conn:
        exists = conn.execute("SELECT id FROM guests WHERE id = ?", (guest_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Guest not found")
        conn.execute(
            """UPDATE guests SET first_name=?, last_name=?, email=?, phone=?, country=?, notes=?
               WHERE id=?""",
            (guest.first_name, guest.last_name, guest.email, guest.phone, guest.country, guest.notes, guest_id),
        )
        updated = conn.execute("SELECT * FROM guests WHERE id = ?", (guest_id,)).fetchone()
    return row_to_dict(updated)


@app.delete("/api/guests/{guest_id}")
async def api_guest_delete(guest_id: int):
    with db() as conn:
        conn.execute("DELETE FROM guests WHERE id = ?", (guest_id,))
    return {"deleted": guest_id}


# ============== API: RESERVATIONS ==============

@app.get("/api/reservations")
async def api_reservations(status: Optional[str] = None, q: Optional[str] = None):
    sql = """SELECT r.*, g.first_name, g.last_name, g.email, g.phone, g.country,
                    rm.number AS room_number, rm.room_type
             FROM reservations r
             JOIN guests g ON g.id = r.guest_id
             JOIN rooms rm ON rm.id = r.room_id"""
    where, params = [], []
    if status and status != "all":
        where.append("r.status = ?")
        params.append(status)
    if q:
        like = f"%{q}%"
        where.append("(g.first_name LIKE ? OR g.last_name LIKE ? OR r.code LIKE ?)")
        params += [like, like, like]
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.check_in DESC LIMIT 500"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [row_to_dict(r) for r in rows]


@app.get("/api/reservations/{res_id}")
async def api_reservation(res_id: int):
    with db() as conn:
        row = conn.execute(
            """SELECT r.*, g.first_name, g.last_name, g.email, g.phone, g.country, g.notes AS guest_notes,
                      rm.number AS room_number, rm.room_type, rm.base_rate
               FROM reservations r
               JOIN guests g ON g.id = r.guest_id
               JOIN rooms rm ON rm.id = r.room_id
               WHERE r.id = ?""",
            (res_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Reservation not found")
    return row_to_dict(row)


@app.post("/api/reservations")
async def api_reservation_create(r: ReservationIn):
    try:
        ci = date.fromisoformat(r.check_in)
        co = date.fromisoformat(r.check_out)
    except ValueError:
        raise HTTPException(400, "Invalid date format, use YYYY-MM-DD")
    if co <= ci:
        raise HTTPException(400, "check_out must be after check_in")

    with db() as conn:
        room = conn.execute("SELECT * FROM rooms WHERE id = ?", (r.room_id,)).fetchone()
        if not room:
            raise HTTPException(404, "Room not found")

        conflicts = overlapping_reservations(conn, r.room_id, r.check_in, r.check_out)
        if conflicts:
            raise HTTPException(409, f"Room {room['number']} is not available for those dates")

        guest_id = r.guest_id
        if not guest_id:
            if not (r.first_name and r.last_name):
                raise HTTPException(400, "Guest identity required")
            cur = conn.execute(
                "INSERT INTO guests (first_name, last_name, email, phone, country) VALUES (?, ?, ?, ?, ?)",
                (r.first_name, r.last_name, r.email, r.phone, r.country),
            )
            guest_id = cur.lastrowid

        total = compute_total(conn, r.room_id, r.check_in, r.check_out)
        code = next_reservation_code(conn)
        cur = conn.execute(
            """INSERT INTO reservations
               (code, guest_id, room_id, check_in, check_out, adults, children, status, source, total_amount, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?)""",
            (code, guest_id, r.room_id, r.check_in, r.check_out, r.adults, r.children, r.source, total, r.notes),
        )
        created = conn.execute(
            """SELECT r.*, g.first_name, g.last_name, rm.number AS room_number, rm.room_type
               FROM reservations r
               JOIN guests g ON g.id = r.guest_id
               JOIN rooms rm ON rm.id = r.room_id
               WHERE r.id = ?""",
            (cur.lastrowid,),
        ).fetchone()
    return row_to_dict(created)


@app.patch("/api/reservations/{res_id}/status")
async def api_reservation_status(res_id: int, update: StatusUpdate):
    valid = {"confirmed", "checked_in", "checked_out", "cancelled", "no_show"}
    if update.status not in valid:
        raise HTTPException(400, f"Invalid status; must be one of {sorted(valid)}")
    with db() as conn:
        res = conn.execute("SELECT * FROM reservations WHERE id = ?", (res_id,)).fetchone()
        if not res:
            raise HTTPException(404, "Reservation not found")
        conn.execute("UPDATE reservations SET status=? WHERE id=?", (update.status, res_id))
        if update.status == "checked_out":
            conn.execute("UPDATE rooms SET status='dirty' WHERE id=?", (res["room_id"],))
        updated = conn.execute("SELECT * FROM reservations WHERE id = ?", (res_id,)).fetchone()
    return row_to_dict(updated)


@app.delete("/api/reservations/{res_id}")
async def api_reservation_delete(res_id: int):
    with db() as conn:
        conn.execute("DELETE FROM reservations WHERE id = ?", (res_id,))
    return {"deleted": res_id}


# ============== API: CALENDAR ==============

@app.get("/api/calendar")
async def api_calendar(start: Optional[str] = None, days: int = 14):
    start_date = date.fromisoformat(start) if start else date.today()
    end_date = start_date + timedelta(days=days)

    with db() as conn:
        rooms = conn.execute("SELECT * FROM rooms ORDER BY number").fetchall()
        reservations = conn.execute(
            """SELECT r.*, g.first_name, g.last_name
               FROM reservations r
               JOIN guests g ON g.id = r.guest_id
               WHERE r.status IN ('confirmed', 'checked_in')
                 AND NOT (r.check_out <= ? OR r.check_in >= ?)""",
            (start_date.isoformat(), end_date.isoformat()),
        ).fetchall()

    return {
        "start": start_date.isoformat(),
        "days": [(start_date + timedelta(days=i)).isoformat() for i in range(days)],
        "rooms": [row_to_dict(r) for r in rooms],
        "reservations": [row_to_dict(r) for r in reservations],
    }


@app.get("/api/availability")
async def api_availability(check_in: str, check_out: str, guests: int = 1):
    with db() as conn:
        rooms = conn.execute("SELECT * FROM rooms WHERE capacity >= ? ORDER BY base_rate", (guests,)).fetchall()
        available = []
        for room in rooms:
            conflicts = overlapping_reservations(conn, room["id"], check_in, check_out)
            if not conflicts:
                d = row_to_dict(room)
                try:
                    nights = (date.fromisoformat(check_out) - date.fromisoformat(check_in)).days
                    d["nights"] = nights
                    d["total"] = round(nights * room["base_rate"], 2)
                except ValueError:
                    pass
                available.append(d)
    return available


# ============== STARTUP ==============

@app.on_event("startup")
async def startup():
    init_db()
    print(f"Cloudbeds Clone started — DB: {DB_PATH}")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
