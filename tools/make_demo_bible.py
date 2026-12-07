"""Download the public-domain World English Bible and import it, so you can try
Umurongo before you have a Kinyarwanda Bible file (or use it as a second,
English translation under the Kinyarwanda text).

    python tools/make_demo_bible.py            # as the main Bible (demo)
    python tools/make_demo_bible.py --secondary
"""
import csv
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://raw.githubusercontent.com/BibleNLP/ebible/main"
tmp = Path(tempfile.mkdtemp())
vref = urllib.request.urlopen(f"{BASE}/metadata/vref.txt").read().decode().splitlines()
text = urllib.request.urlopen(f"{BASE}/corpus/eng-engwebp.txt").read().decode().splitlines()
out = tmp / "web.csv"
with open(out, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["book", "chapter", "verse", "text"])
    for ref, line in zip(vref, text):
        if line.strip() and line.strip() != "<range>":
            book, cv = ref.split(" ")
            c, v = cv.split(":")
            w.writerow([book, c, v, line.strip()])
flag = ["--secondary"] if "--secondary" in sys.argv else []
subprocess.check_call([sys.executable, "-m", "umurongo", "import", str(out), "--name", "World English Bible",
                       "--license", "Public domain", "--out", str(ROOT / "data/bibles/web-english.db"), *flag], cwd=ROOT)
