"""Convert an eBible-corpus style pair (vref.txt + one-verse-per-line text) to CSV.

Usage: python tools/vref_to_csv.py vref.txt bible.txt out.csv
Lines that are empty or "<range>" are skipped.
"""
import csv
import sys

vref, text, out = sys.argv[1:4]
with open(vref, encoding="utf-8") as fv, open(text, encoding="utf-8") as ft, \
        open(out, "w", encoding="utf-8", newline="") as fo:
    w = csv.writer(fo)
    w.writerow(["book", "chapter", "verse", "text"])
    for ref, line in zip(fv, ft):
        line = line.strip()
        if not line or line == "<range>":
            continue
        book, cv = ref.strip().split(" ")
        c, v = cv.split(":")
        w.writerow([book, c, v, line])
