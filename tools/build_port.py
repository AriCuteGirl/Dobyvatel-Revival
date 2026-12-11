#!/usr/bin/env python3
"""Build the 64-bit AIR revival client for a chosen HTTP server."""
import argparse, pathlib, shutil, subprocess, tempfile, urllib.parse, zipfile

root = pathlib.Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('original_apk', type=pathlib.Path, help='your Dobyvatel 2019.04.17 APK')
p.add_argument('output_apk', type=pathlib.Path)
p.add_argument('server_url', help='for example http://1.2.3.4:18080')
p.add_argument('--certificate', type=pathlib.Path)
p.add_argument('--password', default='dobyvatel-revival')
p.add_argument('--arch', choices=['armv8', 'x64', 'armv7', 'x86', 'all'], default='armv8',
               help='armv8 for modern phones; x64 for Waydroid on an Intel/AMD PC')
a = p.parse_args()
if not a.original_apk.is_file() or not zipfile.is_zipfile(a.original_apk): raise SystemExit('original APK not found or invalid')
u = urllib.parse.urlsplit(a.server_url)
if u.scheme != 'http' or not u.hostname or not u.port: raise SystemExit('server_url must be http://HOST:PORT')
adt = root / 'tools/air-sdk-51.4.1.2/bin/adt'
cert = a.certificate or root / 'port64/certs/release-generated.p12'
cert.parent.mkdir(parents=True, exist_ok=True)
if not cert.exists():
    subprocess.run([str(adt), '-certificate', '-cn', 'Dobyvatel Revival', '2048-RSA', str(cert), a.password], check=True)
a.output_apk.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix='dobyvatel-build-') as td:
    td = pathlib.Path(td); app = td / 'app'; shutil.copytree(root / 'port64/app', app)
    config = app / 'client/clientparams_cz.xml'
    config.write_text(f'''<?xml version="1.0" encoding="utf-8"?>\n<CONFIG>\n  <SERVER SERVERADDRESS="{u.hostname}" HTTPPORT="{u.port}" XSOCKETPORT="0"/>\n  <LANG ID="cz" JSON="app:/client/clientparams_cz.lang" />\n  <EXTDATA URIBASE="http://{u.hostname}:{u.port}/" />\n  <SETTINGS DEFAULTMAP="CZ" RELEASEVERSION="1" COMMLOG="0" SHOWFPS="0" FPS="30" NOANIMS="XXX" />\n</CONFIG>\n''', encoding='utf-8')
    subprocess.run([str(adt), '-package', '-target', 'apk-captive-runtime', '-arch', a.arch,
                    '-storetype', 'pkcs12', '-keystore', str(cert), '-storepass', a.password,
                    str(a.output_apk.resolve()), str((root / 'port64/Dobyvatel-app.xml').resolve()),
                    '-platformsdk', str((root / 'port64/android-sdk').resolve()),
                    '-C', str(app), '.'], check=True)
print(a.output_apk.resolve())
