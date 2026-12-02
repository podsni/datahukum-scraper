#!/usr/bin/env python3
"""Download semua halaman peraturan DataHukum (datahukum.com) — paralel, sopan.

Sumber URL (union):
  - index_direktori.json : 993 URL unik dari direktori search/index.php
  - links_search.txt     : 981 link (grep, sebagian terlewat karena karakter khusus)
  - links_sitemap.txt    : 366 link dari sitemap.php
Total unik: ~1002 halaman.

5 worker paralel, masing-masing delay 0.2 dtk antar request, 3x retry, timeout 30 dtk.
Lanjutkan (skip) file yang sudah ada dan tercatat 200 di manifest.
"""
import json
import os
import threading
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = "https://www.datahukum.com/"
HERE = os.path.dirname(os.path.abspath(__file__))
OUTDIR = os.path.join(HERE, "pages")
os.makedirs(OUTDIR, exist_ok=True)

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
WORKERS = 5

urls = set()
for fn in ("links_search.txt", "links_sitemap.txt"):
    p = os.path.join(HERE, fn)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                u = line.strip()
                if u:
                    urls.add(u)
idx = os.path.join(HERE, "index_direktori.json")
if os.path.exists(idx):
    with open(idx, encoding="utf-8") as f:
        for it in json.load(f):
            u = it.get("url", "").lstrip("/")
            if u:
                urls.add(u)
urls = sorted(urls)
print(f"total URL unik: {len(urls)}", flush=True)

manifest_path = os.path.join(HERE, "manifest.csv")
done = set()
if os.path.exists(manifest_path):
    with open(manifest_path, encoding="utf-8") as f:
        next(f, None)
        for line in f:
            parts = line.rstrip("\n").split(",")
            if len(parts) >= 3 and parts[2] == "200":
                done.add(parts[0])

lock = threading.Lock()
counters = {"ok": 0, "fail": 0, "skipped": 0, "n": 0}
mf = open(manifest_path, "a", encoding="utf-8")
if os.path.getsize(manifest_path) == 0:
    mf.write("url,filename,http_code,size_bytes\n")


def fetch(rel):
    fname = rel.replace("/", "_")
    fpath = os.path.join(OUTDIR, fname)
    if rel in done and os.path.exists(fpath) and os.path.getsize(fpath) > 0:
        with lock:
            counters["skipped"] += 1
            counters["n"] += 1
        return
    url = BASE + rel
    code, size = "", 0
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                code = r.status
                size = len(data)
                with open(fpath, "wb") as out:
                    out.write(data)
            break
        except urllib.error.HTTPError as e:
            code = e.code
            size = 0
            time.sleep(1)
        except Exception:
            code = "ERR"
            size = 0
            time.sleep(1)
    with lock:
        mf.write(f"{rel},{fname},{code},{size}\n")
        mf.flush()
        counters["n"] += 1
        if code == 200:
            counters["ok"] += 1
        else:
            counters["fail"] += 1
            print(f"  FAIL {rel} -> {code}", flush=True)
        if counters["n"] % 100 == 0:
            print(f"  {counters['n']}/{len(urls)} ok={counters['ok']} fail={counters['fail']} skipped={counters['skipped']}", flush=True)
    time.sleep(0.2)


t0 = time.time()
with ThreadPoolExecutor(max_workers=WORKERS) as ex:
    list(ex.map(fetch, urls))
mf.close()
dt = time.time() - t0
print(f"SELESAI ok={counters['ok']} fail={counters['fail']} skipped={counters['skipped']} total={len(urls)} dalam {dt/60:.1f} menit", flush=True)
