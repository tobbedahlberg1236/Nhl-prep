"""
Laddar ner NHL-Excel-filen från Google Drive via publik delad länk.
Används av GitHub Actions. Kräver inga credentials.

Förutsätter att filen är delad med "Anyone with the link" i Google Drive.
"""

import os
import sys

import gdown

FILE_ID = "1Po_vBorFX6khXFmlkbhh5S4hAnBvQKBN"
OUTPUT = "data/nhl.xlsx"

os.makedirs("data", exist_ok=True)

url = f"https://drive.google.com/uc?id={FILE_ID}"
result = gdown.download(url, OUTPUT, quiet=False)

if not result or not os.path.exists(OUTPUT):
    print("FEL: Nedladdningen misslyckades.", file=sys.stderr)
    sys.exit(1)

size_kb = os.path.getsize(OUTPUT) // 1024
print(f"OK: {OUTPUT} ({size_kb} kB)")
