#!/usr/bin/env python3
"""Krypterar NHL-sidan för publicering med lösenord.
  python3 -I encrypt.py app  <index.html> <lösenordsfil> <ut/app.enc>
  python3 -I encrypt.py news <news.json>  <lösenordsfil> <ut/news.enc>
AES-256-GCM, nyckel via PBKDF2-SHA256 (310 000 varv). Dekrypteras i webbläsaren av index.html (skalet)."""
import sys, os, json, base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes

ITER = 310000
kind, src, pwfile, out = sys.argv[1:5]
pw = open(pwfile, encoding="utf-8").read().strip()
data = open(src, encoding="utf-8").read()
if kind == "app":
    data = data.replace('<script src="news.js"></script>', '<!--NEWS-->')
    assert '<!--NEWS-->' in data, "hittade inte news.js-raden i index.html"
elif kind == "news":
    json.loads(data)  # måste vara giltig JSON
else:
    sys.exit("okänd typ")
salt, iv = os.urandom(16), os.urandom(12)
key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(pw.encode())
ct = AESGCM(key).encrypt(iv, data.encode("utf-8"), None)
b = lambda x: base64.b64encode(x).decode()
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
json.dump({"v": 1, "iter": ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}, open(out, "w"))
print(f"OK: {kind} krypterad → {out} ({len(ct)//1024} kB)")
