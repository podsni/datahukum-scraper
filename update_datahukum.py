#!/usr/bin/env python3
"""Update data DataHukum (datahukum.com) — ambil hanya yang baru/berubah.

Cara pakai (dari folder proyek ini):
    python3 update_datahukum.py

Yang dilakukan, berurutan:
  1. Download ulang direktori (search/index.php) + sitemap.php + API
     (homepage, Tindak Lanjut Putusan MK, Kesepakatan Kamar MA, Referensi).
  2. Parse direktori baru -> index_direktori.json; deteksi URL peraturan
     yang BARU (belum pernah di-download) dan yang HILANG dari direktori.
  3. Download ulang semua halaman peraturan, tapi hanya MENULIS + PARSE
     ulang yang isinya berubah (dibandingkan lewat hash SHA-256 yang
     tersimpan di hashes.json). Halaman yang isinya sama persis dilewati.
  4. Gabungkan hasilnya ke datahukum_peraturan.json (record lama yang
     berubah diperbarui, yang baru ditambahkan, yang hilang dari direktori
     tetap tersimpan tapi ditandai di_direktori=false).
  5. Tulis ulang datahukum_ringkasan.csv + hashes.json + laporan ringkasan.

Sopan: 5 worker paralel, jeda 0,2 detik per worker, 3x retry.
Tidak butuh library tambahan — hanya Python 3.8+ (stdlib saja).

Jalankan pertama kali di folder kosong -> fungsinya sama dengan download
penuh (semua halaman dianggap baru).
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

BASE = "https://www.datahukum.com/"
PAGES = os.path.join(HERE, "pages")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
WORKERS = 5

# file pendukung yang ikut di-refresh (url -> nama file lokal)
SUPPORT_FILES = {
    "search/index.php": "search.html",
    "sitemap.php": "sitemap_php.xml",
    "api/homepage/index.php": "api_home.json",
    "api/mk-followup/": "mk_api.json",
    "sema-kamar/api/index.php": "sema_api.json",
    "Relasi/Referensi/referensi-index.json": "referensi_index.json",
}


def fetch(url, timeout=30, retries=3):
    """Download satu URL -> bytes, atau None bila gagal."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            print(f"  HTTP {e.code}: {url}")
            return None
        except Exception:
            time.sleep(1)
    print(f"  GAGAL setelah {retries}x: {url}")
    return None


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def main():
    t0 = time.time()
    os.makedirs(PAGES, exist_ok=True)
    print("=== 1. Refresh file pendukung (direktori, sitemap, API) ===")
    for rel, fn in SUPPORT_FILES.items():
        data = fetch(BASE + rel)
        if data is None:
            continue
        path = os.path.join(HERE, fn)
        old = open(path, "rb").read() if os.path.exists(path) else b""
        if sha256(data) != sha256(old):
            with open(path, "wb") as f:
                f.write(data)
            print(f"  berubah: {fn} ({len(data):,} byte)")
        else:
            print(f"  sama: {fn}")

    print("=== 2. Parse direktori baru ===")
    import parse_index
    new_index = parse_index.parse_directory(
        os.path.join(HERE, "search.html"),
        os.path.join(HERE, "index_direktori.json"))
    new_urls = {it["url"].lstrip("/") for it in new_index if it.get("url")}

    # URL sitemap (cadangan bila ada halaman yang tidak muncul di direktori)
    sitemap_urls = set()
    sm = os.path.join(HERE, "sitemap_php.xml")
    if os.path.exists(sm):
        with open(sm, encoding="utf-8", errors="ignore") as f:
            sitemap_urls = {m for m in re.findall(
                r"<loc>https://www\.datahukum\.com/([^<]+)</loc>", f.read())
                if m.startswith("peraturan/")}
    # grep semua link peraturan di halaman direktori (menangkap halaman yang
    # bukan item kategori, cth. lampiran yang hanya tertaut dari isi halaman)
    grep_urls = set()
    sh = os.path.join(HERE, "search.html")
    if os.path.exists(sh):
        with open(sh, encoding="utf-8", errors="ignore") as f:
            grep_urls = {m for m in re.findall(
                r'"/?(peraturan/[A-Za-z0-9_.\-/]+\.html)"', f.read())}
    all_urls = sorted(new_urls | sitemap_urls | grep_urls)

    old_hashes = load_json(os.path.join(HERE, "hashes.json"), {})
    old_records = load_json(os.path.join(HERE, "datahukum_peraturan.json"), [])
    # Perbaiki URL lama yang sempat tercatat salah (bug pemetaan nama file:
    # 'peraturan/english/..' pernah tertulis 'peraturan/english_..').
    fixed_urls = 0
    old_by_url = {}
    for r in old_records:
        if "url" not in r:
            continue
        u = re.sub(r"^/peraturan/english_", "/peraturan/english/", r["url"])
        if u != r["url"]:
            r["url"] = u
            fixed_urls += 1
        # dedup: bila URL yang sama muncul 2x (lama+mangled), simpan yang baru
        if u not in old_by_url:
            old_by_url[u] = r
    if fixed_urls:
        print(f"  diperbaiki {fixed_urls} URL lama yang tercatat salah")
    old_url_set = {u for u in old_by_url}
    new_url_set = {"/" + u for u in all_urls}
    print(f"  peraturan di direktori+sitemap: {len(all_urls)} "
          f"(sebelumnya {len(old_url_set)})")
    print(f"  URL baru: {len(new_url_set - old_url_set)} | "
          f"URL hilang dari direktori: {len(old_url_set - new_url_set)}")

    print("=== 3. Download halaman + deteksi perubahan (hash) ===")
    hashes = dict(old_hashes)
    changed = []   # (rel_url, filename) yang baru/berubah -> perlu parse ulang
    failed = []
    lock = threading.Lock()
    counters = {"sama": 0, "baru": 0, "berubah": 0, "gagal": 0, "n": 0}

    def check(rel):
        fname = rel.replace("/", "_")
        fpath = os.path.join(PAGES, fname)
        data = fetch(BASE + rel)
        with lock:
            counters["n"] += 1
            if data is None:
                counters["gagal"] += 1
                failed.append(rel)
                return
            h = sha256(data)
            old_h = hashes.get(rel)
            if old_h == h and os.path.exists(fpath) and os.path.getsize(fpath) > 0:
                counters["sama"] += 1
            else:
                with open(fpath, "wb") as f:
                    f.write(data)
                hashes[rel] = h
                changed.append((rel, fname))
                if old_h is None:
                    counters["baru"] += 1
                else:
                    counters["berubah"] += 1
            if counters["n"] % 200 == 0:
                print(f"  {counters['n']}/{len(all_urls)} sama={counters['sama']} "
                      f"baru={counters['baru']} berubah={counters['berubah']} "
                      f"gagal={counters['gagal']}", flush=True)
        time.sleep(0.2)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        list(ex.map(check, all_urls))
    print(f"  selesai: sama={counters['sama']} baru={counters['baru']} "
          f"berubah={counters['berubah']} gagal={counters['gagal']}")

    print("=== 4. Parse ulang halaman yang baru/berubah ===")
    import parse_pages
    # segarkan indeks yang dipakai parse_pages (kategori/status/tipe)
    parse_pages.INDEX = {it["url"].lstrip("/"): it for it in new_index}
    merged = dict(old_by_url)
    n_parsed = 0
    for rel, fname in changed:
        idx = parse_pages.INDEX.get(rel, {})
        rec = {"url": "/" + rel, "file": fname}
        rec["kategori"] = idx.get("kategori", "")
        rec["tipe"] = idx.get("tipe", "")
        rec["status"] = idx.get("status", "")
        rec["judul_direktori"] = idx.get("judul_lengkap", "")
        rec["induk_url"] = idx.get("induk_url", "")
        try:
            rec.update(parse_pages.parse_file(os.path.join(PAGES, fname)))
            n_parsed += 1
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
            print(f"  ERR parse {rel}: {e}")
        merged["/" + rel] = rec
    # status turunan (terjemahan/lampiran) + tandai yang hilang dari direktori
    records = sorted(merged.values(), key=lambda r: r["url"])
    parse_pages.infer_missing_status(records)
    for r in records:
        r["di_direktori"] = r["url"] in new_url_set

    print("=== 5. Tulis dataset + CSV + hashes ===")
    with open(os.path.join(HERE, "datahukum_peraturan.json"), "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)
    parse_pages.write_csv(records, os.path.join(HERE, "datahukum_ringkasan.csv"))
    with open(os.path.join(HERE, "hashes.json"), "w", encoding="utf-8") as f:
        json.dump(hashes, f, ensure_ascii=False, indent=1)
    # catat halaman baru di manifest.csv (dipakai parse_pages untuk
    # memetakan nama file -> URL asli; tanpanya URL subfolder seperti
    # english/ dan belanda/ akan tercatat salah)
    import csv as _csv
    mp = os.path.join(HERE, "manifest.csv")
    have = set()
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            for row in _csv.reader(f):
                if len(row) >= 2:
                    have.add(row[1])
    n_man = 0
    with open(mp, "a", encoding="utf-8") as f:
        for rel, fname in changed:
            if fname not in have:
                sz = os.path.getsize(os.path.join(PAGES, fname))
                f.write(f"{rel},{fname},200,{sz}\n")
                n_man += 1
    if n_man:
        print(f"  manifest.csv: +{n_man} entri baru")

    dt = time.time() - t0
    tot_pasal = sum(r.get("jumlah_pasal", 0) for r in records)
    tot_chars = sum(r.get("panjang_teks", 0) for r in records)
    print("=== SELESAI ===")
    print(f"  total peraturan: {len(records)} | total pasal: {tot_pasal:,} | "
          f"total karakter: {tot_chars:,}")
    print(f"  baru: {counters['baru']} | berubah (di-parse ulang): {n_parsed} | "
          f"gagal download: {counters['gagal']} | "
          f"hilang dari direktori: {len(old_url_set - new_url_set)}")
    print(f"  waktu: {dt/60:.1f} menit")


if __name__ == "__main__":
    main()
