// Cloudbeds Clone — admin SPA
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  tab: 'dashboard',
  rooms: [],
  guests: [],
  reservations: [],
  calendarStart: new Date().toISOString().slice(0, 10),
  calendarDays: 14,
  resFilter: 'all',
  resQuery: '',
  guestQuery: '',
};

const api = {
  get: (path) => fetch(path).then((r) => r.json()),
  send: async (path, method, body) => {
    const res = await fetch(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Request failed');
    return data;
  },
};

function money(v) {
  return '$' + Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

function fmtShort(iso) {
  const d = new Date(iso + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
}

function badge(kind, label) {
  return `<span class="badge badge-${kind}">${label || kind.replace('_', ' ')}</span>`;
}

function toast(msg, kind = 'info') {
  const el = document.createElement('div');
  el.className = 'toast' + (kind === 'error' ? ' error' : '');
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3000);
}

function openModal(title, bodyHtml, footerHtml) {
  const root = $('#modal-root');
  root.innerHTML = `
    <div class="modal-backdrop" data-close="1">
      <div class="modal">
        <div class="modal-header">
          <div class="modal-title">${title}</div>
          <button class="text-slate-400 hover:text-slate-700 text-xl leading-none" data-close="1">×</button>
        </div>
        <div class="modal-body">${bodyHtml}</div>
        ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ''}
      </div>
    </div>`;
  root.addEventListener('click', (e) => {
    if (e.target.dataset.close) closeModal();
  });
}

function closeModal() {
  $('#modal-root').innerHTML = '';
}

// ============== NAVIGATION ==============

function setTab(tab) {
  state.tab = tab;
  $$('#nav .nav-link').forEach((el) => el.classList.toggle('active', el.dataset.tab === tab));
  const titles = {
    dashboard: 'Dashboard',
    calendar: 'Calendar',
    reservations: 'Reservations',
    guests: 'Guests',
    rooms: 'Rooms',
  };
  $('#page-title').textContent = titles[tab] || tab;
  render();
}

function render() {
  const content = $('#page-content');
  content.innerHTML = '<div class="text-slate-400 text-sm">Loading…</div>';
  switch (state.tab) {
    case 'dashboard': return renderDashboard(content);
    case 'calendar': return renderCalendar(content);
    case 'reservations': return renderReservations(content);
    case 'guests': return renderGuests(content);
    case 'rooms': return renderRooms(content);
  }
}

// ============== DASHBOARD ==============

async function renderDashboard(root) {
  const data = await api.get('/api/dashboard');
  const { kpi, arrivals, departures, by_source } = data;

  root.innerHTML = `
    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
      <div class="kpi-card">
        <div class="kpi-label">Occupancy</div>
        <div class="kpi-value">${kpi.occupancy}%</div>
        <div class="kpi-sub">${kpi.occupied}/${kpi.total_rooms} rooms in-house</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">ADR (MTD)</div>
        <div class="kpi-value">${money(kpi.adr)}</div>
        <div class="kpi-sub">Average daily rate</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">RevPAR (MTD)</div>
        <div class="kpi-value">${money(kpi.revpar)}</div>
        <div class="kpi-sub">Revenue per available room</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Revenue (MTD)</div>
        <div class="kpi-value">${money(kpi.mtd_revenue)}</div>
        <div class="kpi-sub">${kpi.mtd_bookings} bookings</div>
      </div>
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">Today's arrivals</div>
          <span class="text-xs text-slate-500">${arrivals.length} guests</span>
        </div>
        ${arrivals.length === 0 ? '<div class="empty">No arrivals scheduled today</div>' : `
          <table class="data">
            <thead><tr><th>Guest</th><th>Room</th><th>Status</th><th></th></tr></thead>
            <tbody>
              ${arrivals.map(a => `
                <tr>
                  <td><div class="font-medium">${a.first_name} ${a.last_name}</div>
                      <div class="text-xs text-slate-500">${a.code}</div></td>
                  <td>${a.room_number} · <span class="text-slate-500">${a.room_type}</span></td>
                  <td>${badge(a.status)}</td>
                  <td class="text-right">
                    ${a.status === 'confirmed'
                      ? `<button class="btn btn-primary btn-xs" onclick="changeStatus(${a.id}, 'checked_in')">Check in</button>`
                      : ''}
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>`}
      </div>

      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">Today's departures</div>
          <span class="text-xs text-slate-500">${departures.length} guests</span>
        </div>
        ${departures.length === 0 ? '<div class="empty">No departures scheduled today</div>' : `
          <table class="data">
            <thead><tr><th>Guest</th><th>Room</th><th>Status</th><th></th></tr></thead>
            <tbody>
              ${departures.map(d => `
                <tr>
                  <td><div class="font-medium">${d.first_name} ${d.last_name}</div>
                      <div class="text-xs text-slate-500">${d.code}</div></td>
                  <td>${d.room_number} · <span class="text-slate-500">${d.room_type}</span></td>
                  <td>${badge(d.status)}</td>
                  <td class="text-right">
                    ${d.status === 'checked_in'
                      ? `<button class="btn btn-primary btn-xs" onclick="changeStatus(${d.id}, 'checked_out')">Check out</button>`
                      : ''}
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>`}
      </div>
    </div>

    <div class="panel">
      <div class="panel-header"><div class="panel-title">Bookings by source (MTD)</div></div>
      ${by_source.length === 0 ? '<div class="empty">No bookings this month</div>' : `
        <table class="data">
          <thead><tr><th>Source</th><th>Bookings</th><th>Revenue</th><th style="width:40%">Share</th></tr></thead>
          <tbody>
            ${(() => {
              const totalRev = by_source.reduce((s, r) => s + r.revenue, 0) || 1;
              return by_source
                .sort((a, b) => b.revenue - a.revenue)
                .map(s => {
                  const pct = Math.round((s.revenue / totalRev) * 100);
                  return `<tr>
                    <td class="capitalize font-medium">${s.source.replace('.', ' · ')}</td>
                    <td>${s.count}</td>
                    <td>${money(s.revenue)}</td>
                    <td>
                      <div class="w-full bg-slate-100 rounded-full h-2">
                        <div class="bg-brand-500 h-2 rounded-full" style="width:${pct}%"></div>
                      </div>
                      <div class="text-xs text-slate-500 mt-1">${pct}%</div>
                    </td>
                  </tr>`;
                }).join('');
            })()}
          </tbody>
        </table>`}
    </div>
  `;
}

// ============== CALENDAR ==============

async function renderCalendar(root) {
  const params = new URLSearchParams({ start: state.calendarStart, days: state.calendarDays });
  const data = await api.get('/api/calendar?' + params);
  const { days, rooms, reservations } = data;
  const todayIso = new Date().toISOString().slice(0, 10);

  const byRoom = new Map();
  reservations.forEach(r => {
    if (!byRoom.has(r.room_id)) byRoom.set(r.room_id, []);
    byRoom.get(r.room_id).push(r);
  });

  const startCol = '160px';
  const dayCol = 'minmax(80px, 1fr)';
  const gridTemplate = `${startCol} repeat(${days.length}, ${dayCol})`;

  root.innerHTML = `
    <div class="flex items-center justify-between mb-4 gap-3 flex-wrap">
      <div class="flex gap-2 items-center">
        <button class="btn btn-secondary" id="cal-prev">‹ Prev</button>
        <button class="btn btn-secondary" id="cal-today">Today</button>
        <button class="btn btn-secondary" id="cal-next">Next ›</button>
        <input type="date" id="cal-start" value="${state.calendarStart}" class="border border-slate-300 rounded-lg px-2 py-1 text-sm" />
        <select id="cal-days" class="border border-slate-300 rounded-lg px-2 py-1 text-sm">
          <option value="7" ${state.calendarDays==7?'selected':''}>7 days</option>
          <option value="14" ${state.calendarDays==14?'selected':''}>14 days</option>
          <option value="30" ${state.calendarDays==30?'selected':''}>30 days</option>
        </select>
      </div>
      <div class="text-sm text-slate-500">${fmtDate(days[0])} → ${fmtDate(days[days.length-1])}</div>
    </div>
    <div class="panel">
      <div class="calendar-grid" style="grid-template-columns:${gridTemplate}">
        <div class="cal-header cal-room" style="border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0">Room</div>
        ${days.map(d => {
          const wd = new Date(d+'T00:00:00').getDay();
          const weekend = (wd === 0 || wd === 6) ? 'weekend' : '';
          const today = d === todayIso ? 'cal-today' : '';
          return `<div class="cal-header ${weekend} ${today}">
            <div>${new Date(d+'T00:00:00').toLocaleDateString('en-US',{weekday:'short'})}</div>
            <div class="text-slate-900 text-sm font-semibold">${new Date(d+'T00:00:00').getDate()}</div>
          </div>`;
        }).join('')}
        ${rooms.map(room => {
          const resForRoom = byRoom.get(room.id) || [];
          const cells = days.map(d => {
            const today = d === todayIso ? 'cal-today' : '';
            return `<div class="cal-cell ${today}" data-day="${d}" data-room="${room.id}"></div>`;
          }).join('');
          // Reservation bars
          const bars = resForRoom.map(r => {
            const ciIdx = days.indexOf(r.check_in);
            const coIdx = days.indexOf(r.check_out);
            const startIdx = ciIdx >= 0 ? ciIdx : 0;
            const endIdx = coIdx >= 0 ? coIdx : days.length;
            const span = Math.max(endIdx - startIdx, 1);
            const truncLeft = ciIdx < 0;
            const truncRight = coIdx < 0 && r.check_out > days[days.length-1];
            return `<div class="cal-res ${r.status}" onclick="openReservation(${r.id})"
              style="grid-column: ${startIdx + 2} / span ${span}; position:relative;">
              ${truncLeft ? '← ' : ''}${r.first_name} ${r.last_name}${truncRight ? ' →' : ''}
              <div class="text-[10px] opacity-80">${r.code}</div>
            </div>`;
          }).join('');
          return `
            <div class="cal-room" style="border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0">
              <div><div class="font-semibold">${room.number}</div><div class="text-xs text-slate-500">${room.room_type}</div></div>
              ${badge(room.status)}
            </div>
            <div style="display:grid;grid-column:2 / span ${days.length};grid-template-columns:repeat(${days.length}, ${dayCol});position:relative;">
              ${cells}
              ${bars}
            </div>
          `;
        }).join('')}
      </div>
    </div>
  `;

  $('#cal-prev').onclick = () => { shiftCalendar(-state.calendarDays); };
  $('#cal-next').onclick = () => { shiftCalendar(state.calendarDays); };
  $('#cal-today').onclick = () => { state.calendarStart = new Date().toISOString().slice(0,10); render(); };
  $('#cal-start').onchange = (e) => { state.calendarStart = e.target.value; render(); };
  $('#cal-days').onchange = (e) => { state.calendarDays = Number(e.target.value); render(); };
}

function shiftCalendar(delta) {
  const d = new Date(state.calendarStart + 'T00:00:00');
  d.setDate(d.getDate() + delta);
  state.calendarStart = d.toISOString().slice(0, 10);
  render();
}

// ============== RESERVATIONS ==============

async function renderReservations(root) {
  const params = new URLSearchParams({ status: state.resFilter });
  if (state.resQuery) params.set('q', state.resQuery);
  const list = await api.get('/api/reservations?' + params);
  state.reservations = list;

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div class="flex items-center gap-3 flex-wrap">
          <select id="res-filter" class="border border-slate-300 rounded-lg px-2 py-1.5 text-sm">
            <option value="all">All statuses</option>
            <option value="confirmed">Confirmed</option>
            <option value="checked_in">Checked in</option>
            <option value="checked_out">Checked out</option>
            <option value="cancelled">Cancelled</option>
            <option value="no_show">No show</option>
          </select>
          <input id="res-search" type="search" placeholder="Search by name or code…" value="${state.resQuery}"
            class="border border-slate-300 rounded-lg px-3 py-1.5 text-sm w-64" />
        </div>
        <button class="btn btn-primary" onclick="openNewReservationModal()">+ New reservation</button>
      </div>
      ${list.length === 0 ? '<div class="empty">No reservations match your filters</div>' : `
      <table class="data">
        <thead>
          <tr>
            <th>Code</th><th>Guest</th><th>Room</th><th>Dates</th><th>Status</th>
            <th>Source</th><th class="text-right">Total</th><th></th>
          </tr>
        </thead>
        <tbody>
          ${list.map(r => `
            <tr class="cursor-pointer" onclick="openReservation(${r.id})">
              <td class="font-mono text-xs">${r.code}</td>
              <td><div class="font-medium">${r.first_name} ${r.last_name}</div>
                  <div class="text-xs text-slate-500">${r.email || r.phone || ''}</div></td>
              <td>${r.room_number} · <span class="text-slate-500">${r.room_type}</span></td>
              <td>${fmtShort(r.check_in)} → ${fmtShort(r.check_out)}</td>
              <td>${badge(r.status)}</td>
              <td class="capitalize text-slate-600">${r.source}</td>
              <td class="text-right font-medium">${money(r.total_amount)}</td>
              <td class="text-right">
                <span class="text-slate-400">›</span>
              </td>
            </tr>`).join('')}
        </tbody>
      </table>`}
    </div>
  `;

  $('#res-filter').value = state.resFilter;
  $('#res-filter').onchange = (e) => { state.resFilter = e.target.value; render(); };
  let debounce;
  $('#res-search').oninput = (e) => {
    clearTimeout(debounce);
    debounce = setTimeout(() => { state.resQuery = e.target.value; render(); }, 300);
  };
}

async function openReservation(id) {
  const r = await api.get(`/api/reservations/${id}`);
  const nights = Math.round((new Date(r.check_out) - new Date(r.check_in)) / 86400000);
  openModal(
    `Reservation ${r.code}`,
    `
    <div class="space-y-4">
      <div class="flex justify-between items-start">
        <div>
          <div class="text-lg font-semibold">${r.first_name} ${r.last_name}</div>
          <div class="text-sm text-slate-500">${r.email || ''} ${r.phone ? '· ' + r.phone : ''}</div>
        </div>
        ${badge(r.status)}
      </div>
      <div class="grid grid-cols-2 gap-3 text-sm">
        <div><div class="text-slate-500 text-xs">Room</div><div class="font-medium">${r.room_number} — ${r.room_type}</div></div>
        <div><div class="text-slate-500 text-xs">Source</div><div class="font-medium capitalize">${r.source}</div></div>
        <div><div class="text-slate-500 text-xs">Check-in</div><div class="font-medium">${fmtDate(r.check_in)}</div></div>
        <div><div class="text-slate-500 text-xs">Check-out</div><div class="font-medium">${fmtDate(r.check_out)}</div></div>
        <div><div class="text-slate-500 text-xs">Guests</div><div class="font-medium">${r.adults} adults · ${r.children} children</div></div>
        <div><div class="text-slate-500 text-xs">Nights</div><div class="font-medium">${nights}</div></div>
      </div>
      <div class="bg-slate-50 rounded-lg p-3 text-sm">
        <div class="flex justify-between"><span>Rate (${nights} × ${money(r.base_rate)})</span><span>${money(r.total_amount)}</span></div>
        <div class="flex justify-between text-slate-600"><span>Paid</span><span>${money(r.paid_amount)}</span></div>
        <div class="flex justify-between font-semibold mt-1 pt-1 border-t border-slate-200">
          <span>Balance</span><span>${money(r.total_amount - r.paid_amount)}</span>
        </div>
      </div>
      ${r.notes ? `<div class="text-sm"><div class="text-slate-500 text-xs mb-1">Notes</div>${r.notes}</div>` : ''}
    </div>
    `,
    `
      ${r.status === 'confirmed' ? `<button class="btn btn-primary" onclick="changeStatus(${r.id}, 'checked_in')">Check in</button>` : ''}
      ${r.status === 'checked_in' ? `<button class="btn btn-primary" onclick="changeStatus(${r.id}, 'checked_out')">Check out</button>` : ''}
      ${r.status === 'confirmed' ? `<button class="btn btn-danger" onclick="changeStatus(${r.id}, 'cancelled')">Cancel</button>` : ''}
      <button class="btn btn-secondary" data-close="1">Close</button>
    `
  );
}

async function changeStatus(id, status) {
  try {
    await api.send(`/api/reservations/${id}/status`, 'PATCH', { status });
    closeModal();
    toast(`Reservation updated to ${status.replace('_', ' ')}`);
    render();
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function openNewReservationModal() {
  if (!state.rooms.length) state.rooms = await api.get('/api/rooms');
  if (!state.guests.length) state.guests = await api.get('/api/guests');

  const today = new Date().toISOString().slice(0, 10);
  const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);

  openModal(
    'New reservation',
    `
    <form id="new-res-form" class="space-y-4">
      <div class="grid grid-cols-2 gap-3">
        <div class="form-field"><label>Check-in</label><input type="date" name="check_in" value="${today}" required /></div>
        <div class="form-field"><label>Check-out</label><input type="date" name="check_out" value="${tomorrow}" required /></div>
        <div class="form-field"><label>Room</label>
          <select name="room_id" required>
            ${state.rooms.map(r => `<option value="${r.id}">${r.number} — ${r.room_type} (${money(r.base_rate)}/night)</option>`).join('')}
          </select>
        </div>
        <div class="form-field"><label>Source</label>
          <select name="source">
            <option value="direct">Direct</option>
            <option value="booking.com">Booking.com</option>
            <option value="expedia">Expedia</option>
            <option value="airbnb">Airbnb</option>
            <option value="phone">Phone</option>
          </select>
        </div>
        <div class="form-field"><label>Adults</label><input type="number" name="adults" value="2" min="1" /></div>
        <div class="form-field"><label>Children</label><input type="number" name="children" value="0" min="0" /></div>
      </div>
      <div class="border-t pt-3">
        <label class="flex items-center gap-2 text-sm mb-3">
          <input type="checkbox" id="existing-guest-toggle" />
          Use existing guest
        </label>
        <div id="existing-guest-field" class="form-field hidden">
          <label>Guest</label>
          <select name="guest_id">
            <option value="">— Select —</option>
            ${state.guests.map(g => `<option value="${g.id}">${g.first_name} ${g.last_name}${g.email?' — '+g.email:''}</option>`).join('')}
          </select>
        </div>
        <div id="new-guest-fields" class="grid grid-cols-2 gap-3">
          <div class="form-field"><label>First name</label><input name="first_name" required /></div>
          <div class="form-field"><label>Last name</label><input name="last_name" required /></div>
          <div class="form-field"><label>Email</label><input type="email" name="email" /></div>
          <div class="form-field"><label>Phone</label><input name="phone" /></div>
          <div class="form-field col-span-2"><label>Country</label><input name="country" /></div>
        </div>
      </div>
      <div class="form-field"><label>Notes</label><textarea name="notes" rows="2"></textarea></div>
    </form>
    `,
    `<button class="btn btn-secondary" data-close="1">Cancel</button>
     <button class="btn btn-primary" id="submit-res">Create reservation</button>`
  );

  $('#existing-guest-toggle').onchange = (e) => {
    const existing = e.target.checked;
    $('#existing-guest-field').classList.toggle('hidden', !existing);
    $('#new-guest-fields').classList.toggle('hidden', existing);
    ['first_name', 'last_name'].forEach(n => {
      const el = $(`[name=${n}]`);
      if (el) el.required = !existing;
    });
  };

  $('#submit-res').onclick = async () => {
    const form = $('#new-res-form');
    const data = Object.fromEntries(new FormData(form));
    data.room_id = Number(data.room_id);
    data.adults = Number(data.adults);
    data.children = Number(data.children);
    if ($('#existing-guest-toggle').checked) {
      if (!data.guest_id) { toast('Select a guest', 'error'); return; }
      data.guest_id = Number(data.guest_id);
      ['first_name','last_name','email','phone','country'].forEach(k => delete data[k]);
    } else {
      delete data.guest_id;
    }
    try {
      await api.send('/api/reservations', 'POST', data);
      closeModal();
      toast('Reservation created');
      render();
    } catch (e) {
      toast(e.message, 'error');
    }
  };
}

// ============== GUESTS ==============

async function renderGuests(root) {
  const params = state.guestQuery ? '?q=' + encodeURIComponent(state.guestQuery) : '';
  const list = await api.get('/api/guests' + params);
  state.guests = list;

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <input id="guest-search" type="search" placeholder="Search guests…" value="${state.guestQuery}"
          class="border border-slate-300 rounded-lg px-3 py-1.5 text-sm w-64" />
        <button class="btn btn-primary" onclick="openGuestModal()">+ Add guest</button>
      </div>
      ${list.length === 0 ? '<div class="empty">No guests yet</div>' : `
      <table class="data">
        <thead><tr><th>Name</th><th>Email</th><th>Phone</th><th>Country</th><th>Notes</th><th></th></tr></thead>
        <tbody>
          ${list.map(g => `
            <tr>
              <td class="font-medium">${g.first_name} ${g.last_name}</td>
              <td>${g.email || '—'}</td>
              <td>${g.phone || '—'}</td>
              <td>${g.country || '—'}</td>
              <td class="text-slate-500 text-xs">${g.notes || ''}</td>
              <td class="text-right">
                <button class="btn btn-secondary btn-xs" onclick="openGuestModal(${g.id})">Edit</button>
                <button class="btn btn-secondary btn-xs" onclick="viewGuestHistory(${g.id})">History</button>
              </td>
            </tr>`).join('')}
        </tbody>
      </table>`}
    </div>
  `;

  let debounce;
  $('#guest-search').oninput = (e) => {
    clearTimeout(debounce);
    debounce = setTimeout(() => { state.guestQuery = e.target.value; render(); }, 300);
  };
}

async function openGuestModal(id) {
  let guest = { first_name: '', last_name: '', email: '', phone: '', country: '', notes: '' };
  if (id) {
    const res = await api.get(`/api/guests/${id}`);
    guest = res.guest;
  }
  openModal(
    id ? 'Edit guest' : 'New guest',
    `<form id="guest-form" class="grid grid-cols-2 gap-3">
      <div class="form-field"><label>First name</label><input name="first_name" value="${guest.first_name||''}" required /></div>
      <div class="form-field"><label>Last name</label><input name="last_name" value="${guest.last_name||''}" required /></div>
      <div class="form-field"><label>Email</label><input type="email" name="email" value="${guest.email||''}" /></div>
      <div class="form-field"><label>Phone</label><input name="phone" value="${guest.phone||''}" /></div>
      <div class="form-field col-span-2"><label>Country</label><input name="country" value="${guest.country||''}" /></div>
      <div class="form-field col-span-2"><label>Notes</label><textarea name="notes" rows="2">${guest.notes||''}</textarea></div>
    </form>`,
    `<button class="btn btn-secondary" data-close="1">Cancel</button>
     <button class="btn btn-primary" id="submit-guest">Save</button>`
  );
  $('#submit-guest').onclick = async () => {
    const data = Object.fromEntries(new FormData($('#guest-form')));
    try {
      if (id) await api.send(`/api/guests/${id}`, 'PUT', data);
      else await api.send('/api/guests', 'POST', data);
      closeModal();
      toast('Guest saved');
      state.guests = [];
      render();
    } catch (e) { toast(e.message, 'error'); }
  };
}

async function viewGuestHistory(id) {
  const data = await api.get(`/api/guests/${id}`);
  const { guest, history } = data;
  openModal(
    `${guest.first_name} ${guest.last_name}`,
    `<div class="text-sm text-slate-500 mb-3">${guest.email || ''} ${guest.phone ? '· ' + guest.phone : ''}</div>
     ${history.length === 0 ? '<div class="empty">No reservations yet</div>' : `
      <table class="data" style="border:1px solid #e2e8f0;border-radius:0.5rem;overflow:hidden">
        <thead><tr><th>Code</th><th>Room</th><th>Dates</th><th>Status</th><th>Total</th></tr></thead>
        <tbody>
          ${history.map(h => `
            <tr>
              <td class="font-mono text-xs">${h.code}</td>
              <td>${h.room_number}</td>
              <td>${fmtShort(h.check_in)} → ${fmtShort(h.check_out)}</td>
              <td>${badge(h.status)}</td>
              <td>${money(h.total_amount)}</td>
            </tr>`).join('')}
        </tbody>
      </table>`}`,
    `<button class="btn btn-secondary" data-close="1">Close</button>`
  );
}

// ============== ROOMS ==============

async function renderRooms(root) {
  const rooms = await api.get('/api/rooms');
  state.rooms = rooms;

  root.innerHTML = `
    <div class="panel">
      <div class="panel-header">
        <div class="panel-title">Room inventory</div>
        <button class="btn btn-primary" onclick="openRoomModal()">+ Add room</button>
      </div>
      <table class="data">
        <thead>
          <tr><th>Room #</th><th>Type</th><th>Capacity</th><th>Base rate</th><th>Housekeeping</th><th></th></tr>
        </thead>
        <tbody>
          ${rooms.map(r => `
            <tr>
              <td class="font-semibold">${r.number}</td>
              <td>${r.room_type}<div class="text-xs text-slate-500">${r.description || ''}</div></td>
              <td>${r.capacity} guests</td>
              <td>${money(r.base_rate)}</td>
              <td>
                <select onchange="updateRoomStatus(${r.id}, this.value)" class="border border-slate-300 rounded px-2 py-1 text-xs">
                  <option value="clean" ${r.status==='clean'?'selected':''}>Clean</option>
                  <option value="dirty" ${r.status==='dirty'?'selected':''}>Dirty</option>
                  <option value="inspected" ${r.status==='inspected'?'selected':''}>Inspected</option>
                  <option value="out_of_order" ${r.status==='out_of_order'?'selected':''}>Out of order</option>
                </select>
              </td>
              <td class="text-right">
                <button class="btn btn-secondary btn-xs" onclick="openRoomModal(${r.id})">Edit</button>
              </td>
            </tr>`).join('')}
        </tbody>
      </table>
    </div>
  `;
}

async function updateRoomStatus(id, status) {
  try {
    await api.send(`/api/rooms/${id}/status`, 'PATCH', { status });
    toast('Room status updated');
  } catch (e) { toast(e.message, 'error'); }
}

function openRoomModal(id) {
  const room = id ? state.rooms.find(r => r.id === id) : { number:'', room_type:'', capacity:2, base_rate:100, status:'clean', description:'' };
  openModal(
    id ? `Edit room ${room.number}` : 'New room',
    `<form id="room-form" class="grid grid-cols-2 gap-3">
      <div class="form-field"><label>Room number</label><input name="number" value="${room.number}" required /></div>
      <div class="form-field"><label>Room type</label><input name="room_type" value="${room.room_type}" required /></div>
      <div class="form-field"><label>Capacity</label><input type="number" name="capacity" value="${room.capacity}" min="1" required /></div>
      <div class="form-field"><label>Base rate / night</label><input type="number" name="base_rate" value="${room.base_rate}" step="0.01" min="0" required /></div>
      <div class="form-field col-span-2"><label>Description</label><input name="description" value="${room.description||''}" /></div>
    </form>`,
    `<button class="btn btn-secondary" data-close="1">Cancel</button>
     <button class="btn btn-primary" id="submit-room">Save</button>`
  );
  $('#submit-room').onclick = async () => {
    const data = Object.fromEntries(new FormData($('#room-form')));
    data.capacity = Number(data.capacity);
    data.base_rate = Number(data.base_rate);
    data.status = room.status || 'clean';
    try {
      if (id) await api.send(`/api/rooms/${id}`, 'PUT', data);
      else await api.send('/api/rooms', 'POST', data);
      closeModal();
      toast('Room saved');
      render();
    } catch (e) { toast(e.message, 'error'); }
  };
}

// ============== BOOT ==============

window.addEventListener('hashchange', () => {
  const tab = location.hash.replace('#', '') || 'dashboard';
  setTab(tab);
});

document.addEventListener('DOMContentLoaded', () => {
  $('#new-reservation-btn').onclick = openNewReservationModal;
  $$('#nav .nav-link').forEach(a => a.onclick = (e) => {
    e.preventDefault();
    location.hash = a.dataset.tab;
  });
  const tab = location.hash.replace('#', '') || 'dashboard';
  setTab(tab);
});

// Expose for inline handlers
window.changeStatus = changeStatus;
window.openReservation = openReservation;
window.openNewReservationModal = openNewReservationModal;
window.openGuestModal = openGuestModal;
window.viewGuestHistory = viewGuestHistory;
window.openRoomModal = openRoomModal;
window.updateRoomStatus = updateRoomStatus;
