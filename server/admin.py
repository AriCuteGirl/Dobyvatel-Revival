"""Admin dashboard: the /admin web UI and its JSON API, served by the game server.

`handle()` receives the live server module, so it sees the same sessions,
rooms and match engine that the phones are talking to.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from collections import deque
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlsplit

UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'admin_ui')
STATIC = {'/admin': ('index.html', 'text/html; charset=utf-8'),
          '/admin/': ('index.html', 'text/html; charset=utf-8'),
          '/admin/app.js': ('app.js', 'text/javascript; charset=utf-8'),
          '/admin/style.css': ('style.css', 'text/css; charset=utf-8')}
COOKIE = 'dv_admin'
SESSION_TTL = 12 * 3600
LOGIN_WINDOW, LOGIN_LIMIT = 300, 5
PBKDF2_ROUNDS = 240_000
STARTED = time.time()

events: deque[dict[str, object]] = deque(maxlen=400)
_admin_sessions: dict[str, dict[str, object]] = {}
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()

STATE_NAMES = {11: 'Příprava', 1: 'Výběr hradů', 2: 'Rozšiřování', 3: 'Volná území',
               4: 'Válka', 5: 'Rozstřel', 15: 'Konec', 16: 'Výsledky'}
USER_FIELDS = {'gold': (0, 10_000_000), 'xp': (0, 10_000_000), 'level': (1, 200),
               'energy': (0, 9999), 'lives': (0, 9999), 'powerups': (0, 9999),
               'castle_level': (1, 7)}
SETTINGS_SCHEMA = {'server_name': str, 'start_gold': int, 'max_players_per_room': int,
                   'match_players': int, 'registration_open': bool}


def log_event(kind: str, text: str) -> None:
    events.append({'t': int(time.time()), 'kind': kind, 'text': text})


# --- credentials -----------------------------------------------------------

def _admin_file(S) -> str:
    return os.path.join(S.DATA_DIR, 'admin.json')


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac('sha256', password.encode(), salt, PBKDF2_ROUNDS).hex()


def _write_private(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, path)


def _set_admin(S, username: str, password: str) -> None:
    salt = secrets.token_bytes(16)
    _write_private(_admin_file(S), json.dumps(
        {'username': username, 'salt': salt.hex(), 'hash': _hash(password, salt)}))


def ensure_admin(S) -> None:
    """Create the admin account on first start; the password goes to a 0600 file."""
    if os.path.exists(_admin_file(S)):
        return
    password = secrets.token_urlsafe(12)
    _set_admin(S, 'admin', password)
    path = os.path.join(S.DATA_DIR, 'admin_initial_password.txt')
    _write_private(path, f'username: admin\npassword: {password}\n')
    print(f'ADMIN initial credentials written to {path}', flush=True)


def _check_admin(S, username: str, password: str) -> bool:
    try:
        with open(_admin_file(S), encoding='utf-8') as fh:
            record = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return False
    digest = _hash(password, bytes.fromhex(record['salt']))
    return (hmac.compare_digest(digest, record['hash']) and
            hmac.compare_digest(username.strip().casefold(),
                                str(record.get('username', 'admin')).casefold()))


# --- HTTP plumbing -----------------------------------------------------------

def _send(handler, status: int, body: bytes, content_type: str,
          headers: dict[str, str] | None = None) -> None:
    handler.send_response(status)
    handler.send_header('Content-Type', content_type)
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('X-Frame-Options', 'DENY')
    handler.send_header('Referrer-Policy', 'no-referrer')
    handler.send_header('Content-Security-Policy',
                        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
    for key, value in (headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(body)


def _json(handler, status: int, value: object, headers: dict[str, str] | None = None) -> None:
    _send(handler, status, json.dumps(value, ensure_ascii=False).encode('utf-8'),
          'application/json; charset=utf-8', headers)


def _session(handler) -> dict[str, object] | None:
    jar = SimpleCookie(handler.headers.get('Cookie', ''))
    token = jar[COOKIE].value if COOKIE in jar else ''
    with _lock:
        session = _admin_sessions.get(token)
        if session and float(session['expires']) > time.time():
            return session
        _admin_sessions.pop(token, None)
    return None


def _client_ip(handler) -> str:
    return str(handler.client_address[0])


# Headers a reverse proxy / Cloudflare Tunnel adds. The dashboard is meant for
# the home network and ZeroTier only, so anything that arrives through the
# public domain is refused outright (cloudflared connects from localhost, so the
# socket address alone cannot tell).
PROXY_HEADERS = ('CF-Connecting-IP', 'CF-Ray', 'X-Forwarded-For', 'X-Forwarded-Proto')


def from_public_proxy(handler) -> bool:
    return any(handler.headers.get(name) for name in PROXY_HEADERS)


def handle(handler, method: str, raw: bytes, S) -> None:
    path = urlsplit(handler.path).path
    if from_public_proxy(handler):
        handler.send_error(404)
        return
    if method == 'GET' and path in STATIC:
        name, content_type = STATIC[path]
        try:
            with open(os.path.join(UI_DIR, name), 'rb') as fh:
                _send(handler, 200, fh.read(), content_type)
        except OSError:
            handler.send_error(404)
        return
    if not path.startswith('/admin/api/'):
        handler.send_error(404)
        return
    route = path[len('/admin/api/'):].strip('/')
    try:
        body = json.loads(raw.decode('utf-8')) if raw else {}
        if not isinstance(body, dict):
            raise ValueError('JSON object expected')
    except (UnicodeDecodeError, ValueError):
        _json(handler, 400, {'error': 'Invalid JSON'})
        return
    if route == 'login' and method == 'POST':
        _login(handler, body, S)
        return
    session = _session(handler)
    if not session:
        _json(handler, 401, {'error': 'Not signed in'})
        return
    if method == 'POST' and not hmac.compare_digest(
            handler.headers.get('X-Admin-CSRF', ''), str(session['csrf'])):
        _json(handler, 403, {'error': 'Bad CSRF token'})
        return
    query = {k: v[-1] for k, v in parse_qs(urlsplit(handler.path).query).items()}
    try:
        status, value = _route(handler, method, route, body, query, session, S)
    except ApiError as exc:
        status, value = exc.status, {'error': str(exc)}
    _json(handler, status, value)


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _login(handler, body: dict, S) -> None:
    ip = _client_ip(handler)
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(ip, []) if now - t < LOGIN_WINDOW]
        _failures[ip] = recent
        if len(recent) >= LOGIN_LIMIT:
            _json(handler, 429, {'error': 'Too many attempts, wait a few minutes'})
            return
    if not _check_admin(S, str(body.get('username', '')), str(body.get('password', ''))):
        with _lock:
            _failures.setdefault(ip, []).append(now)
        log_event('admin', f'Failed admin login from {ip}')
        _json(handler, 401, {'error': 'Wrong username or password'})
        return
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    with _lock:
        _failures.pop(ip, None)
        _admin_sessions[token] = {'expires': now + SESSION_TTL, 'csrf': csrf}
    log_event('admin', f'Admin signed in from {ip}')
    _json(handler, 200, {'csrf': csrf}, {
        'Set-Cookie': f'{COOKIE}={token}; Path=/admin; HttpOnly; SameSite=Strict; '
                      f'Max-Age={SESSION_TTL}'})


# --- routing -----------------------------------------------------------------

def _route(handler, method, route, body, query, session, S):
    parts = route.split('/')
    if route == 'me' and method == 'GET':
        return 200, {'csrf': session['csrf']}
    if route == 'logout' and method == 'POST':
        jar = SimpleCookie(handler.headers.get('Cookie', ''))
        with _lock:
            _admin_sessions.pop(jar[COOKIE].value if COOKIE in jar else '', None)
        return 200, {'ok': True}
    if route == 'password' and method == 'POST':
        return _change_password(body, S)
    if route == 'overview' and method == 'GET':
        return 200, _overview(S)
    if route == 'users' and method == 'GET':
        return 200, {'users': _users(S, query.get('q', ''))}
    if route == 'users' and method == 'POST':
        return _create_user(body, S)
    if len(parts) >= 2 and parts[0] == 'users' and method == 'POST':
        return _user_action(parts[1], parts[2] if len(parts) > 2 else 'update', body, S)
    if route == 'matches' and method == 'GET':
        return 200, {'matches': _matches(S)}
    if len(parts) == 2 and parts[0] == 'matches' and method == 'GET':
        return 200, _match_detail(_find_room(S, parts[1]), S)
    if len(parts) == 3 and parts[0] == 'matches' and parts[2] == 'action' and method == 'POST':
        return _match_action(parts[1], body, S)
    if route == 'settings' and method == 'GET':
        return 200, {'settings': {k: S._settings().get(k) for k in SETTINGS_SCHEMA}}
    if route == 'settings' and method == 'POST':
        return _save_settings(body, S)
    if route == 'questions' and method == 'GET':
        return 200, _questions(S, query)
    if route == 'questions' and method == 'POST':
        return _add_question(body, S)
    if len(parts) == 3 and parts[0] == 'questions' and method == 'POST':
        return _question_action(parts[1], parts[2], S)
    if route == 'events' and method == 'GET':
        return 200, {'events': list(events)[-200:][::-1]}
    raise ApiError('Unknown endpoint', 404)


def _change_password(body, S):
    current, new = str(body.get('current', '')), str(body.get('new', ''))
    username = str(body.get('username', '')).strip() or 'admin'
    with open(_admin_file(S), encoding='utf-8') as fh:
        old_name = json.load(fh).get('username', 'admin')
    if not _check_admin(S, old_name, current):
        raise ApiError('Current password is wrong', 403)
    if len(new) < 10:
        raise ApiError('New password must be at least 10 characters')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{3,24}', username):
        raise ApiError('Username: 3-24 letters, numbers, dot, dash or underscore')
    _set_admin(S, username, new)
    initial = os.path.join(S.DATA_DIR, 'admin_initial_password.txt')
    if os.path.exists(initial):
        os.remove(initial)
    log_event('admin', 'Admin credentials changed')
    return 200, {'ok': True}


# --- overview ----------------------------------------------------------------

def _system() -> dict[str, object]:
    info: dict[str, object] = {}
    try:
        with open('/proc/loadavg') as fh:
            info['load'] = float(fh.read().split()[0])
    except OSError:
        pass
    try:
        mem = {}
        with open('/proc/meminfo') as fh:
            for line in fh:
                key, value = line.split(':', 1)
                mem[key] = int(value.split()[0])
        info['mem_total_mb'] = mem['MemTotal'] // 1024
        info['mem_free_mb'] = mem['MemAvailable'] // 1024
    except (OSError, KeyError, ValueError):
        pass
    try:
        with open('/sys/class/thermal/thermal_zone0/temp') as fh:
            info['temp_c'] = round(int(fh.read()) / 1000, 1)
    except (OSError, ValueError):
        pass
    try:
        import resource
        info['server_mb'] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except (ImportError, ValueError):
        pass
    return info


def _online(S) -> list[dict[str, object]]:
    rooms = {id(room): _room_key(room) for room in _all_rooms(S)}
    out = []
    for cid, session in list(S.sessions.items()):
        room = S._active_game_room(cid)
        out.append({'cid': cid[:8], 'user_id': session.get('user_id'),
                    'name': session.get('name'), 'screen': session.get('screen'),
                    'match': rooms.get(id(room), '') if room else ''})
    return out


def _overview(S):
    db = S._load_accounts()
    with S.friendly_lock:
        matches = _matches(S)
        online = _online(S)
    return {'uptime': int(time.time() - STARTED), 'accounts': len(db.get('accounts', {})),
            'online': online, 'matches': matches, 'system': _system(),
            'events': list(events)[-40:][::-1],
            'questions': len(S._question_bank())}


# --- users -------------------------------------------------------------------

def _public_user(account: dict, online_ids: set[str]) -> dict[str, object]:
    return {
        'id': account.get('id'), 'username': account.get('username'),
        'display': account.get('display_name') or '',
        'role': account.get('role', 'member'), 'gold': int(account.get('gold', 0)),
        'xp': int(account.get('xp', 0)), 'level': int(account.get('level', 1)),
        'energy': int(account.get('energy', 0)), 'lives': int(account.get('lives', 0)),
        'powerups': min((int(v) for v in account['helps'][:7]), default=0)
        if isinstance(account.get('helps'), list) else int(account.get('powerups', 0)),
        'castle_level': int(account.get('castle_level', 1)),
        'games': int(account.get('game_count', 0)), 'banned': bool(account.get('banned')),
        'created': int(account.get('created_at', 0)), 'last_login': int(account.get('last_login', 0)),
        'friend_code': account.get('friend_code', ''),
        'online': str(account.get('id')) in online_ids,
    }


def _users(S, q: str):
    online_ids = {str(s.get('user_id')) for s in S.sessions.values()}
    accounts = S._load_accounts().get('accounts', {})
    q = q.strip().casefold()
    users = [_public_user(a, online_ids) for a in accounts.values()
             if isinstance(a, dict) and (not q or q in str(a.get('username', '')).casefold()
                                         or q == str(a.get('id')))]
    return sorted(users, key=lambda u: int(u['id'] or 0))


def _create_user(body, S):
    username = str(body.get('username', '')).strip()
    password = str(body.get('password', ''))
    if not re.fullmatch(r'[A-Za-z0-9 _.-]{3,24}', username):
        raise ApiError('Username must be 3-24 letters, numbers, spaces, dots, dashes or underscores')
    if not 4 <= len(password) <= 128:
        raise ApiError('Password must be 4-128 characters')
    with S.account_lock:
        db = S._load_accounts()
        S._ensure_friend_fields(db)
        if username.casefold() in db.setdefault('accounts', {}):
            raise ApiError('That username is taken')
        account = S._new_account(db, username, password)
        S._save_accounts(db)
    log_event('admin', f'Admin created player {username}')
    return 200, {'user': _public_user(account, set())}


def _kick_user(S, user_id: str) -> int:
    kicked = 0
    with S.friendly_lock:
        for cid in [c for c, s in S.sessions.items() if str(s.get('user_id')) == user_id]:
            room = S._active_game_room(cid)
            if room:
                S._game_leave(room, cid)
            else:
                S._friendly_detach(cid)
            S.sessions.pop(cid, None)
            kicked += 1
    return kicked


def _user_action(user_id: str, action: str, body, S):
    with S.account_lock:
        db = S._load_accounts()
        accounts = db.get('accounts', {})
        key = next((k for k, a in accounts.items() if str(a.get('id')) == user_id), None)
        if key is None:
            raise ApiError('Unknown player', 404)
        account = accounts[key]
        name = account.get('username')
        if action == 'update':
            for field, (lo, hi) in USER_FIELDS.items():
                if field in body:
                    try:
                        value = int(body[field])
                    except (TypeError, ValueError):
                        raise ApiError(f'{field} must be a number')
                    if not lo <= value <= hi:
                        raise ApiError(f'{field} must be {lo}..{hi}')
                    account[field] = value
                    if field == 'powerups':
                        # The game keeps one count per help type; set them all.
                        account['helps'] = [value] * 12
            if 'role' in body:
                if body['role'] not in ('member', 'admin', 'puppy'):
                    raise ApiError('Role must be member, admin or puppy')
                account['role'] = body['role']
            if 'display' in body:
                display = str(body['display']).strip()
                if len(display) > 32:
                    raise ApiError('Display name: at most 32 characters')
                account['display_name'] = display
            if 'banned' in body:
                account['banned'] = bool(body['banned'])
            S._save_accounts(db)
            changed = ', '.join(k for k in body)
            log_event('admin', f'Admin edited {name}: {changed}')
        elif action == 'password':
            password = str(body.get('password', ''))
            if not 4 <= len(password) <= 128:
                raise ApiError('Password must be 4-128 characters')
            account['salt'], account['password_hash'] = S._password_record(password)
            account['guest'] = False
            S._save_accounts(db)
            log_event('admin', f'Admin reset the password of {name}')
        elif action == 'delete':
            backup = os.path.join(S.DATA_DIR, f'deleted-player-{user_id}-{int(time.time())}.json')
            _write_private(backup, json.dumps(account, ensure_ascii=False, indent=2))
            accounts.pop(key)
            S._save_accounts(db)
            log_event('admin', f'Admin deleted player {name} (backup kept)')
        elif action != 'kick':
            raise ApiError('Unknown action', 404)
    if action in ('kick', 'delete') or (action == 'update' and body.get('banned')):
        _kick_user(S, user_id)
        if action == 'kick':
            log_event('admin', f'Admin kicked {name}')
    if action != 'delete':
        _refresh_profile(S, user_id)
    return 200, {'ok': True}


def _refresh_profile(S, user_id: str) -> None:
    """Push edited gold/energy/XP to a connected phone on its next poll."""
    for session in list(S.sessions.values()):
        if str(session.get('user_id')) == user_id:
            session['season_reward'] = '1'


# --- matches -----------------------------------------------------------------

def _all_rooms(S) -> list[dict]:
    rooms = list(S.friendly_rooms.values())
    for session in list(S.sessions.values()):
        solo = session.get('solo_room')
        if isinstance(solo, dict) and all(solo is not room for room in rooms):
            rooms.append(solo)
    return rooms


def _room_key(room: dict) -> str:
    return str(room.setdefault('admin_key', secrets.token_hex(4)))


def _find_room(S, key: str) -> dict:
    with S.friendly_lock:
        for room in _all_rooms(S):
            if _room_key(room) == key:
                return room
    raise ApiError('That match is over', 404)


def _slot_name(S, slot: dict, index: int) -> tuple[str, bool]:
    cid = str(slot.get('cid', ''))
    if cid in S.sessions:
        return str(S.sessions[cid].get('name')), True
    return {'code': 'Čeká na hráče (kód)', 'invite': f"Pozvánka: {slot.get('name', '')}",
            'open': 'Volné místo'}.get(str(slot.get('kind')), f'Robot {index}'), False


def _matches(S) -> list[dict[str, object]]:
    out = []
    for room in _all_rooms(S):
        game = room.get('game') if room.get('started') else None
        players = []
        for index, slot in enumerate(room.get('slots', []), 1):
            name, human = _slot_name(S, slot, index)
            points = game['players'][index]['points'] if game else 0
            players.append({'slot': index, 'name': name, 'human': human, 'points': points})
        out.append({
            'key': _room_key(room), 'kind': 'solo' if room.get('solo') else 'friendly',
            'code': room.get('code', ''), 'started': bool(room.get('started')),
            'rule': 'Dlouhá kampaň' if S._room_rule(room) == 0 else 'Bleskový útok',
            'state': STATE_NAMES.get(game['state'], str(game['state'])) if game else 'Čekárna',
            'round': game['round'] if game else 0, 'players': players,
        })
    return out


def _match_detail(room: dict, S) -> dict[str, object]:
    with S.friendly_lock:
        game = room.get('game') if room.get('started') else None
        summary = next(m for m in _matches(S) if m['key'] == _room_key(room))
        if not game:
            return {'match': summary, 'chat': room.get('chat', [])[-50:]}
        players = []
        for index, slot in enumerate(room.get('slots', []), 1):
            p = game['players'][index]
            name, human = _slot_name(S, slot, index)
            players.append({
                'slot': index, 'name': name, 'human': human, 'points': p['points'],
                'base': p['base'], 'towers': max(0, 3 - p['basestate']), 'passive': p['passive'],
                'waiting_for': p['cmd'], 'answer': p['answer'], 'tip': p['tip'],
                'selection': max(0, p['selection']),
            })
        question = None
        if game.get('last_question') == 'mc' and game.get('mc_question'):
            mc = game['mc_question']
            question = {'type': 'mc', 'text': mc['question'], 'options': mc['options'],
                        'answer': mc['options'][game['mc_good'] - 1]}
        elif game.get('last_question') == 'tip' and game.get('question'):
            question = {'type': 'tip', 'text': game['question']['question'],
                        'answer': game['question']['answer']}
        humans = set(S._friendly_humans(room))
        return {
            'match': summary, 'players': players,
            'phase': game['phase'], 'state_id': game['state'],
            'offender': game['offender'], 'defender': game['defender'],
            'areas': [{'n': n, 'owner': a['owner'], 'value': a['value'], 'base': a['base'],
                       'fortress': a['fortress']} for n, a in enumerate(game['areas'][1:], 1)],
            'neighbours': S.CZ_NEIGHBOURS, 'question': question,
            'ready': f"{len(game['ready'] & humans)}/{len(humans)}",
            'chat': room.get('chat', [])[-50:],
        }


def _int(body, key, lo, hi) -> int:
    try:
        value = int(body.get(key))
    except (TypeError, ValueError):
        raise ApiError(f'{key} must be a number')
    if not lo <= value <= hi:
        raise ApiError(f'{key} must be {lo}..{hi}')
    return value


def _match_action(key: str, body, S):
    room = _find_room(S, key)
    action = str(body.get('action', ''))
    with S.friendly_lock:
        if action == 'chat':
            slot = _int(body, 'slot', 1, int((room.get('game') or {}).get('n', 3)))
            text = str(body.get('text', '')).strip()[:200]
            if not text:
                raise ApiError('Message is empty')
            S._room_chat(room, slot, text, by_admin=True)
            return 200, {'ok': True}
        if action == 'close':
            for cid in list(S._friendly_members(room)):
                if room.get('started'):
                    S._game_leave(room, cid)
                else:
                    S._friendly_detach(cid)
            S.friendly_rooms.pop(str(room.get('id')), None)
            log_event('admin', 'Admin closed a match')
            return 200, {'ok': True}
        game = room.get('game') if room.get('started') else None
        if not game:
            raise ApiError('The match has not started yet')
        players, areas = game['players'], game['areas']
        if action == 'points':
            slot = _int(body, 'slot', 1, int((room.get('game') or {}).get('n', 3)))
            players[slot]['points'] = max(0, players[slot]['points'] + _int(body, 'amount', -100_000, 100_000))
        elif action == 'area':
            n = _int(body, 'area', 1, S.MAP_AREA_COUNT)
            owner = _int(body, 'owner', 0, 3)
            area = areas[n]
            if area['base']:
                raise ApiError('Castles cannot be handed over; damage the towers instead')
            if area['owner']:
                players[area['owner']]['points'] -= area['value']
            area['owner'] = owner
            area['value'] = (area['value'] or 200) if owner else 0
            if owner:
                players[owner]['points'] += area['value']
        elif action == 'fortress':
            n = _int(body, 'area', 1, S.MAP_AREA_COUNT)
            areas[n]['fortress'] = not areas[n]['fortress']
        elif action == 'tower':
            slot = _int(body, 'slot', 1, int((room.get('game') or {}).get('n', 3)))
            delta = _int(body, 'delta', -3, 3)
            players[slot]['basestate'] = max(0, min(2, players[slot]['basestate'] + delta))
        elif action == 'eliminate':
            slot = _int(body, 'slot', 1, int((room.get('game') or {}).get('n', 3)))
            winner = max((s for s in S._slots(game) if s != slot and not players[s]['passive']),
                         key=lambda s: players[s]['points'], default=0)
            if not winner:
                raise ApiError('Nobody is left to take the land')
            S._defeat(game, winner, slot)
        elif action == 'hurry':
            for p in players[1:]:
                if p['cmd']:
                    p['cmd_due'] = 1.0
            S._game_tick(room)
        elif action == 'skip':
            game['ready_all'] = True
            S._game_handle(room)
        elif action == 'end':
            if game['state'] in (15, 16):
                raise ApiError('The match is already over')
            for p in players[1:]:
                S._clear_cmd(p)
            S._set_state(game, 15, 0, 0)
            game['ready_all'] = True
            S._game_handle(room)
        elif action == 'kick':
            slot = _int(body, 'slot', 1, int((room.get('game') or {}).get('n', 3)))
            cid = str(room['slots'][slot - 1].get('cid', ''))
            if cid not in S.sessions:
                raise ApiError('That seat is a bot')
            S._game_leave(room, cid)
        else:
            raise ApiError('Unknown action', 404)
    log_event('match', f'Admin: {action} {json.dumps({k: v for k, v in body.items() if k != "action"}, ensure_ascii=False)}')
    return 200, {'ok': True}


# --- settings ----------------------------------------------------------------

def _save_settings(body, S):
    values = {}
    for key, kind in SETTINGS_SCHEMA.items():
        if key not in body:
            continue
        value = body[key]
        if kind is bool and not isinstance(value, bool):
            raise ApiError(f'{key} must be on or off')
        if kind is int:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ApiError(f'{key} must be a whole number')
            limits = {'start_gold': (0, 10_000_000), 'max_players_per_room': (2, 3),
                      'match_players': (3, 4)}[key]
            if not limits[0] <= value <= limits[1]:
                raise ApiError(f'{key} must be {limits[0]}..{limits[1]}')
        if kind is str and not (isinstance(value, str) and 1 <= len(value.strip()) <= 40):
            raise ApiError(f'{key} must be 1-40 characters')
        values[key] = value.strip() if kind is str else value
    S._save_settings_override(values)
    log_event('admin', f'Admin changed settings: {", ".join(values)}')
    return 200, {'ok': True}


# --- questions ---------------------------------------------------------------

def _questions(S, query):
    bank = S._question_bank(include_disabled=True)
    disabled = S._disabled_questions()
    q = query.get('q', '').strip().casefold()
    kind = query.get('type', '')
    items = [x for x in bank
             if (not kind or x.get('type') == kind) and
             (not q or q in str(x.get('question', '')).casefold() or q in str(x.get('id', '')).casefold())]
    offset = max(0, int(query.get('offset', '0') or 0))
    page = items[offset:offset + 60]
    counts: dict[str, int] = {}
    for x in bank:
        counts[str(x.get('type'))] = counts.get(str(x.get('type')), 0) + 1
    return {'total': len(items), 'counts': counts, 'offset': offset, 'items': [
        {'id': x.get('id'), 'type': x.get('type'), 'category': x.get('category'),
         'question': x.get('question'), 'answer': x.get('answer'), 'answers': x.get('answers'),
         'custom': bool(x.get('custom')), 'disabled': str(x.get('id')) in disabled}
        for x in page]}


def _add_question(body, S):
    kind = body.get('type')
    question = str(body.get('question', '')).strip()
    if not 5 <= len(question) <= 200:
        raise ApiError('Question must be 5-200 characters')
    category = _int(body, 'category', 1, 10)
    item: dict[str, object] = {'id': f'custom-{secrets.token_hex(4)}', 'type': kind,
                               'category': category, 'difficulty': 1, 'question': question,
                               'custom': True}
    if kind == 'tip':
        try:
            item['answer'] = int(str(body.get('answer', '')).strip())
        except ValueError:
            raise ApiError('The answer must be a whole number')
    elif kind == 'mc':
        answers = [str(a).strip() for a in body.get('answers', [])]
        if len(answers) != 4 or not all(1 <= len(a) <= 60 for a in answers) or len(set(answers)) != 4:
            raise ApiError('Give four different answers, the correct one first')
        item['answers'] = answers
    else:
        raise ApiError('Type must be tip or mc')
    S._save_custom_question(item)
    log_event('admin', f'Admin added a question: {question}')
    return 200, {'ok': True, 'id': item['id']}


def _question_action(qid: str, action: str, S):
    if action in ('disable', 'enable'):
        S._set_question_disabled(qid, action == 'disable')
    elif action == 'delete':
        if not S._delete_custom_question(qid):
            raise ApiError('Only questions added here can be deleted; disable built-in ones')
    else:
        raise ApiError('Unknown action', 404)
    log_event('admin', f'Admin {action}d question {qid}')
    return 200, {'ok': True}
