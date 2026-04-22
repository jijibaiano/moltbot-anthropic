# Cloudbeds Clone

A lightweight hotel Property Management System (PMS) inspired by Cloudbeds — dashboard, reservation calendar, bookings, guests, room inventory, and a public booking engine.

Built with **FastAPI + SQLite + Jinja2 + vanilla JS**.

## Features

- **Dashboard** — Occupancy %, ADR, RevPAR, MTD revenue, today's arrivals/departures, bookings by source
- **Calendar** — Drag-free reservation grid (rooms × dates) with multi-week views
- **Reservations** — Create, filter, search, check-in / check-out, cancel
- **Guests** — Searchable guest profiles with stay history
- **Rooms** — Inventory, base rates, housekeeping status (clean / dirty / inspected / out of order)
- **Public booking engine** at `/book` — Search by dates + guests, see prices, book in-flow
- **Channel tagging** — Direct / Booking.com / Expedia / Airbnb / Phone
- **Conflict detection** — Prevents double-booking the same room

## Run locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Then open:
- Admin: <http://localhost:8000/>
- Booking engine: <http://localhost:8000/book>

The SQLite DB (`cloudbeds.db`) auto-creates and seeds demo rooms, guests, and reservations on first boot.

## Environment variables

| Variable | Description | Default |
|----------|-------------|---------|
| `PORT` | HTTP port | 8000 |
| `DB_PATH` | SQLite file path | `./cloudbeds.db` |

## API endpoints

### Dashboard & calendar
- `GET /api/dashboard` — KPIs, arrivals, departures, bookings by source
- `GET /api/calendar?start=YYYY-MM-DD&days=14` — Grid data
- `GET /api/availability?check_in=…&check_out=…&guests=2` — Available rooms with pricing

### Rooms
- `GET /api/rooms`
- `POST /api/rooms`
- `PUT /api/rooms/{id}`
- `PATCH /api/rooms/{id}/status`
- `DELETE /api/rooms/{id}`

### Guests
- `GET /api/guests?q=search`
- `GET /api/guests/{id}` — Includes stay history
- `POST /api/guests`
- `PUT /api/guests/{id}`
- `DELETE /api/guests/{id}`

### Reservations
- `GET /api/reservations?status=…&q=search`
- `GET /api/reservations/{id}`
- `POST /api/reservations` — Auto-creates guest if not linked
- `PATCH /api/reservations/{id}/status` — `confirmed` / `checked_in` / `checked_out` / `cancelled` / `no_show`
- `DELETE /api/reservations/{id}`

## Deploy to Railway

1. Push this repo to GitHub
2. Connect to Railway — `railway.json` and `Procfile` are ready
3. Deploy. For persistent data, mount a volume and set `DB_PATH=/data/cloudbeds.db`.

## Project layout

```
main.py              # FastAPI app: schema, seed data, routes, API
templates/
  app.html           # Admin SPA shell
  book.html          # Public booking engine
static/
  app.css            # Admin styles
  app.js             # Admin SPA (vanilla JS)
```
