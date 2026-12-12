"""Browser version of Dobyvatel Revival: serves the Ruffle page, the web launcher
and the game client files under /web/.

Layout of WEB_DIR (default: <server>/web):
    index.html, trclient11_web.swf, ruffle/...   the page and the launcher
    client/...                                   copy of the app's client folder
                                                 (clientparams, lang, assets)

The game's own config (clientparams_cz.xml) is generated per request, so the
browser always talks back to the address it loaded the page from.
"""
from __future__ import annotations

import mimetypes
import os
import re
import shutil
import xml.etree.ElementTree as ET
from urllib.parse import unquote

WEB_DIR = os.environ.get('DOBYVATEL_WEB_DIR',
                         os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web'))
TYPES = {'.swf': 'application/x-shockwave-flash', '.wasm': 'application/wasm',
         '.js': 'text/javascript; charset=utf-8', '.map': 'application/json',
         '.json': 'application/json; charset=utf-8', '.lang': 'application/json; charset=utf-8',
         '.xml': 'application/xml; charset=utf-8', '.html': 'text/html; charset=utf-8',
         '.css': 'text/css; charset=utf-8', '.mp3': 'audio/mpeg', '.png': 'image/png',
         '.jpg': 'image/jpeg', '.svg': 'image/svg+xml'}
HOST_RE = re.compile(r'^[A-Za-z0-9.-]+(:[0-9]{1,5})?$|^\[[0-9A-Fa-f:]+\](:[0-9]{1,5})?$')


def _origin(handler) -> tuple[str, str, str]:
    """Scheme, host and port the browser used to reach us.

    Behind an HTTPS reverse proxy (Caddy for the public domain) the Host header
    has no port and X-Forwarded-Proto says https; the game builds its server
    URL from the page's scheme, so it must be told port 443 then."""
    scheme = handler.headers.get('X-Forwarded-Proto', 'http').split(',')[0].strip().lower()
    if scheme not in ('http', 'https'):
        scheme = 'http'
    host = handler.headers.get('Host', '')
    if not HOST_RE.match(host):
        host = '%s:%d' % handler.server.server_address[:2]
    match = re.match(r'^(\[[^\]]+\]|[^:]+)(?::(\d+))?$', host)
    name, port = match.group(1), match.group(2)
    return scheme, name, port or ('443' if scheme == 'https' else '80')


def _client_config(handler) -> bytes:
    scheme, name, port = _origin(handler)
    origin = f'{scheme}://{name}:{port}'
    path = os.path.join(WEB_DIR, 'client', 'clientparams_cz.xml')
    root = ET.parse(path).getroot()
    server = root.find('SERVER'); lang = root.find('LANG'); ext = root.find('EXTDATA')
    if server is not None:
        server.set('SERVERADDRESS', name); server.set('HTTPPORT', port)
    if lang is not None:
        lang.set('JSON', origin + '/web/client/clientparams_cz.lang')
    if ext is not None:
        ext.set('URIBASE', origin + '/')
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding='utf-8')


def _send(handler, status: int, ctype: str, data: bytes, cache: str = 'no-cache') -> None:
    handler.send_response(status)
    handler.send_header('Content-Type', ctype)
    handler.send_header('Content-Length', str(len(data)))
    handler.send_header('Cache-Control', cache)
    handler.end_headers()
    handler.wfile.write(data)


def handle(handler, path: str) -> None:
    """GET /web and everything below it."""
    if path in ('/web', '/web/'):
        path = '/web/index.html'
    # /web/v/<build>/... is the same tree under a per-deploy name (cache busting).
    versioned = re.match(r'^/web/v/[A-Za-z0-9]{1,32}(/.*)$', path)
    if versioned:
        path = '/web' + versioned.group(1)
    if path == '/web/client/clientparams_cz.xml':
        try:
            _send(handler, 200, TYPES['.xml'], _client_config(handler))
        except (OSError, ET.ParseError):
            handler.send_error(404)
        return
    relative = unquote(path[len('/web/'):])
    # normpath collapses any "..", so the result must stay under WEB_DIR; symlinks
    # placed inside WEB_DIR by whoever deploys it are followed on purpose.
    root = os.path.normpath(os.path.abspath(WEB_DIR))
    full = os.path.normpath(os.path.join(root, relative))
    if (full.startswith(root + os.sep) and not os.path.isfile(full)
            and re.fullmatch(r'[A-Za-z0-9_]+\.swf', relative)):
        # Modules import shared libraries (fonts.swf) by bare file name, which
        # the browser resolves against the page; they live with the modules.
        full = os.path.join(root, 'client', 'assets', 'modules', relative)
    if not full.startswith(root + os.sep) or not os.path.isfile(full):
        handler.send_error(404); return
    ext = os.path.splitext(full)[1].lower()
    ctype = TYPES.get(ext) or mimetypes.guess_type(full)[0] or 'application/octet-stream'
    # Browsers keep the files but revalidate each time, so a redeploy (patched
    # modules) takes effect on the next load while unchanged files cost a 304.
    stat = os.stat(full)
    etag = f'"{stat.st_size:x}-{int(stat.st_mtime):x}"'
    if handler.headers.get('If-None-Match') == etag:
        handler.send_response(304); handler.send_header('ETag', etag); handler.end_headers()
        return
    size = stat.st_size
    handler.send_response(200)
    handler.send_header('Content-Type', ctype)
    handler.send_header('Content-Length', str(size))
    handler.send_header('Cache-Control', 'no-cache')
    handler.send_header('ETag', etag)
    handler.end_headers()
    with open(full, 'rb') as fh:
        shutil.copyfileobj(fh, handler.wfile, 256 * 1024)
