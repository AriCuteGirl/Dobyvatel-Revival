#!/usr/bin/env python3
"""Create a signed Dobyvatel revival APK from the user's own legacy APK.

Only clientparams_cz.xml is changed: it selects a revival host, disables the
unused legacy TCP socket, and points external JSON requests at the same host.
HTTPS must terminate with a certificate valid for --host.
"""
import argparse, pathlib, shutil, subprocess, tempfile, zipfile
p=argparse.ArgumentParser(); p.add_argument('apk', type=pathlib.Path); p.add_argument('--host', required=True); p.add_argument('--out', type=pathlib.Path, default=pathlib.Path('dist/Dobyvatel-Revival.apk')); a=p.parse_args()
if not a.apk.is_file(): raise SystemExit(f'missing APK: {a.apk}')
a.out.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as td:
    work=pathlib.Path(td); unsigned=work/'unsigned.apk'; aligned=work/'aligned.apk'; keystore=work/'revival.keystore'
    target='assets/client/clientparams_cz.xml'
    xml=f'''<?xml version="1.0" encoding="utf-8"?>\n<CONFIG>\n  <SERVER SERVERADDRESS="{a.host}" XSOCKETPORT="0"/>\n  <LANG ID="cz" JSON="app:/client/clientparams_cz.lang"/>\n  <EXTDATA URIBASE="https://{a.host}/"/>\n  <SETTINGS DEFAULTMAP="CZ" RELEASEVERSION="1" COMMLOG="1" SHOWFPS="0" FPS="30" NOANIMS="XXX"/>\n</CONFIG>\n'''
    # Rebuild rather than append: APK asset readers need exactly one config entry.
    with zipfile.ZipFile(a.apk, 'r') as src, zipfile.ZipFile(unsigned, 'w', zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename != target: dst.writestr(item, src.read(item.filename))
        dst.writestr(target, xml)
    subprocess.run(['zipalign','-f','-p','4',str(unsigned),str(aligned)],check=True)
    subprocess.run(['keytool','-genkeypair','-keystore',str(keystore),'-storepass','revival','-keypass','revival','-alias','revival','-dname','CN=Dobyvatel Revival','-keyalg','RSA','-validity','3650','-noprompt'],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(['apksigner','sign','--ks',str(keystore),'--ks-pass','pass:revival','--key-pass','pass:revival','--out',str(a.out),str(aligned)],check=True)
subprocess.run(['apksigner','verify','--verbose',str(a.out)],check=True)
print(a.out.resolve())
