#!/usr/bin/env python3
"""Assemble the browser version of Dobyvatel Revival into one folder.

    python3 web-revival/build_site.py OUT_DIR [--muted]

OUT_DIR gets index.html, trclient11_web.swf, ruffle/ and client/ (the app's
client folder with web-revival/overrides/ laid over it). Point the server's
DOBYVATEL_WEB_DIR at it, or deploy it as server/web on the host.
"""
from __future__ import annotations

import hashlib
import os
import time
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CLIENT = os.path.join(ROOT, 'port64', 'app', 'client')


def copy_tree(src: str, dst: str) -> int:
    count = 0
    for base, _dirs, files in os.walk(src):
        target = os.path.join(dst, os.path.relpath(base, src))
        os.makedirs(target, exist_ok=True)
        for name in files:
            shutil.copy2(os.path.join(base, name), os.path.join(target, name)); count += 1
    return count


def main() -> None:
    args = [a for a in sys.argv[1:] if a != '--muted']
    muted = '--muted' in sys.argv[1:]   # local test builds: page never plays sound
    if len(args) != 1:
        sys.exit(__doc__)
    out = os.path.abspath(args[0])
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    files = copy_tree(CLIENT, os.path.join(out, 'client'))
    overrides = copy_tree(os.path.join(HERE, 'overrides'), os.path.join(out, 'client'))
    copy_tree(os.path.join(HERE, 'ruffle'), os.path.join(out, 'ruffle'))
    copy_tree(os.path.join(HERE, 'fonts'), os.path.join(out, 'fonts'))
    # Stamp a build id into the page: assets are referenced as /web/v/<id>/...
    build = hashlib.sha1(str(time.time()).encode()).hexdigest()[:10]
    page = open(os.path.join(HERE, 'index.html'), encoding='utf-8').read().replace('__BUILD__', build)
    page = page.replace('__MUTED__', '1' if muted else '0')
    with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as fh:
        fh.write(page)
    shutil.copy2(os.path.join(HERE, 'build', 'trclient11_web.swf'), out)
    # Source maps and licences are not needed at runtime but are small; keep licences.
    for junk in ('ruffle.js.map',):
        path = os.path.join(out, 'ruffle', junk)
        if os.path.exists(path):
            os.remove(path)
    print(f'{out}: {files} client files, {overrides} overrides')


if __name__ == '__main__':
    main()
