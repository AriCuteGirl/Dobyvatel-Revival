'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const state = { csrf: '', view: '', timer: null, match: null, popover: null };
const CATEGORIES = { 1: 'Hudba a umění', 2: 'Kalendář', 3: 'Zeměpis', 4: 'Historie', 5: 'Literatura',
  6: 'Matematika', 7: 'Věda', 8: 'Sport', 9: 'Film a TV', 10: 'Ostatní' };
// Approximate west-to-east layout of the 15 Czech regions used by the game map.
const MAP_POS = { 1: [70, 190], 2: [175, 165], 3: [245, 70], 4: [130, 285], 5: [245, 245], 6: [300, 345],
  7: [345, 170], 8: [365, 60], 9: [395, 280], 10: [470, 220], 11: [500, 115], 12: [620, 150],
  13: [720, 115], 14: [575, 270], 15: [700, 265] };

/* ---------- tiny DOM builder (text only, never innerHTML) ---------- */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'style') node.style.cssText = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'value') node.value = value;
    else if (key === 'checked') node.checked = !!value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
function svg(tag, props = {}, ...children) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'text') node.textContent = value;
    else node.setAttribute(key, value);
  }
  children.flat().forEach(c => c && node.append(c));
  return node;
}

/* ---------- helpers ---------- */
function toast(message, bad = false) {
  const el = h('div', { class: 'toast' + (bad ? ' bad' : '') }, message);
  $('#toasts').append(el);
  setTimeout(() => el.remove(), 3500);
}
function ago(ts) {
  if (!ts) return '—';
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 60) return s + ' s ago';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  return Math.floor(s / 86400) + ' d ago';
}
function clock(ts) { return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
function duration(s) {
  const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${hh}h` : hh ? `${hh}h ${m}m` : `${m}m`;
}
function playerClass(slot) { return 'p' + slot; }
function megabytes(mb) { return mb >= 2048 ? (mb / 1024).toFixed(1) + ' GB' : mb + ' MB'; }

async function api(method, path, body) {
  const opts = { method, headers: {}, credentials: 'same-origin' };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  if (method !== 'GET') opts.headers['X-Admin-CSRF'] = state.csrf;
  let res;
  try { res = await fetch('/admin/api/' + path, opts); }
  catch (err) { setStatus(false); throw new Error('Server unreachable'); }
  setStatus(true);
  const data = await res.json().catch(() => ({}));
  if (res.status === 401 && path !== 'login') { showLogin(); throw new Error('Signed out'); }
  if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}
async function act(method, path, body, okMessage) {
  try {
    const data = await api(method, path, body);
    if (okMessage) toast(okMessage);
    return data;
  } catch (err) { toast(err.message, true); return null; }
}
function setStatus(up) {
  const el = $('#server-status');
  el.className = 'status ' + (up ? 'live' : 'down');
  el.lastChild.textContent = up ? 'server online' : 'server unreachable';
}

/* ---------- auth ---------- */
function showLogin() {
  clearInterval(state.timer);
  $('#app').classList.add('hidden');
  $('#login').classList.remove('hidden');
  $('#login-form input[name=username]').focus();
}
async function showApp() {
  $('#login').classList.add('hidden');
  $('#app').classList.remove('hidden');
  route();
}
$('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const form = new FormData(e.target);
  $('#login-error').textContent = '';
  try {
    const data = await api('POST', 'login', { username: form.get('username'), password: form.get('password') });
    state.csrf = data.csrf;
    e.target.reset();
    showApp();
  } catch (err) { $('#login-error').textContent = err.message; }
});
$('#logout').addEventListener('click', async () => {
  await act('POST', 'logout', {});
  state.csrf = '';
  showLogin();
});

/* ---------- router ---------- */
const VIEWS = { overview: viewOverview, matches: viewMatches, match: viewMatch, players: viewPlayers,
  questions: viewQuestions, activity: viewActivity, settings: viewSettings };
window.addEventListener('hashchange', route);
function route() {
  clearInterval(state.timer);
  closePopover();
  const [name, arg] = location.hash.slice(1).split('/');
  const view = VIEWS[name] ? name : 'overview';
  state.view = view;
  document.querySelectorAll('#nav a').forEach(a =>
    a.classList.toggle('active', a.dataset.view === (view === 'match' ? 'matches' : view)));
  const main = $('#main');
  main.replaceChildren(h('p', { class: 'muted' }, 'Loading…'));
  VIEWS[view](main, arg);
}
function live(fn, ms = 2000) {
  fn();
  state.timer = setInterval(() => { if (!document.hidden) fn(); }, ms);
}
function pageHead(title, subtitle, ...right) {
  return h('div', { class: 'page-head' },
    h('div', {}, h('h2', {}, title), subtitle ? h('p', { class: 'muted' }, subtitle) : null),
    h('div', { class: 'actions' }, ...right));
}
function updateNav(o) {
  $('#nav-matches').textContent = o.matches.filter(m => m.started).length || '';
  $('#nav-online').textContent = o.online.length || '';
}

/* ---------- overview ---------- */
function viewOverview(main) {
  live(async () => {
    const o = await api('GET', 'overview').catch(() => null);
    if (!o || state.view !== 'overview') return;
    updateNav(o);
    const sys = o.system || {};
    const live = o.matches.filter(m => m.started);
    main.replaceChildren(
      pageHead('Overview', 'Everything happening in the realm right now'),
      h('div', { class: 'grid stats' },
        stat('Online now', o.online.length, 'green', 'players connected'),
        stat('Live matches', live.length, 'gold', `${o.matches.length - live.length} rooms waiting`),
        stat('Accounts', o.accounts, 'violet', 'registered players'),
        stat('Questions', o.questions, '', 'in the active bank'),
        stat('Uptime', duration(o.uptime), '', 'since last restart'),
        stat('Pi temperature', sys.temp_c !== undefined ? sys.temp_c + ' °C' : '—', '', sys.load !== undefined ? 'load ' + sys.load : ''),
        stat('Free RAM', sys.mem_free_mb !== undefined ? megabytes(sys.mem_free_mb) : '—', '',
          sys.mem_total_mb ? `of ${sys.mem_total_mb} MB · server ${sys.server_mb} MB` : ''),
      ),
      h('div', { class: 'grid two', style: 'margin-top:16px' },
        h('div', { class: 'card' }, h('h3', {}, 'Live matches'),
          live.length ? h('div', { class: 'list' }, live.map(matchRow)) : h('div', { class: 'empty' }, 'No battles right now')),
        h('div', { class: 'card' }, h('h3', {}, 'Who is online'),
          o.online.length ? h('div', { class: 'list' }, o.online.map(u => h('div', { class: 'row' },
            h('span', { class: 'dot' }), h('span', { class: 'grow' }, u.name),
            h('span', { class: 'badge' }, u.match ? 'in a match' : (u.screen || '').toLowerCase()))))
            : h('div', { class: 'empty' }, 'Nobody is online')),
      ),
      h('div', { class: 'card', style: 'margin-top:16px' }, h('h3', {}, 'Recent activity'), eventList(o.events)),
    );
  });
}
function stat(label, value, tone, sub) {
  return h('div', { class: 'card stat ' + (tone || '') },
    h('div', { class: 'label' }, label), h('div', { class: 'value' }, value), sub ? h('div', { class: 'sub' }, sub) : null);
}
function matchRow(m) {
  return h('div', { class: 'row', style: 'cursor:pointer', onclick: () => { location.hash = 'match/' + m.key; } },
    h('span', { class: 'badge ' + (m.state === 'Válka' ? 'war' : 'gold') }, m.state),
    h('span', { class: 'grow' }, m.players.map(p => p.name).join(' vs ')),
    h('span', { class: 'muted' }, m.rule));
}
function eventList(events) {
  if (!events.length) return h('div', { class: 'empty' }, 'Quiet so far');
  return h('div', {}, events.map(e => h('div', { class: 'event' },
    h('time', {}, clock(e.t)), h('span', { class: 'tag ' + e.kind }, e.kind), h('span', {}, e.text))));
}

/* ---------- matches ---------- */
function viewMatches(main) {
  live(async () => {
    const data = await api('GET', 'matches').catch(() => null);
    if (!data || state.view !== 'matches') return;
    const items = data.matches;
    main.replaceChildren(
      pageHead('Live matches', 'Click a match to take control of it'),
      items.length ? h('div', { class: 'grid two' }, items.map(m =>
        h('div', { class: 'card match-card', onclick: () => { location.hash = 'match/' + m.key; } },
          h('div', { class: 'match-top' },
            h('strong', {}, m.kind === 'solo' ? 'Bot match' : `Friendly room ${m.code ? '#' + m.code : ''}`),
            h('span', { class: 'badge ' + (m.state === 'Válka' ? 'war' : 'gold') },
              m.state + (m.round ? ' · kolo ' + m.round : ''))),
          h('div', { class: 'muted' }, m.rule),
          h('div', { class: 'list' }, m.players.map(p => h('div', { class: 'mini-player ' + playerClass(p.slot) },
            h('span', {}, p.name, ' ', h('span', { class: 'badge ' + (p.human ? 'human' : 'bot') }, p.human ? 'human' : 'bot')),
            h('span', { class: 'score' }, p.points)))),
        ))) : h('div', { class: 'empty' }, 'No matches or waiting rooms right now'),
    );
  });
}

function viewMatch(main, key) {
  state.match = { key, chatSlot: 1 };
  live(async () => {
    const d = await api('GET', 'matches/' + key).catch(err => { if (err.message.includes('over')) return 'gone'; return null; });
    if (state.view !== 'match' || state.match.key !== key) return;
    if (d === 'gone') {
      main.replaceChildren(pageHead('Match ended', 'This match is no longer running',
        h('a', { class: 'btn', href: '#matches' }, 'Back to matches')));
      clearInterval(state.timer);
      return;
    }
    if (!d) return;
    const typing = document.activeElement && document.activeElement.closest('#chat-form');
    if ((state.popover || typing) && main.querySelector('.match-layout')) return;
    renderMatch(main, d);
  }, 1500);
}

function matchAction(body, message) {
  return act('POST', `matches/${state.match.key}/action`, body, message);
}

function renderMatch(main, d) {
  const m = d.match;
  const title = m.kind === 'solo' ? 'Bot match' : `Friendly room ${m.code ? '#' + m.code : ''}`;
  const head = pageHead(title, `${m.rule} · ${m.state}${m.round ? ' · kolo ' + m.round : ''}${d.ready ? ' · ready ' + d.ready : ''}`,
    h('a', { class: 'btn ghost', href: '#matches' }, '← All matches'));
  if (!d.players) {
    main.replaceChildren(head, h('div', { class: 'card' }, h('h3', {}, 'Waiting room'),
      h('div', { class: 'list' }, m.players.map(p => h('div', { class: 'mini-player ' + playerClass(p.slot) }, p.name))),
      h('div', { class: 'actions', style: 'margin-top:14px' },
        h('button', { class: 'btn danger', onclick: () => confirm('Close this room?') && matchAction({ action: 'close' }, 'Room closed') }, 'Close room'))));
    return;
  }
  const mapCard = h('div', { class: 'card map-wrap' }, h('h3', {}, 'Battlefield'), drawMap(d),
    h('div', { class: 'legend' }, d.players.map(p => h('span', { class: playerClass(p.slot) }, p.name)),
      h('span', { style: '--c: var(--neutral)' }, 'neutral'), h('span', { style: '--c: var(--gold)' }, 'dashed ring = fortress')));
  const side = h('div', { class: 'grid' }, questionCard(d), d.players.map(p => playerCard(p, d)));
  const controls = h('div', { class: 'card danger-zone' }, h('h3', {}, 'Game master'),
    h('div', { class: 'actions' },
      h('button', { class: 'btn', title: 'Everyone who still has to answer answers now (bots randomly, humans count as no answer)',
        onclick: () => matchAction({ action: 'hurry' }, 'Forced the answers') }, 'Force answers now'),
      h('button', { class: 'btn', title: 'Advance without waiting for the phones to finish their animations',
        onclick: () => matchAction({ action: 'skip' }, 'Skipped the wait') }, 'Skip waiting'),
      h('button', { class: 'btn danger', onclick: () => confirm('End the match now and show results?') && matchAction({ action: 'end' }, 'Match ended') }, 'End match → results'),
      h('button', { class: 'btn danger', onclick: () => confirm('Close the match and send everyone back to the lobby?') && matchAction({ action: 'close' }, 'Match closed') }, 'Close match')),
    h('p', { class: 'muted', style: 'margin:12px 0 0' }, 'Map, points and tower edits reach the phones at the next game step.'));
  main.replaceChildren(head,
    h('div', { class: 'match-layout' },
      h('div', { class: 'grid' }, mapCard, chatCard(d), controls), side));
}

function drawMap(d) {
  const colors = { 0: 'var(--neutral)', 1: 'var(--p1)', 2: 'var(--p2)', 3: 'var(--p3)', 4: 'var(--p4)' };
  const root = svg('svg', { class: 'map', viewBox: '0 0 790 400', role: 'img', 'aria-label': 'Game map' });
  const drawn = new Set();
  for (const [a, list] of Object.entries(d.neighbours)) {
    for (const b of list) {
      const id = [a, b].sort().join('-');
      if (drawn.has(id)) continue;
      drawn.add(id);
      root.append(svg('line', { class: 'edge', x1: MAP_POS[a][0], y1: MAP_POS[a][1], x2: MAP_POS[b][0], y2: MAP_POS[b][1] }));
    }
  }
  const targets = new Set(d.players.map(p => p.selection).filter(Boolean));
  for (const area of d.areas) {
    const [x, y] = MAP_POS[area.n];
    const g = svg('g', { class: 'node', onclick: (e) => openAreaMenu(e, area, d) });
    if (targets.has(area.n)) g.append(svg('circle', { class: 'target', cx: x, cy: y, r: 33 }));
    g.append(svg('circle', { class: 'body', cx: x, cy: y, r: area.base ? 27 : 22, fill: colors[area.owner] }));
    if (area.fortress) g.append(svg('circle', { class: 'fort', cx: x, cy: y, r: 30 }));
    if (area.base) {
      const owner = d.players.find(p => p.base === area.n);
      const towers = owner ? owner.towers : 0;
      for (let i = 0; i < 3; i++) {
        g.append(svg('rect', { class: 'tower' + (i < towers ? '' : ' lost'), x: x - 13 + i * 9, y: y - 40, width: 7, height: 10, rx: 1.5 }));
      }
    }
    g.append(svg('text', { x, y, text: area.base ? '♜' : String(area.n) }));
    g.append(svg('title', { text: `Area ${area.n} · ${area.value} b${area.base ? ' · castle' : ''}${area.fortress ? ' · fortress' : ''}` }));
    root.append(g);
  }
  return root;
}

function closePopover() {
  if (state.popover) { state.popover.remove(); state.popover = null; }
}
document.addEventListener('click', (e) => {
  if (state.popover && !state.popover.contains(e.target) && !e.target.closest('.node')) closePopover();
});
function openAreaMenu(event, area, d) {
  closePopover();
  const wrap = event.target.closest('.map-wrap');
  const box = wrap.getBoundingClientRect();
  const give = (owner, label) => h('button', { class: 'btn small ' + (owner ? playerClass(owner) : ''),
    style: owner ? 'border-color: var(--c)' : '',
    onclick: async () => { closePopover(); await matchAction({ action: 'area', area: area.n, owner }, label); } },
    owner ? `Give to ${d.players[owner - 1].name}` : 'Make neutral');
  const menu = h('div', { class: 'popover', style: `left:${event.clientX - box.left + 10}px; top:${event.clientY - box.top + 10}px` },
    h('strong', {}, `Area ${area.n}${area.base ? ' · castle' : ''}`),
    area.base ? h('span', { class: 'muted' }, 'Castles: use the tower buttons') :
      (d.players || []).map((_, i) => i + 1).filter(o => o !== area.owner).map(o => give(o, 'Territory handed over')).concat(area.owner ? [give(0, 'Area freed')] : []),
    h('button', { class: 'btn small', onclick: async () => { closePopover(); await matchAction({ action: 'fortress', area: area.n }, 'Fortress toggled'); } },
      area.fortress ? 'Remove fortress' : 'Build fortress'));
  wrap.append(menu);
  state.popover = menu;
  event.stopPropagation();
}

function questionCard(d) {
  const q = d.question;
  if (!q) return h('div', { class: 'card' }, h('h3', {}, 'Current question'), h('div', { class: 'empty' }, 'No question yet'));
  return h('div', { class: 'card' }, h('h3', {}, q.type === 'mc' ? 'Current question · 4 options' : 'Current question · number'),
    h('div', { class: 'question' }, q.text),
    q.type === 'mc' ? h('div', { class: 'options' }, q.options.map(o => h('div', { class: o === q.answer ? 'good' : '' }, o)))
      : h('div', { class: 'answer' }, 'Answer: ', q.answer));
}

function playerCard(p, d) {
  const status = p.passive ? 'eliminated' : p.waiting_for ? `answering (${p.waiting_for.toLowerCase()})` : 'waiting';
  const role = p.slot === d.offender && d.state_id === 4 ? 'attacker' : p.slot === d.defender && d.state_id === 4 ? 'defender' : '';
  const last = p.tip !== null && p.tip !== undefined ? `tip ${p.tip}` : p.answer > 0 ? `answer ${p.answer}` : '';
  return h('div', { class: 'card player ' + playerClass(p.slot) },
    h('div', { class: 'player-head' },
      h('span', { class: 'name' }, p.name),
      h('span', { class: 'score', style: 'font-size:20px' }, p.points)),
    h('div', { class: 'meta' },
      h('span', { class: 'badge ' + (p.human ? 'human' : 'bot') }, p.human ? 'human' : 'bot'),
      role ? h('span', { class: 'badge war' }, role) : null,
      h('span', {}, status), last ? h('span', {}, last) : null,
      h('span', { class: 'towers', title: p.towers + ' towers' },
        [0, 1, 2].map(i => h('i', { class: i < p.towers ? '' : 'lost' })))),
    h('div', { class: 'actions' },
      h('button', { class: 'btn small', onclick: () => matchAction({ action: 'points', slot: p.slot, amount: 200 }, '+200 points') }, '+200'),
      h('button', { class: 'btn small', onclick: () => matchAction({ action: 'points', slot: p.slot, amount: -200 }, '−200 points') }, '−200'),
      h('button', { class: 'btn small', onclick: () => matchAction({ action: 'tower', slot: p.slot, delta: 1 }, 'Tower destroyed') }, 'Break tower'),
      h('button', { class: 'btn small', onclick: () => matchAction({ action: 'tower', slot: p.slot, delta: -1 }, 'Tower rebuilt') }, 'Repair'),
      h('button', { class: 'btn small danger', onclick: () => confirm(`Eliminate ${p.name}? Their land goes to the leader.`) &&
        matchAction({ action: 'eliminate', slot: p.slot }, `${p.name} eliminated`) }, 'Eliminate'),
      p.human ? h('button', { class: 'btn small danger', onclick: () => confirm(`Kick ${p.name}? A bot takes the seat.`) &&
        matchAction({ action: 'kick', slot: p.slot }, `${p.name} kicked`) }, 'Kick') : null));
}

function chatCard(d) {
  const names = Object.fromEntries(d.players.map(p => [p.slot, p.name]));
  const log = h('div', { class: 'chat-log' }, d.chat.length ? d.chat.map(c =>
    h('div', { class: 'chat-line ' + playerClass(c.from) }, h('b', {}, names[c.from] || 'P' + c.from), c.admin ? ' (you)' : '', ': ', c.text))
    : h('div', { class: 'empty' }, 'No chat yet'));
  const select = h('select', { onchange: (e) => { state.match.chatSlot = Number(e.target.value); } },
    d.players.map(p => h('option', { value: p.slot, selected: p.slot === state.match.chatSlot ? 'selected' : null }, 'as ' + p.name)));
  const input = h('input', { placeholder: 'Say something in the game chat…', maxlength: 200 });
  const form = h('form', { id: 'chat-form', class: 'inline', onsubmit: async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = '';
    input.blur();
    await matchAction({ action: 'chat', slot: state.match.chatSlot, text }, 'Message sent');
  } }, select, input, h('button', { class: 'btn primary' }, 'Send'));
  setTimeout(() => { log.scrollTop = log.scrollHeight; });
  return h('div', { class: 'card' }, h('h3', {}, 'In-game chat'), log, form);
}

/* ---------- players ---------- */
function viewPlayers(main) {
  const search = h('input', { placeholder: 'Search by name or id…', oninput: () => load() });
  const table = h('div');
  const createForm = h('form', { class: 'inline', onsubmit: async (e) => {
    e.preventDefault();
    const [user, pass] = createForm.querySelectorAll('input');
    if (await act('POST', 'users', { username: user.value.trim(), password: pass.value }, `Player ${user.value.trim()} created`)) {
      createForm.reset(); load();
    }
  } }, h('input', { placeholder: 'New username', required: true }),
    h('input', { placeholder: 'Password', type: 'password', required: true, autocomplete: 'new-password' }),
    h('button', { class: 'btn primary' }, 'Create player'));
  main.replaceChildren(pageHead('Players', 'Click a player to edit, ban, kick or reset'),
    h('div', { class: 'card', style: 'margin-bottom:16px' }, h('h3', {}, 'Register a player'), createForm),
    h('div', { class: 'toolbar' }, search), table);
  async function load() {
    const data = await api('GET', 'users?q=' + encodeURIComponent(search.value)).catch(() => null);
    if (!data || state.view !== 'players') return;
    const users = data.users;
    table.replaceChildren(users.length ? h('div', { class: 'table-wrap' }, h('table', {},
      h('thead', {}, h('tr', {}, ['#', 'Player', 'Role', 'Level', 'XP', 'Gold', 'Energy', 'Lives', 'Games', 'Last seen', 'Status']
        .map(t => h('th', {}, t)))),
      h('tbody', {}, users.map(u => h('tr', { onclick: () => editUser(u, load) },
        h('td', {}, u.id), h('td', {}, h('strong', {}, u.display || u.username), u.display ? h('span', { class: 'muted' }, ' @' + u.username) : null),
        h('td', {}, u.role), h('td', { class: 'num' }, u.level), h('td', { class: 'num' }, u.xp), h('td', { class: 'num' }, u.gold),
        h('td', { class: 'num' }, u.energy), h('td', { class: 'num' }, u.lives), h('td', { class: 'num' }, u.games),
        h('td', {}, ago(u.last_login)),
        h('td', {}, u.banned ? h('span', { class: 'badge war' }, 'banned') : u.online ? h('span', { class: 'badge human' }, 'online') : h('span', { class: 'badge' }, 'offline')))))))
      : h('div', { class: 'empty' }, 'No players found'));
  }
  load();
  state.timer = setInterval(() => { if (!document.hidden && !$('.drawer')) load(); }, 5000);
}

function editUser(u, reload) {
  const fields = ['gold', 'xp', 'level', 'energy', 'lives', 'powerups', 'castle_level'];
  const labels = { gold: 'Gold', xp: 'XP', level: 'Level', energy: 'Energy', lives: 'Lives', powerups: 'Helps (each type)', castle_level: 'Castle level (1–7)' };
  const inputs = Object.fromEntries(fields.map(f => [f, h('input', { type: 'number', value: u[f] })]));
  const display = h('input', { value: u.display, placeholder: u.username, maxlength: 32 });
  const role = h('select', {}, ['member', 'admin', 'puppy'].map(r => h('option', { value: r, selected: r === u.role ? 'selected' : null }, r)));
  const banned = h('input', { type: 'checkbox', checked: u.banned });
  const password = h('input', { type: 'password', placeholder: 'New password', autocomplete: 'new-password' });
  const close = () => { backdrop.remove(); drawer.remove(); reload(); };
  const backdrop = h('div', { class: 'drawer-backdrop', onclick: close });
  const drawer = h('aside', { class: 'drawer', role: 'dialog', 'aria-label': 'Edit player' },
    h('div', { class: 'player-head' }, h('h2', {}, u.display || u.username), h('button', { class: 'btn ghost small', onclick: close }, 'Close')),
    h('div', { class: 'muted' }, `#${u.id} · @${u.username} · friend code ${u.friend_code || '—'} · joined ${ago(u.created)}`),
    h('div', { class: 'form-grid' },
      h('label', { class: 'full' }, 'Display name in game', display),
      h('label', {}, 'Role tag', role),
      fields.map(f => h('label', {}, labels[f], inputs[f])),
      h('label', { class: 'toggle full' }, banned, 'Banned (cannot log in)')),
    h('button', { class: 'btn primary', onclick: async () => {
      const body = { display: display.value, role: role.value, banned: banned.checked };
      fields.forEach(f => { body[f] = Number(inputs[f].value); });
      if (await act('POST', `users/${u.id}`, body, 'Player saved')) close();
    } }, 'Save changes'),
    h('div', { class: 'card' }, h('h3', {}, 'Reset password'),
      h('div', { class: 'inline' }, password, h('button', { class: 'btn', onclick: async () => {
        if (await act('POST', `users/${u.id}/password`, { password: password.value }, 'Password changed')) password.value = '';
      } }, 'Set'))),
    h('div', { class: 'card danger-zone' }, h('h3', {}, 'Danger zone'),
      h('div', { class: 'actions' },
        h('button', { class: 'btn', onclick: () => act('POST', `users/${u.id}/kick`, {}, 'Disconnected') }, 'Disconnect now'),
        h('button', { class: 'btn danger', onclick: async () => {
          if (prompt(`Type ${u.username} to delete this player (a backup is kept on the Pi)`) !== u.username) return;
          if (await act('POST', `users/${u.id}/delete`, {}, 'Player deleted')) close();
        } }, 'Delete player'))));
  document.body.append(backdrop, drawer);
}

/* ---------- questions ---------- */
function viewQuestions(main) {
  let type = '', offset = 0;
  const search = h('input', { placeholder: 'Search questions…', oninput: () => { offset = 0; load(); } });
  const seg = h('div', { class: 'seg' }, [['', 'All'], ['tip', 'Number'], ['mc', '4 options']].map(([value, label]) =>
    h('button', { class: value === type ? 'on' : '', onclick: (e) => {
      type = value; offset = 0;
      seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); load();
    } }, label)));
  const list = h('div', { class: 'grid' });
  const pager = h('div', { class: 'actions', style: 'margin-top:14px' });
  main.replaceChildren(pageHead('Questions', 'Add your own, or switch off ones you do not like'),
    addQuestionCard(() => load()),
    h('div', { class: 'toolbar', style: 'margin-top:16px' }, seg, search, h('span', { id: 'q-count', class: 'muted' })),
    list, pager);
  async function load() {
    const data = await api('GET', `questions?type=${type}&offset=${offset}&q=${encodeURIComponent(search.value)}`).catch(() => null);
    if (!data || state.view !== 'questions') return;
    $('#q-count').textContent = `${data.total} shown · ${data.counts.tip || 0} number · ${data.counts.mc || 0} four-option`;
    list.replaceChildren(...(data.items.length ? data.items.map(q => h('div', { class: 'card q-item' + (q.disabled ? ' disabled' : '') },
      h('div', { class: 'q-meta' },
        h('span', { class: 'badge gold' }, q.type === 'mc' ? '4 options' : 'number'),
        h('span', { class: 'badge' }, CATEGORIES[q.category] || 'kategorie ' + q.category),
        q.custom ? h('span', { class: 'badge human' }, 'yours') : null,
        q.disabled ? h('span', { class: 'badge war' }, 'off') : null,
        h('span', { class: 'muted', style: 'margin-left:auto' }, q.id)),
      h('div', { class: 'question' }, q.question),
      q.type === 'mc' ? h('div', { class: 'options' }, q.answers.map((a, i) => h('div', { class: i === 0 ? 'good' : '' }, a)))
        : h('div', { class: 'answer' }, 'Answer: ', q.answer),
      h('div', { class: 'actions' },
        h('button', { class: 'btn small', onclick: async () => {
          if (await act('POST', `questions/${q.id}/${q.disabled ? 'enable' : 'disable'}`, {}, q.disabled ? 'Question on' : 'Question off')) load();
        } }, q.disabled ? 'Turn on' : 'Turn off'),
        q.custom ? h('button', { class: 'btn small danger', onclick: async () => {
          if (confirm('Delete this question?') && await act('POST', `questions/${q.id}/delete`, {}, 'Deleted')) load();
        } }, 'Delete') : null)))
      : [h('div', { class: 'empty' }, 'Nothing matches')]));
    pager.replaceChildren(
      offset > 0 ? h('button', { class: 'btn', onclick: () => { offset = Math.max(0, offset - 60); load(); } }, '← Previous') : null,
      offset + 60 < data.total ? h('button', { class: 'btn', onclick: () => { offset += 60; load(); } }, 'Next →') : null);
  }
  load();
}

function addQuestionCard(onAdded) {
  let type = 'tip';
  const question = h('input', { placeholder: 'Question text', maxlength: 200 });
  const category = h('select', {}, Object.entries(CATEGORIES).map(([v, l]) => h('option', { value: v, selected: v === '9' ? 'selected' : null }, l)));
  const answer = h('input', { type: 'number', placeholder: 'Exact number' });
  const options = [0, 1, 2, 3].map(i => h('input', { placeholder: i === 0 ? 'Correct answer' : `Wrong answer ${i}`, maxlength: 60 }));
  const answerBox = h('div', { class: 'full' });
  const renderAnswers = () => answerBox.replaceChildren(type === 'tip'
    ? h('label', {}, 'Answer', answer)
    : h('div', { class: 'form-grid' }, options.map((o, i) => h('label', {}, i === 0 ? 'Correct ✓' : 'Wrong', o))));
  const seg = h('div', { class: 'seg' }, [['tip', 'Number answer'], ['mc', 'Four options']].map(([value, label]) =>
    h('button', { type: 'button', class: value === type ? 'on' : '', onclick: (e) => {
      type = value; seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', b === e.target)); renderAnswers();
    } }, label)));
  renderAnswers();
  return h('div', { class: 'card' }, h('h3', {}, 'Add a question'),
    h('div', { class: 'form-grid' },
      h('div', { class: 'full' }, seg),
      h('label', { class: 'full' }, 'Question', question),
      h('label', {}, 'Category (icon in game)', category),
      answerBox,
      h('div', { class: 'full' }, h('button', { class: 'btn primary', onclick: async () => {
        const body = { type, question: question.value, category: Number(category.value) };
        if (type === 'tip') body.answer = answer.value; else body.answers = options.map(o => o.value);
        if (await act('POST', 'questions', body, 'Question added — it is live now')) {
          question.value = ''; answer.value = ''; options.forEach(o => { o.value = ''; }); onAdded();
        }
      } }, 'Add question'))));
}

/* ---------- activity ---------- */
function viewActivity(main) {
  live(async () => {
    const data = await api('GET', 'events').catch(() => null);
    if (!data || state.view !== 'activity') return;
    main.replaceChildren(pageHead('Activity', 'Logins, matches, chat and admin actions since the last restart'),
      h('div', { class: 'card' }, eventList(data.events)));
  }, 3000);
}

/* ---------- settings ---------- */
async function viewSettings(main) {
  const data = await api('GET', 'settings').catch(() => null);
  if (!data) return;
  const s = data.settings;
  const name = h('input', { value: s.server_name, maxlength: 40 });
  const gold = h('input', { type: 'number', value: s.start_gold });
  const perRoom = h('select', {}, [2, 3].map(v => h('option', { value: v, selected: v === s.max_players_per_room ? 'selected' : null }, v + ' humans')));
  const players = h('select', {}, [3, 4].map(v => h('option', { value: v, selected: v === (s.match_players || 3) ? 'selected' : null }, v + ' players')));
  const reg = h('input', { type: 'checkbox', checked: s.registration_open !== false });
  const adminUser = h('input', { placeholder: 'admin', autocomplete: 'username' });
  const current = h('input', { type: 'password', autocomplete: 'current-password' });
  const fresh = h('input', { type: 'password', autocomplete: 'new-password', placeholder: 'at least 10 characters' });
  main.replaceChildren(pageHead('Settings', 'Changes apply immediately'),
    h('div', { class: 'grid two' },
      h('div', { class: 'card' }, h('h3', {}, 'Server'),
        h('div', { class: 'form-grid' },
          h('label', { class: 'full' }, 'Server name', name),
          h('label', {}, 'Starting gold for new players', gold),
          h('label', {}, 'Humans per friendly room', perRoom),
          h('label', {}, 'Players per match (4 needs the updated game client)', players),
          h('label', { class: 'toggle full' }, reg, 'Open registration (new usernames create accounts at login)'),
          h('div', { class: 'full' }, h('button', { class: 'btn primary', onclick: () => act('POST', 'settings', {
            server_name: name.value, start_gold: Number(gold.value), max_players_per_room: Number(perRoom.value),
            match_players: Number(players.value), registration_open: reg.checked }, 'Settings saved') }, 'Save settings')))),
      h('div', { class: 'card' }, h('h3', {}, 'Your admin login'),
        h('div', { class: 'form-grid' },
          h('label', { class: 'full' }, 'Username', adminUser),
          h('label', {}, 'Current password', current),
          h('label', {}, 'New password', fresh),
          h('div', { class: 'full' }, h('button', { class: 'btn primary', onclick: async () => {
            if (await act('POST', 'password', { username: adminUser.value, current: current.value, new: fresh.value }, 'Admin login updated')) {
              current.value = ''; fresh.value = '';
            }
          } }, 'Update login'))))));
}

/* ---------- boot ---------- */
(async () => {
  try {
    const me = await api('GET', 'me');
    state.csrf = me.csrf;
    showApp();
  } catch (err) { showLogin(); }
})();
