"""
Laddar ner NHL-Excel-filen från Google Drive med ett service account.
Används av GitHub Actions.

Kräver miljövariabel: GOOGLE_CREDENTIALS_JSON (service account JSON som sträng)
Skriver till: data/nhl.xlsx
"""

import io
import json
import os
import sys

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

FILE_ID = "1Po_vBorFX6khXFmlkbhh5S4hAnBvQKBN"
OUTPUT = "data/nhl.xlsx"

creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
if not creds_json:
    print("FEL: Miljövariabeln GOOGLE_CREDENTIALS_JSON saknas.", file=sys.stderr)
    sys.exit(1)

credentials = service_account.Credentials.from_service_account_info(
    json.loads(creds_json),
    scopes=["https://www.googleapis.com/auth/drive.readonly"],
)

service = build("drive", "v3", credentials=credentials)

request = service.files().get_media(fileId=FILE_ID)
buf = io.BytesIO()
downloader = MediaIoBaseDownload(buf, request)

done = False
while not done:
    _, done = downloader.next_chunk()

os.makedirs("data", exist_ok=True)
with open(OUTPUT, "wb") as f:
    f.write(buf.getvalue())

print(f"OK: {OUTPUT} ({len(buf.getvalue()) // 1024} kB)")
